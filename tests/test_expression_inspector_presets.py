"""Exercise preset mode and video/manual separation without opening a camera."""
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QApplication, QWidget

from facekey.model_viewer import app as inspector_module


class _Settings:
    def setAttribute(self, *_args):
        pass


class _Page:
    def __init__(self):
        self.scripts = []

    def runJavaScript(self, script, *_args):
        self.scripts.append(script)


class _WebView(QWidget):
    loadFinished = Signal(bool)

    def __init__(self):
        super().__init__()
        self._settings = _Settings()
        self._page = _Page()

    def settings(self):
        return self._settings

    def page(self):
        return self._page

    def setUrl(self, _url):
        pass


@pytest.fixture
def inspector(monkeypatch):
    application = QApplication.instance() or QApplication([])
    monkeypatch.setattr(inspector_module, "QWebEngineView", _WebView)
    window = inspector_module.FaceKeyInspector()
    window._build_rows(["mouthSmileLeft", "mouthSmileRight", "jawOpen", "browDownLeft"])
    yield window
    window.close()
    application.processEvents()


def test_preset_intensity_manual_lock_and_video_mode(inspector):
    inspector.current_sample = {
        "valid": True,
        "raw": {"jawOpen": .12},
        "held": {"jawOpen": .12},
    }
    before = dict(inspector.current_sample["raw"])
    happy = inspector.preset_choice.findText("Happy")
    inspector.preset_choice.setCurrentIndex(happy)
    assert inspector.mode.currentText() == "Expression preset"
    assert inspector.rows["mouthSmileLeft"].value.value() == pytest.approx(.68)
    assert inspector.rows["jawOpen"].value.value() == 0
    inspector.preset_intensity.setValue(50)
    assert inspector.rows["mouthSmileLeft"].value.value() == pytest.approx(.34)
    # Editing a single row locks that absolute value while intensity changes.
    inspector.rows["jawOpen"].value.setValue(.37)
    assert inspector.rows["jawOpen"].override.isChecked()
    inspector.preset_intensity.setValue(25)
    assert inspector.rows["mouthSmileLeft"].value.value() == pytest.approx(.17)
    assert inspector.rows["jawOpen"].value.value() == pytest.approx(.37)
    assert inspector.current_sample["raw"] == before
    # Returning to video clears the preset row lock and uses the estimate.
    inspector.mode.setCurrentIndex(0)
    assert not inspector.rows["jawOpen"].override.isChecked()
    assert inspector.rows["jawOpen"].value.value() == pytest.approx(.12)


def test_new_preset_replaces_pose_and_reset_manual_restores_preset(inspector):
    inspector.preset_choice.setCurrentIndex(inspector.preset_choice.findText("Happy"))
    inspector.rows["jawOpen"].value.setValue(.5)
    assert inspector.rows["jawOpen"].override.isChecked()
    inspector.preset_choice.setCurrentIndex(inspector.preset_choice.findText("Angry"))
    assert not inspector.rows["jawOpen"].override.isChecked()
    assert inspector.rows["jawOpen"].value.value() == 0
    assert inspector.rows["mouthSmileLeft"].value.value() == 0
    assert inspector.rows["browDownLeft"].value.value() == pytest.approx(.62)
    inspector.rows["browDownLeft"].value.setValue(.12)
    inspector.reset_manual()
    assert not inspector.rows["browDownLeft"].override.isChecked()
    assert inspector.rows["browDownLeft"].value.value() == pytest.approx(.62)


def test_play_reconnects_video_after_preset_and_follow_clears_locks(inspector, tmp_path, monkeypatch):
    video = tmp_path / "video.mp4"
    inspector.video_path = video
    inspector.metadata = {"source": str(video), "timestamp_origin_seconds": 0.}
    inspector.head_rig = True
    inspector.times = [22.6, 22.7, 23.2]
    sample = {"valid": True, "raw": {"jawOpen": .37}, "held": {"jawOpen": .37},
              "head": (2, 3, 4), "held_head": (2, 3, 4)}
    inspector.frames = [sample, dict(sample, valid=False, head=None), sample]
    played = []
    monkeypatch.setattr(inspector.player, "play", lambda: played.append(True))
    monkeypatch.setattr(inspector.player, "position", lambda: 22750)
    inspector._position_changed(22605)
    inspector.preset_choice.setCurrentIndex(inspector.preset_choice.findText("Worried"))
    inspector._toggle_play()
    assert played and inspector.mode.currentIndex() == 0
    assert inspector.rows["jawOpen"].value.value() == pytest.approx(.37)
    assert inspector.applied_head == (2, 3, 4)
    inspector.head_gain.setValue(1.5)
    assert inspector.applied_head == (3, 4.5, 6)
    inspector.rows["jawOpen"].override.setChecked(True)
    inspector.head_gain.setValue(0)
    inspector._position_changed(22750)
    inspector.follow_video()
    assert not inspector.rows["jawOpen"].override.isChecked()
    assert inspector._last_index == 2
    assert inspector.applied_head == (2, 3, 4)


def test_load_custom_pose_and_apply_intensity(inspector, monkeypatch, tmp_path):
    path = tmp_path / "poses.json"
    path.write_text(json.dumps({"version": 1, "presets": {"My pose": {"jawOpen": .8}}}), encoding="utf-8")
    monkeypatch.setattr(inspector_module.QFileDialog, "getOpenFileName", lambda *_args: (str(path), ""))
    inspector.load_presets()
    assert inspector.preset_choice.currentText() == "Custom: My pose"
    assert inspector.mode.currentText() == "Expression preset"
    assert inspector.rows["jawOpen"].value.value() == pytest.approx(.8)
    inspector.preset_intensity_value.setValue(25)
    assert inspector.rows["jawOpen"].value.value() == pytest.approx(.2)


def test_loop_guard_does_not_seek_paused_or_mismatched_video(inspector, monkeypatch, tmp_path):
    inspector.loop_bounds = (26067708, 170128000)
    inspector.loop_tracked.setChecked(True)
    inspector.video_path = tmp_path / "video.mp4"
    inspector.metadata = {"source": str(inspector.video_path)}
    seeks = []
    monkeypatch.setattr(inspector, "_seek", seeks.append)
    inspector._restart_section()
    assert seeks == []
    monkeypatch.setattr(inspector.player, "isPlaying", lambda: True)
    inspector._restart_section()
    assert seeks == [26068]
    inspector.video_path = tmp_path / "other.mp4"
    inspector._restart_section()
    assert seeks == [26068]


def test_save_pose_records_current_values_without_changing_video_data(inspector, monkeypatch, tmp_path):
    path = tmp_path / "saved.json"

    class SaveDialog:
        class AcceptMode:
            AcceptSave = 1

        def __init__(self, *_args):
            pass

        def setAcceptMode(self, _mode):
            pass

        def setNameFilter(self, _filter):
            pass

        def setDefaultSuffix(self, _suffix):
            pass

        def exec(self):
            return True

        def selectedFiles(self):
            return [str(path)]

    inspector.mode.setCurrentIndex(1)
    inspector.rows["jawOpen"].value.setValue(.42)
    monkeypatch.setattr(inspector_module.QInputDialog, "getText", lambda *_args: ("My custom pose", True))
    monkeypatch.setattr(inspector_module, "QFileDialog", SaveDialog)
    inspector.save_current_preset()
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "version": 1, "presets": {"My custom pose": {"jawOpen": .42}},
    }
    assert inspector.current_sample is None
