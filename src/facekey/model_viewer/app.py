"""A local video-and-GLB face-control laboratory, independent of Blender.

Run with ``python -m facekey.model_viewer.app --model path.glb``.  The optional
JSONL analysis is produced locally; no camera or network is used here.
"""
from __future__ import annotations

import argparse
from bisect import bisect_right
import json
import math
import os
from pathlib import Path
import sys
from typing import Any

from facekey.expression_presets import (
    BUILTIN_PRESETS, load_custom_presets, preset_weights, save_custom_presets,
)
from facekey.model_viewer.response import avatar_response
from facekey.model_viewer.landmark_response import prepare_response
from facekey.model_viewer.motion import MotionTrack
from facekey.geometry.head_pose import display_rotations, head_angles
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMainWindow, QMessageBox, QPushButton,
    QScrollArea, QSizePolicy, QSlider, QSpinBox, QSplitter, QVBoxLayout, QWidget,
)

WEB_PAGE = Path(__file__).parent / "web" / "index.html"
ESSENTIAL = {
    "jawOpen", "lipSeparation", "mouthSmileLeft", "mouthSmileRight",
    "mouthFrownLeft", "mouthFrownRight", "eyeBlinkLeft", "eyeBlinkRight",
    "eyeLookInLeft", "eyeLookInRight", "eyeLookOutLeft", "eyeLookOutRight",
    "eyeLookUpLeft", "eyeLookUpRight", "eyeLookDownLeft", "eyeLookDownRight",
    "browInnerUp", "browDownLeft", "browDownRight", "browOuterUpLeft",
    "browOuterUpRight", "mouthFunnel", "mouthPucker", "mouthClose",
    "mouthUpperUpLeft", "mouthUpperUpRight", "mouthLowerDownLeft",
    "mouthLowerDownRight", "mouthStretchLeft", "mouthStretchRight",
    "cheekPuff", "cheekSquintLeft", "cheekSquintRight",
    "eyeSquintLeft", "eyeSquintRight", "eyeWideLeft", "eyeWideRight",
    "noseSneerLeft", "noseSneerRight", "mouthPressLeft", "mouthPressRight",
}


def _finite_control(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        return None
    value = float(value)
    return value if math.isfinite(value) and 0 <= value <= 1 else None


def read_analysis(path: Path) -> tuple[dict[str, Any], list[dict[str, Any]], list[float], int, str]:
    """Load short JSONL analysis for inspection; timing stays from source PTS.

    Invalid-timing records remain in the file and are counted rather than
    assigned invented positions in the player. In each valid-time sample,
    missing or invalid controls hold their last known value and are marked.
    """
    metadata: dict[str, Any] = {}
    frames: list[dict[str, Any]] = []
    times: list[float] = []
    held: dict[str, float] = {}
    omitted = 0
    previous: float | None = None
    summary: dict[str, Any] | None = None
    frame_count = 0
    timing_break = False
    with path.open(encoding="utf-8") as file:
        for line_no, line in enumerate(file, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError(f"Line {line_no} is not a JSON object")
            kind = row.get("type")
            if kind == "metadata":
                if metadata:
                    raise ValueError("Analysis contains more than one metadata record")
                metadata = row
                continue
            if kind == "summary":
                if summary is not None:
                    raise ValueError("Analysis contains more than one summary record")
                summary = row
                continue
            if kind != "frame":
                continue
            frame_count += 1
            timestamp = row.get("timestamp_seconds")
            timing = row.get("source_timing_status", row.get("timing_status"))
            if (isinstance(timestamp, bool) or not isinstance(timestamp, (int, float))
                    or not math.isfinite(timestamp) or timing != "valid"
                    or (previous is not None and timestamp <= previous)):
                omitted += 1
                timing_break = True
                continue
            timestamp = float(timestamp)
            previous = timestamp
            raw = row.get("controls") if isinstance(row.get("controls"), dict) else {}
            valid = row.get("valid") is True
            if valid:
                for name, value in raw.items():
                    numeric = _finite_control(value)
                    if isinstance(name, str) and numeric is not None:
                        held[name] = numeric
            frames.append({"source": row, "held": dict(held), "raw": raw, "valid": valid,
                           "timing_break": timing_break})
            timing_break = False
            times.append(timestamp)
    if not frames:
        raise ValueError("Analysis contains no frames with usable source timestamps")
    if metadata.get("schema") != "facekey.video_analysis.v1":
        raise ValueError("Missing or unsupported analysis schema")
    source = metadata.get("source")
    if not isinstance(source, str) or not source.strip() or not Path(source).is_absolute():
        raise ValueError("Analysis does not identify an absolute source video path")
    if summary is None:
        warning = "Analysis summary missing; export may be incomplete"
    elif summary.get("complete") is not True:
        warning = "Analysis is incomplete"
    elif summary.get("frames") != frame_count:
        warning = "Analysis summary frame count does not match its records"
    else:
        warning = ""
    estimates = [head_angles(f["source"].get("face_transform")) if f["valid"] else None
                 for f in frames]
    held_pose = None
    for sample, pose in zip(frames, display_rotations(times, estimates)):
        if pose is not None:
            held_pose = pose
        sample["head"] = pose
        sample["held_head"] = held_pose
    prepare_response(metadata, frames, times)
    return metadata, frames, times, omitted, warning


def analysis_matches_video(metadata: dict[str, Any], video: Path | None) -> bool:
    """Match the recorded source path; do not guess identity by filename."""
    source = metadata.get("source")
    if video is None or not isinstance(source, str) or not source.strip():
        return False
    try:
        path = Path(source).expanduser()
        return path.is_absolute() and path.resolve() == video.resolve()
    except (OSError, RuntimeError, ValueError):
        return False


def tracked_section(times, frames, origin, bridges=None) -> tuple[int, int] | None:
    """Longest continuous preview in player microseconds, first and last PTS."""
    if type(origin) not in (int, float) or not math.isfinite(origin):
        return None
    best = start = None
    for i, (t, frame) in enumerate(zip(times, frames)):
        if not frame["valid"] and not (bridges is not None and bridges[i]):
            start = None
            continue
        if start is None:
            start = t
        if t - start >= 1 and (best is None or t - start > best[1] - best[0]):
            best = start, t
    if best is None:
        return None
    return round((best[0]-origin)*1e6), round((best[1]-origin)*1e6)


class MorphRow(QWidget):
    """A separate manual override, gain and exact numeric value per morph."""
    def __init__(self, name: str, changed, edited=None) -> None:
        super().__init__()
        self.name = name
        self.label = QLabel(name)
        self.label.setMinimumWidth(145)
        self.label.setToolTip(name)
        self.override = QCheckBox("Manual")
        self.override.setToolTip("Use this manual weight instead of the video estimate")
        self.raw = QLabel("—")
        self.raw.setFixedWidth(40)
        self.raw.setToolTip("Raw input estimate before gain; — means missing")
        self.gain = QDoubleSpinBox()
        self.gain.setRange(0, 5)
        self.gain.setDecimals(2)
        self.gain.setSingleStep(.1)
        self.gain.setValue(1)
        self.gain.setFixedWidth(65)
        self.gain.setToolTip("Visual response gain; does not change source measurements")
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 1000)
        self.slider.setMinimumWidth(75)
        self.value = QDoubleSpinBox()
        self.value.setRange(0, 1)
        self.value.setDecimals(3)
        self.value.setSingleStep(.01)
        self.value.setFixedWidth(75)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.label)
        row.addWidget(self.raw)
        row.addWidget(self.gain)
        row.addWidget(self.override)
        row.addWidget(self.slider, 1)
        row.addWidget(self.value)
        self.slider.valueChanged.connect(self._from_slider)
        self.value.valueChanged.connect(self._from_value)
        self.gain.valueChanged.connect(changed)
        self.override.toggled.connect(changed)
        if edited is not None:
            self.value.valueChanged.connect(lambda _value: edited(self.name))
        self.value.valueChanged.connect(changed)

    def _from_slider(self, value: int) -> None:
        self.value.setValue(value / 1000)

    def _from_value(self, value: float) -> None:
        self.slider.blockSignals(True)
        self.slider.setValue(round(value * 1000))
        self.slider.blockSignals(False)

    def show_value(self, value: float) -> None:
        self.value.blockSignals(True)
        self.value.setValue(value)
        self.value.blockSignals(False)
        self.slider.blockSignals(True)
        self.slider.setValue(round(value * 1000))
        self.slider.blockSignals(False)


class FaceKeyInspector(QMainWindow):
    def __init__(self, model: str = "", video: str = "", analysis: str = "", start_seconds: float = 0) -> None:
        super().__init__()
        self.setWindowTitle("FaceKey Expression Inspector · Smooth playback")
        self.resize(1600, 900)
        self.model_path = Path(model).resolve() if model else None
        self.video_path = Path(video).resolve() if video else None
        self.analysis_path = Path(analysis).resolve() if analysis else None
        self.start_seconds = start_seconds
        self.metadata: dict[str, Any] = {}
        self.frames: list[dict[str, Any]] = []
        self.times: list[float] = []
        self.omitted = 0
        self.analysis_warning = ""
        self.rows: dict[str, MorphRow] = {}
        self.custom_presets: dict[str, dict[str, float]] = {}
        self.current_sample: dict[str, Any] | None = None
        self._last_index: int | None = None
        self.head_rig = False
        self.applied_head = None
        self.motion = None
        self._pending_model: Path | None = None
        self._model_poll = QTimer(self)
        self._model_poll.setInterval(350)
        self._model_poll.timeout.connect(self._check_model)
        self._model_attempts = 0

        main = QWidget()
        self.setCentralWidget(main)
        outer = QVBoxLayout(main)
        bar = QHBoxLayout()
        for title, callback in (("Open model…", self.choose_model), ("Open video…", self.choose_video),
                                ("Open analysis…", self.choose_analysis), ("Reset view", self.reset_view)):
            button = QPushButton(title)
            button.clicked.connect(callback)
            bar.addWidget(button)
        bar.addStretch(1)
        self.state_label = QLabel("Local preview • no camera")
        self.state_label.setWordWrap(True)
        bar.addWidget(self.state_label, 1)
        outer.addLayout(bar)

        split = QSplitter(Qt.Orientation.Horizontal)
        outer.addWidget(split, 1)
        source = QWidget()
        source_layout = QVBoxLayout(source)
        source_layout.addWidget(QLabel("Reference video"))
        self.video_widget = QVideoWidget()
        self.video_widget.setMinimumSize(320, 240)
        self.video_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        source_layout.addWidget(self.video_widget, 1)
        self.video_label = QLabel("Open a local video. Playback is silent.")
        self.video_label.setWordWrap(True)
        source_layout.addWidget(self.video_label)
        self.position_slider = QSlider(Qt.Orientation.Horizontal)
        self.position_slider.setRange(0, 0)
        self.position_slider.sliderMoved.connect(self._seek)
        source_layout.addWidget(self.position_slider)
        playback = QHBoxLayout()
        self.play = QPushButton("Play")
        self.play.clicked.connect(self._toggle_play)
        playback.addWidget(self.play)
        self.follow = QPushButton("Follow video")
        self.follow.setToolTip("Clear manual locks, resume face and head tracking and skip to a detected face")
        self.follow.clicked.connect(self.follow_video)
        playback.addWidget(self.follow)
        self.time_label = QLabel("00:00.000 / 00:00.000")
        playback.addWidget(self.time_label)
        playback.addStretch()
        source_layout.addLayout(playback)
        self.loop_tracked = QCheckBox("Loop tracked section")
        self.loop_tracked.setEnabled(False)
        source_layout.addWidget(self.loop_tracked)
        motion_row = QHBoxLayout()
        motion_row.addWidget(QLabel("Smoothing"))
        self.smoothing = QSlider(Qt.Orientation.Horizontal)
        self.smoothing.setRange(0, 100)
        self.smoothing.setValue(70)
        self.smoothing.setToolTip("Reduce video jitter. Zero restores frame-by-frame poses.")
        self.smoothing_label = QLabel("70%")
        motion_row.addWidget(self.smoothing, 1)
        motion_row.addWidget(self.smoothing_label)
        motion_row.addWidget(QLabel("Bridge gaps"))
        self.gap_ms = QSpinBox()
        self.gap_ms.setRange(0, 250)
        self.gap_ms.setSingleStep(10)
        self.gap_ms.setValue(140)
        self.gap_ms.setSuffix(" ms")
        self.gap_ms.setSpecialValueText("Off")
        self.gap_ms.setKeyboardTracking(False)
        self.gap_ms.setToolTip("Maximum time between good samples for display interpolation. Zero disables repair.")
        motion_row.addWidget(self.gap_ms)
        source_layout.addLayout(motion_row)
        self.smoothing.valueChanged.connect(self._smooth_changed)
        self.gap_ms.valueChanged.connect(self._prepare_motion)
        self.loop_bounds = None
        self._loop_timer = QTimer(self)
        self._loop_timer.setSingleShot(True)
        self._loop_timer.timeout.connect(self._restart_section)
        self.sample_status = QLabel("No video analysis loaded. Adjust morphs manually.")
        self.sample_status.setWordWrap(True)
        source_layout.addWidget(self.sample_status)
        split.addWidget(source)

        model_column = QWidget()
        model_layout = QVBoxLayout(model_column)
        model_layout.addWidget(QLabel("3D character • drag to orbit, wheel to zoom"))
        self.web = QWebEngineView()
        settings = self.web.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        self.web.loadFinished.connect(self._page_loaded)
        self.web.setUrl(QUrl.fromLocalFile(str(WEB_PAGE.resolve())))
        model_layout.addWidget(self.web, 1)
        split.addWidget(model_column)

        controls_column = QWidget()
        controls_layout = QVBoxLayout(controls_column)
        controls_layout.addWidget(QLabel("Morph controls • input / gain / manual / applied"))
        header = QHBoxLayout()
        self.mode = QComboBox()
        self.mode.addItems(["Video estimates", "Manual controls", "Expression preset"])
        self.mode.currentIndexChanged.connect(self._mode_changed)
        header.addWidget(self.mode)
        reset = QPushButton("Reset manual")
        reset.clicked.connect(self.reset_manual)
        header.addWidget(reset)
        controls_layout.addLayout(header)
        self.avatar_tuning = QCheckBox("Avaturn video tuning")
        self.avatar_tuning.setToolTip("Reduce overlapping mouth movements and adjust blinks and brows. "
                                     "Use chin, lip and eye landmarks when available. Turn off for direct estimates.")
        self.avatar_tuning.toggled.connect(self._prepare_motion)
        controls_layout.addWidget(self.avatar_tuning)
        head_row = QHBoxLayout()
        self.head_gain = QDoubleSpinBox()
        self.head_gain.setRange(0, 2)
        self.head_gain.setSingleStep(.1)
        self.head_gain.setValue(1)
        self.head_gain.setSuffix("×")
        self.head_gain.setToolTip("Video head rotation strength. Set to zero for a fixed head.")
        self.head_gain.valueChanged.connect(self._update_morphs)
        head_row.addWidget(QLabel("Head motion"))
        head_row.addWidget(self.head_gain)
        self.head_label = QLabel("Waiting for tracking")
        self.head_label.setWordWrap(True)
        head_row.addWidget(self.head_label, 1)
        controls_layout.addLayout(head_row)
        preset_label = QLabel("Artistic expression presets")
        preset_label.setToolTip("Creative poses, not measurements or emotion detection")
        controls_layout.addWidget(preset_label)
        preset_row = QHBoxLayout()
        self.preset_choice = QComboBox()
        self.preset_choice.addItem("Choose a preset…", None)
        for name in BUILTIN_PRESETS:
            self.preset_choice.addItem(name, ("builtin", name))
        self.preset_choice.currentIndexChanged.connect(self._preset_selected)
        preset_row.addWidget(self.preset_choice, 1)
        load_preset = QPushButton("Load…")
        load_preset.setToolTip("Load a saved JSON preset collection")
        load_preset.clicked.connect(self.load_presets)
        preset_row.addWidget(load_preset)
        save_preset = QPushButton("Save pose…")
        save_preset.setToolTip("Save the currently displayed pose as a custom preset")
        save_preset.clicked.connect(self.save_current_preset)
        preset_row.addWidget(save_preset)
        controls_layout.addLayout(preset_row)
        intensity_row = QHBoxLayout()
        intensity_row.addWidget(QLabel("Intensity"))
        self.preset_intensity = QSlider(Qt.Orientation.Horizontal)
        self.preset_intensity.setRange(0, 100)
        self.preset_intensity.setValue(100)
        self.preset_intensity.setToolTip("Scale the selected pose; manually locked rows stay fixed")
        intensity_row.addWidget(self.preset_intensity, 1)
        self.preset_intensity_value = QDoubleSpinBox()
        self.preset_intensity_value.setRange(0, 100)
        self.preset_intensity_value.setDecimals(0)
        self.preset_intensity_value.setSuffix("%")
        self.preset_intensity_value.setValue(100)
        self.preset_intensity_value.setFixedWidth(75)
        intensity_row.addWidget(self.preset_intensity_value)
        controls_layout.addLayout(intensity_row)
        self.preset_intensity.valueChanged.connect(self._intensity_from_slider)
        self.preset_intensity_value.valueChanged.connect(self._intensity_from_value)
        self.preset_info = QLabel("Select a preset to pose the character. Presets are artistic controls.")
        self.preset_info.setWordWrap(True)
        controls_layout.addWidget(self.preset_info)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Filter controls…")
        self.search.textChanged.connect(self._filter_rows)
        controls_layout.addWidget(self.search)
        self.show_all = QCheckBox("Show all model morphs")
        self.show_all.toggled.connect(self._filter_rows)
        controls_layout.addWidget(self.show_all)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.row_container = QWidget()
        self.row_layout = QVBoxLayout(self.row_container)
        self.row_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.scroll.setWidget(self.row_container)
        controls_layout.addWidget(self.scroll, 1)
        self.help = QLabel("Video inputs are estimates, not ground truth. In a preset, editing or checking Manual locks that row while intensity changes the other rows.")
        self.help.setWordWrap(True)
        controls_layout.addWidget(self.help)
        split.addWidget(controls_column)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 4)
        split.setStretchFactor(2, 4)
        split.setSizes([430, 650, 520])

        self.player = QMediaPlayer(self)
        self.player.setVideoOutput(self.video_widget)
        self.video_widget.videoSink().videoFrameChanged.connect(self._frame_changed)
        self.audio = QAudioOutput(self)
        self.audio.setMuted(True)
        self.player.setAudioOutput(self.audio)
        self.player.durationChanged.connect(self._duration_changed)
        self.player.positionChanged.connect(self._position_changed)
        self.player.playbackStateChanged.connect(self._play_state_changed)
        self.player.errorOccurred.connect(self._video_error)
        self.player.mediaStatusChanged.connect(self._media_status)
        if self.video_path:
            self.load_video(self.video_path)
        if self.analysis_path:
            self.load_analysis(self.analysis_path)

    def _page_loaded(self, ok: bool) -> None:
        if not ok:
            self.state_label.setText("Could not load the local 3D viewer.")
        elif self.model_path:
            self.load_model(self.model_path)

    def choose_model(self) -> None:
        name, _ = QFileDialog.getOpenFileName(self, "Open a GLB model", "", "glTF binary (*.glb)")
        if name:
            self.load_model(Path(name))

    def load_model(self, path: Path) -> None:
        if not path.is_file():
            self.state_label.setText(f"Model not found: {path}")
            return
        self.model_path = path.resolve()
        self.avatar_tuning.setChecked(path.name == "avaturn_lip_candidate_strict.glb")
        url = QUrl.fromLocalFile(str(self.model_path)).toString(QUrl.ComponentFormattingOption.FullyEncoded)
        self.web.page().runJavaScript(f"window.loadFacekeyModel({json.dumps(url)})")
        self.state_label.setText(f"Loading {path.name}…")
        self._model_attempts = 0
        self._model_poll.start()

    def _check_model(self) -> None:
        self._model_attempts += 1
        if self._model_attempts > 180:
            self._model_poll.stop()
            self.state_label.setText("Model loading timed out. Check the GLB and graphics support.")
            return
        # Chromium and Qt versions differ in how JavaScript object results
        # are converted to QVariant. A JSON string is portable and keeps
        # the complete list of morph names available to the controls panel.
        self.web.page().runJavaScript("JSON.stringify(window.facekey || null)", self._model_state)

    def _model_state(self, result: Any) -> None:
        if isinstance(result, str):
            try:
                result = json.loads(result)
            except (json.JSONDecodeError, ValueError):
                return
        if not isinstance(result, dict):
            return
        if result.get("state") == "error":
            self._model_poll.stop()
            self.state_label.setText("Model error: " + str(result.get("error", "unknown error")))
        elif result.get("state") == "loaded":
            self._model_poll.stop()
            self.head_rig = result.get("headRig") is True
            names = result.get("names", [])
            self._build_rows([str(name) for name in names if isinstance(name, str)])
            self.state_label.setText(f"Loaded {self.model_path.name}: {len(names)} morph controls")

    def _build_rows(self, names: list[str]) -> None:
        for row in self.rows.values():
            self.row_layout.removeWidget(row)
            row.deleteLater()
        self.rows.clear()
        for name in names:
            row = MorphRow(name, self._update_morphs, self._row_edited)
            self.rows[name] = row
            self.row_layout.addWidget(row)
        self._filter_rows()
        self._update_morphs()

    def _filter_rows(self) -> None:
        text = self.search.text().strip().lower()
        for name, row in self.rows.items():
            row.setVisible((self.show_all.isChecked() or name in ESSENTIAL or bool(text)) and text in name.lower())

    def _selected_preset(self) -> tuple[str, dict[str, float]] | None:
        data = self.preset_choice.currentData()
        if not isinstance(data, (tuple, list)) or len(data) != 2:
            return None
        category, name = data
        collection = BUILTIN_PRESETS if category == "builtin" else self.custom_presets
        return (name, collection[name]) if name in collection else None

    def _preset_selected(self, _index: int) -> None:
        selected = self._selected_preset()
        if selected is None:
            return
        # A new preset is a complete pose. Explicitly clear old row locks.
        for row in self.rows.values():
            row.override.blockSignals(True)
            row.override.setChecked(False)
            row.override.blockSignals(False)
        self.mode.setCurrentIndex(2)
        missing = sorted(set(selected[1]) - set(self.rows))
        if self.rows and missing:
            self.preset_info.setText("Some controls are not in this model: " + ", ".join(missing))
        else:
            self.preset_info.setText(f"{selected[0]}: use intensity, then edit a row to lock it.")
        self._update_morphs()

    def _intensity_from_slider(self, value: int) -> None:
        self.preset_intensity_value.blockSignals(True)
        self.preset_intensity_value.setValue(value)
        self.preset_intensity_value.blockSignals(False)
        self._update_morphs()

    def _intensity_from_value(self, value: float) -> None:
        self.preset_intensity.blockSignals(True)
        self.preset_intensity.setValue(round(value))
        self.preset_intensity.blockSignals(False)
        self._update_morphs()

    def _row_edited(self, name: str) -> None:
        if self.mode.currentIndex() == 2 and name in self.rows:
            self.rows[name].override.setChecked(True)

    def _mode_changed(self, index: int) -> None:
        # Preset row locks should not silently override video estimates
        # when the user explicitly returns to the video mode.
        if index == 0:
            for row in self.rows.values():
                row.override.blockSignals(True)
                row.override.setChecked(False)
                row.override.blockSignals(False)
        self._update_morphs()

    def load_presets(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(self, "Load expression presets", "", "FaceKey presets (*.json);;All files (*)")
        if not filename:
            return
        try:
            imported = load_custom_presets(filename)
        except (OSError, ValueError, json.JSONDecodeError) as error:
            QMessageBox.warning(self, "Could not load presets", str(error))
            return
        if not imported:
            self.preset_info.setText("The selected file contains no presets.")
            return
        self.custom_presets.update(imported)
        self.preset_choice.blockSignals(True)
        for index in range(self.preset_choice.count() - 1, -1, -1):
            data = self.preset_choice.itemData(index)
            if isinstance(data, (tuple, list)) and data[0] == "custom":
                self.preset_choice.removeItem(index)
        for name in self.custom_presets:
            self.preset_choice.addItem("Custom: " + name, ("custom", name))
        first = next(iter(imported))
        index = next(i for i in range(self.preset_choice.count())
                     if self.preset_choice.itemData(i) in (("custom", first), ["custom", first]))
        self.preset_choice.setCurrentIndex(index)
        self.preset_choice.blockSignals(False)
        self._preset_selected(index)

    def save_current_preset(self) -> None:
        if not self.rows:
            QMessageBox.information(self, "No model loaded", "Open a model before saving a pose.")
            return
        name, accepted = QInputDialog.getText(self, "Save expression preset", "Preset name:")
        if not accepted or not name.strip():
            return
        # AcceptSave provides the standard overwrite confirmation. The saved
        # pose is independent of the recorded video analysis.
        dialog = QFileDialog(self, "Save expression preset")
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        dialog.setNameFilter("FaceKey presets (*.json)")
        dialog.setDefaultSuffix("json")
        if not dialog.exec() or not dialog.selectedFiles():
            return
        pose = {key: row.value.value() for key, row in self.rows.items() if row.value.value() != 0}
        try:
            save_custom_presets(dialog.selectedFiles()[0], {name.strip(): pose})
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Could not save preset", str(error))
            return
        self.preset_info.setText(f"Saved custom pose '{name.strip()}'.")

    def reset_manual(self) -> None:
        for row in self.rows.values():
            row.show_value(0)
            row.override.blockSignals(True)
            row.override.setChecked(False)
            row.override.blockSignals(False)
        self._update_morphs()

    def reset_view(self) -> None:
        self.web.page().runJavaScript("window.resetFacekeyView && window.resetFacekeyView()")

    def choose_video(self) -> None:
        name, _ = QFileDialog.getOpenFileName(self, "Open a local reference video", "", "Video (*.mp4 *.mov *.mkv *.webm *.avi);;All files (*)")
        if name:
            self.start_seconds = 0
            self.load_video(Path(name))

    def load_video(self, path: Path) -> None:
        if not path.is_file():
            self.video_label.setText(f"Video not found: {path}")
            return
        self.video_path = path.resolve()
        self._loop_timer.stop()
        self.loop_tracked.setChecked(False)
        self.current_sample = None
        self._last_index = None
        self._update_morphs()
        self.video_label.setText(f"{path.name} • silent local playback")
        self.player.setSource(QUrl.fromLocalFile(str(self.video_path)))
        self._position_changed(self.player.position())

    def choose_analysis(self) -> None:
        name, _ = QFileDialog.getOpenFileName(self, "Open FaceKey analysis", "", "JSON Lines (*.jsonl);;All files (*)")
        if name:
            self.load_analysis(Path(name))

    def load_analysis(self, path: Path) -> None:
        try:
            metadata, frames, times, omitted, warning = read_analysis(path)
        except (OSError, ValueError, json.JSONDecodeError) as error:
            self.sample_status.setText(f"Could not load analysis: {error}")
            return
        self.analysis_path = path.resolve()
        self.metadata, self.frames, self.times, self.omitted = metadata, frames, times, omitted
        self.analysis_warning = warning
        self.current_sample = None
        self._last_index = None
        self._prepare_motion()
        self._loop_timer.stop()
        self.loop_tracked.setChecked(False)
        self.play.setText("Pause" if self.player.isPlaying() else "Play + track")
        self.sample_status.setText(f"Loaded {len(frames)} timed samples; {omitted} records cannot be placed on the timeline.")
        self._position_changed(self.player.position())

    def _media_status(self, status: QMediaPlayer.MediaStatus) -> None:
        if status == QMediaPlayer.MediaStatus.LoadedMedia and self.start_seconds:
            self.player.setPosition(round(self.start_seconds * 1000))
            self.start_seconds = 0

    def _video_error(self, _error, message: str) -> None:
        self.video_label.setText("Video playback error: " + message)

    def _duration_changed(self, duration: int) -> None:
        self.position_slider.setRange(0, max(0, duration))

    @staticmethod
    def _time(ms: int) -> str:
        seconds, millis = divmod(max(0, ms), 1000)
        return f"{seconds // 60:02d}:{seconds % 60:02d}.{millis:03d}"

    def _frame_changed(self, frame) -> None:
        if frame.isValid() and frame.startTime() >= 0:
            self._position_changed(self.player.position(), frame.startTime())
            if (self.loop_tracked.isChecked() and self.loop_bounds and self.player.isPlaying()
                    and frame.startTime() >= self.loop_bounds[1] and not self._loop_timer.isActive()):
                # Don't seek inside the sink's frame notification.
                self._loop_timer.start(0)

    def _restart_section(self) -> None:
        if (self.loop_tracked.isChecked() and self.loop_bounds and self.player.isPlaying()
                and not self.position_slider.isSliderDown() and self.mode.currentIndex() == 0
                and analysis_matches_video(self.metadata, self.video_path)):
            self._seek(math.ceil(self.loop_bounds[0] / 1000))

    def _position_changed(self, position: int, frame_us: int | None = None) -> None:
        if not self.position_slider.isSliderDown():
            self.position_slider.setValue(position)
        self.time_label.setText(f"{self._time(position)} / {self._time(self.player.duration())}")
        if not self.times:
            return
        # During playback the periodic player clock can skip brief poses or
        # advance before the corresponding decoded frame reaches the sink.
        if frame_us is None and hasattr(self, "video_widget"):
            if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                frame = self.video_widget.videoSink().videoFrame()
                if frame.isValid() and frame.startTime() >= 0:
                    frame_us = frame.startTime()
        if not analysis_matches_video(self.metadata, self.video_path):
            self.current_sample = None
            self._last_index = None
            self._update_morphs()
            reason = "Open the source video named in the analysis" if self.video_path is None else "Analysis belongs to a different video"
            self.sample_status.setText(reason + "; pose held." + self._warning_suffix())
            return
        origin = self.metadata.get("timestamp_origin_seconds")
        if isinstance(origin, bool) or not isinstance(origin, (float, int)) or not math.isfinite(origin):
            self.current_sample = None
            self._last_index = None
            self._update_morphs()
            self.sample_status.setText("Analysis has no usable source timestamp origin; cannot synchronize; pose held." + self._warning_suffix())
            return
        timestamp = float(origin) + (position / 1000 if frame_us is None else frame_us / 1_000_000)
        if frame_us is not None:
            # Qt stores integer microseconds. Snap only within its rounding
            # uncertainty, including the final PTS of a variable-rate clip.
            nearest = bisect_right(self.times, timestamp + 1.01e-6) - 1
            if nearest >= 0 and abs(self.times[nearest] - timestamp) <= 1.01e-6:
                timestamp = self.times[nearest]
        if timestamp < self.times[0] or timestamp > self.times[-1]:
            self.current_sample = None
            self._last_index = None
            self._update_morphs()
            self.sample_status.setText("Outside analyzed range; pose held." + self._warning_suffix())
            return
        index = bisect_right(self.times, timestamp) - 1
        if index == self._last_index:
            return
        self._last_index = index
        self.current_sample = self.frames[index]
        state = "Detected" if self.current_sample["valid"] else "Tracking unavailable; pose held"
        if getattr(self, "motion", None) and self.motion.bridged[index]:
            state = "Detected • missing controls interpolated" if self.current_sample["valid"] else "No detection • interpolated preview"
        self.sample_status.setText(f"{state} • source PTS {self.times[index]:.3f}s • {self.omitted} timing records not placed" + self._warning_suffix())
        self._update_morphs()

    def _warning_suffix(self) -> str:
        return f" • {self.analysis_warning}" if self.analysis_warning else ""

    def _smooth_changed(self, value: int) -> None:
        self.smoothing_label.setText(f"{value}%")
        self._update_morphs()

    def _prepare_motion(self, *args) -> None:
        self.motion = (MotionTrack(self.frames, self.times, self.avatar_tuning.isChecked(), self.gap_ms.value())
                       if self.frames else None)
        self.loop_bounds = tracked_section(self.times, self.frames, self.metadata.get("timestamp_origin_seconds"),
                                           self.motion.bridged if self.motion else None)
        self.loop_tracked.setEnabled(bool(self.loop_bounds))
        if self.loop_bounds:
            a, b = self.loop_bounds
            self.loop_tracked.setText(f"Loop tracked section   {self._time(a//1000)} – {self._time(b//1000)}")
        else:
            self.loop_tracked.setText("Loop tracked section")
        if self.current_sample and self._last_index is not None:
            self._last_index = None
            self._position_changed(self.player.position())
        else:
            self._update_morphs()

    def _head_rotation(self, sample: dict[str, Any], video_mode: bool):
        self.applied_head = None
        if not self.head_rig:
            self.head_label.setText("No Head bone")
            return None
        if not video_mode or not self.head_gain.value():
            self.head_label.setText("Fixed · " + ("tracking off" if video_mode else "use Follow video"))
            return (0., 0., 0.)
        pose = sample.get("held_head")
        if pose is None:
            self.head_label.setText("No head data")
            return (0., 0., 0.)
        # Protect the rig during extreme poses and high gain.
        # The estimated pitch overreacts to closeups and wide mouth poses.
        pitch_scale = .55 if self.avatar_tuning.isChecked() and "fitted" in sample else 1.
        self.applied_head = tuple(round(max(-limit, min(limit, angle * self.head_gain.value() * scale)), 3)
                                  for angle, limit, scale in zip(pose, (40, 65, 45), (pitch_scale, 1., 1.)))
        pitch, yaw, roll = self.applied_head
        self.head_label.setText("Interpolated" if sample.get("head_interpolated") else
                                "Held" if sample.get("head") is None else
                                f"Turn {yaw:+.0f}°  Nod {pitch:+.0f}°  Tilt {roll:+.0f}°")
        return self.applied_head

    def _playback_curve(self, output, angles):
        """Apply exactly the same gains and locks to the next subframe segment."""
        if not self.motion or self._last_index is None or not self.player.isPlaying():
            return None
        i = self._last_index
        segment = self.motion.segment(i, self.smoothing.value()/100)
        if not segment:
            return None
        dt, channels = segment
        morphs, head = {}, {}
        for j, triple in channels.items():
            if j < len(self.motion.names):
                name = self.motion.names[j]
                if name in output and not self.rows[name].override.isChecked():
                    gain = self.rows[name].gain.value()
                    morphs[name] = [v*gain for v in triple]
            elif angles is not None and self.applied_head is not None:
                axis = j-len(self.motion.names)
                gain = self.head_gain.value() * (.55 if axis == 0 and self.motion.fitted[i] else 1.)
                head[axis] = [v*gain for v in triple]
        return {"ms": 1000*dt, "morphs": morphs, "head": head}

    def _update_morphs(self, *args) -> None:
        if not self.rows:
            return
        video_mode = self.mode.currentIndex() == 0
        preset_mode = self.mode.currentIndex() == 2
        selected = self._selected_preset() if preset_mode else None
        scaled = preset_weights(selected[1], self.preset_intensity.value() / 100) if selected else {}
        sample = self.current_sample or {"held": {}, "raw": {}, "valid": False}
        raw = sample.get("raw", {}) if sample.get("valid") else {}
        held = sample.get("held", {})
        tracked = video_mode and self.current_sample and self.motion and self._last_index is not None
        if tracked:
            i = self._last_index
            held, pose = self.motion.pose(i, self.smoothing.value()/100)
            sample = dict(sample, held_head=pose, head_interpolated=self.motion.repaired[i, -1])
            if self.motion.fitted[i]:
                sample["fitted"] = held
        elif video_mode and held and self.avatar_tuning.isChecked():
            held = sample.get("fitted") or avatar_response(held)
        output: dict[str, float] = {}
        for name, row in self.rows.items():
            input_value = _finite_control(raw.get(name))
            row.raw.setText(f"{input_value:.2f}" if input_value is not None else "—")
            if preset_mode and not row.override.isChecked():
                output[name] = scaled.get(name, 0.0)
                row.show_value(output[name])
            elif not video_mode or row.override.isChecked():
                output[name] = row.value.value()
            elif name in held:
                output[name] = min(1.0, max(0.0, held[name] * row.gain.value()))
                row.show_value(output[name])
        if output or (self.current_sample and self.head_rig):
            angles = self._head_rotation(sample, video_mode)
            curve = self._playback_curve(output, angles) if tracked else None
            self.web.page().runJavaScript(
                "window.setFacekeyWeights(" + json.dumps(output, allow_nan=False)
                + "," + json.dumps(angles, allow_nan=False) + "," + json.dumps(curve, allow_nan=False) + ")")

    def _seek(self, value: int) -> None:
        self._last_index = None
        self.player.setPosition(value)
        self._position_changed(value)

    def follow_video(self) -> None:
        """Explicit recovery from a static pose, missing interval or end of clip."""
        if not self.times or not analysis_matches_video(self.metadata, self.video_path):
            self.sample_status.setText("Open the video and its matching analysis to track a face.")
            return
        origin = self.metadata.get("timestamp_origin_seconds")
        if isinstance(origin, bool) or not isinstance(origin, (int, float)) or not math.isfinite(origin):
            self.sample_status.setText("Missing timeline origin. Cannot synchronize.")
            return
        if not self.current_sample or not self.current_sample["valid"]:
            valid = [t for t, frame in zip(self.times, self.frames) if frame["valid"]]
            if not valid:
                self.sample_status.setText("No face detected in this analysis.")
                return
            index = bisect_right(valid, origin + self.player.position() / 1000)
            self._seek(math.ceil((valid[index % len(valid)] - origin) * 1000))
        self.head_gain.setValue(self.head_gain.value() or 1.)
        if self.mode.currentIndex() == 0:
            self._mode_changed(0)  # Also clear manual overrides when already in video mode.
        else:
            self.mode.setCurrentIndex(0)
        self.player.play()

    def start_playback(self) -> None:
        if self.times and analysis_matches_video(self.metadata, self.video_path):
            self.mode.setCurrentIndex(0)
            if self.current_sample is None:
                self.follow_video()
                return
        self.player.play()

    def _toggle_play(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.start_playback()

    def _play_state_changed(self, state: QMediaPlayer.PlaybackState) -> None:
        if self.current_sample and self.mode.currentIndex() == 0:
            self._update_morphs()
        self.play.setText("Pause" if state == QMediaPlayer.PlaybackState.PlayingState
                          else ("Play + track" if self.times else "Play"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="", help="Local GLB with morph targets")
    parser.add_argument("--video", default="", help="Local reference video")
    parser.add_argument("--analysis", default="", help="FaceKey video analysis JSONL")
    parser.add_argument("--start-seconds", type=float, default=0)
    parser.add_argument("--loop-tracked", action="store_true", help="Repeat the longest detected section")
    parser.add_argument("--control-endpoint", default=os.environ.get("FACEKEY_INSPECTOR_ENDPOINT", ""),
                        help="Enable a local user-scoped control endpoint (or set FACEKEY_INSPECTOR_ENDPOINT)")
    args = parser.parse_args()
    if not math.isfinite(args.start_seconds) or args.start_seconds < 0:
        parser.error("--start-seconds must be finite and non-negative")
    app = QApplication.instance() or QApplication(sys.argv[:1])
    window = FaceKeyInspector(args.model, args.video, args.analysis, args.start_seconds)
    if args.loop_tracked and window.loop_bounds:
        window.loop_tracked.setChecked(True)
    if args.control_endpoint:
        from facekey.model_viewer.ipc import InspectorIPCServer
        try:
            window.control_server = InspectorIPCServer(window, args.control_endpoint)
        except (RuntimeError, ValueError) as error:
            parser.exit(1, f"Could not enable inspector control: {error}\n")
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
