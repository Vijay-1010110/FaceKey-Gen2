"""Launch an experimental character preview from a webcam or local video.

No camera is opened until Start is pressed, or --start is explicitly supplied.
Stopping capture leaves Blender open so the user can keep any unsaved edits.
"""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time

from PySide6.QtCore import QProcess, QProcessEnvironment, QTimer
try:
    from PySide6.QtMultimedia import QMediaDevices
except ImportError:
    QMediaDevices = None
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

PROJECT = Path(__file__).resolve().parents[2]
CHARACTER_SCENES = (
    ("Existing Avaturn avatar", Path("experiments/avaturn_preview/final/avaturn_facekey_preview.blend")),
    ("FaceKey original face", Path("experiments/original_face/facekey_original.blend")),
    ("Maria experimental v6", Path("experiments/maria_live_v6/final_candidate3/maria_facekey_v6.blend")),
)


class LiveLauncher(QWidget):
    def __init__(self, blender: str = "", video: str = "", start_seconds: float = 0.0) -> None:
        super().__init__()
        self.setWindowTitle("FaceKey Live Preview")
        self.resize(570, 230)
        self._blender_process: subprocess.Popen | None = None
        self._port: int | None = None
        self._ready_dir: tempfile.TemporaryDirectory | None = None
        self._waiting_receiver = False
        self._ready_deadline = 0.0
        self._capture = QProcess(self)
        self._capture.readyReadStandardError.connect(self._read_error)
        self._capture.started.connect(self._capture_started)
        self._capture.finished.connect(self._capture_finished)
        self._capture.errorOccurred.connect(self._capture_error)
        self._errors = ""
        self._stopping = False
        self._pending_camera: int | None = None
        self._closing = False

        self.blender = QLineEdit(blender or shutil.which("blender") or "")
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        blender_row = QHBoxLayout()
        blender_row.addWidget(self.blender)
        blender_row.addWidget(browse)
        self.camera = QSpinBox()
        self.camera.setRange(0, 99)
        self.camera.setValue(1)
        self.source = QComboBox()
        self.source.addItem("Camera", "camera")
        self.source.addItem("Local video", "video")
        self.video = QLineEdit(video)
        self.start_seconds = QDoubleSpinBox()
        self.start_seconds.setRange(0, 86400)
        self.start_seconds.setDecimals(2)
        self.start_seconds.setSuffix(" s")
        self.start_seconds.setValue(start_seconds)
        self.video_browse = QPushButton("Browse…")
        self.video_browse.clicked.connect(self._browse_video)
        video_row = QHBoxLayout()
        video_row.addWidget(self.video)
        video_row.addWidget(self.video_browse)
        if video:
            self.source.setCurrentIndex(1)
        self.source.currentIndexChanged.connect(self._sync_source_fields)
        self._sync_source_fields()
        self.character = QComboBox()
        for label, scene in CHARACTER_SCENES:
            self.character.addItem(label, str(scene))
        self.device_names = QLabel()
        self.device_names.setWordWrap(True)
        self._device_monitor = QMediaDevices(self) if QMediaDevices else None
        if self._device_monitor is not None:
            self._device_monitor.videoInputsChanged.connect(self._refresh_devices)
        self._refresh_devices()
        form = QFormLayout()
        form.addRow("Blender executable:", blender_row)
        form.addRow("Character:", self.character)
        form.addRow("Input:", self.source)
        form.addRow("Camera index:", self.camera)
        form.addRow("Local video:", video_row)
        form.addRow("Video start:", self.start_seconds)
        self.start_button = QPushButton("Start preview")
        self.stop_button = QPushButton("Stop preview")
        self.switch_button = QPushButton("Switch camera")
        self.stop_button.setEnabled(False)
        self.switch_button.setEnabled(False)
        self.start_button.clicked.connect(self.start)
        self.stop_button.clicked.connect(self.stop)
        self.switch_button.clicked.connect(self.switch_camera)
        buttons = QHBoxLayout()
        buttons.addWidget(self.start_button)
        buttons.addWidget(self.switch_button)
        buttons.addWidget(self.stop_button)
        self.status = QLabel("Ready. Input starts only when you press Start.")
        self.status.setWordWrap(True)
        note = QLabel("Experimental facial controls: mouth opening, smile, frown, blink, brows and limited gaze. "
                      "Input frames stay local. Video playback is silent and may lag on slow hardware. "
                      "Stop or close this window to release the input; "
                      "Blender remains open.")
        note.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.device_names)
        layout.addLayout(buttons)
        layout.addWidget(self.status)
        layout.addWidget(note)
        self._monitor = QTimer(self)
        self._monitor.setInterval(1000)
        self._monitor.timeout.connect(self._check_blender)
        self._monitor.start()

    @staticmethod
    def _available_port() -> int:
        # The OS chooses a currently unused loopback port. Blender confirms
        # its bind before capture sends any data to that port.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.bind(("127.0.0.1", 0))
            return probe.getsockname()[1]

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose Blender executable", self.blender.text(),
                                               "Executables (*.exe);;All files (*)")
        if path:
            self.blender.setText(path)

    def _browse_video(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose a local video", self.video.text(),
                                               "Video files (*.mp4 *.mov *.mkv *.webm *.avi);;All files (*)")
        if path:
            self.video.setText(path)

    def _sync_source_fields(self) -> None:
        is_video = self.source.currentData() == "video"
        self.video.setEnabled(is_video)
        self.video_browse.setEnabled(is_video)
        self.start_seconds.setEnabled(is_video)
        self.camera.setEnabled(not is_video)

    def _unlock_source(self) -> None:
        self.source.setEnabled(True)
        self._sync_source_fields()

    def _refresh_devices(self) -> None:
        names = [device.description() for device in QMediaDevices.videoInputs()] if QMediaDevices else []
        if names:
            self.device_names.setText("Detected video devices: " + ", ".join(names) +
                                      ". Camera numbers may differ from this order; try another number if needed.")
        else:
            self.device_names.setText("Camera numbers depend on the system. Try 0, then 1 if needed.")

    def start(self) -> None:
        if self._waiting_receiver or self._capture.state() != QProcess.ProcessState.NotRunning:
            return
        blender = Path(self.blender.text().strip().strip('"')).expanduser()
        model = PROJECT / "assets" / "face_landmarker.task"
        scene = PROJECT / self.character.currentData()
        receiver = PROJECT / "tools" / "blender_live_facekey.py"
        if self.source.currentData() == "video":
            video = Path(self.video.text().strip().strip('"')).expanduser()
            if not video.is_file():
                self.status.setText("Choose an existing local video file.")
                return
        for label, path in (("Blender executable", blender), ("Face Landmarker model", model),
                            ("Character Blender scene", scene), ("Blender receiver", receiver)):
            if not path.is_file():
                self.status.setText(f"{label} not found: {path}")
                return
        if self._blender_process is None or self._blender_process.poll() is not None:
            try:
                self._port = self._available_port()
                self._ready_dir = tempfile.TemporaryDirectory(prefix="facekey-live-")
                ready = str(Path(self._ready_dir.name) / "receiver-ready.json")
                self._blender_process = subprocess.Popen(
                    [str(blender), str(scene), "--python", str(receiver), "--", str(self._port), ready],
                    cwd=str(PROJECT), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except OSError as error:
                self.status.setText(f"Could not start Blender: {error}")
                self._cleanup_ready_dir()
                return
            self._waiting_receiver = True
            self._ready_deadline = time.monotonic() + 60
            self.start_button.setEnabled(False)
            self.character.setEnabled(False)
            self.source.setEnabled(False)
            self.video.setEnabled(False)
            self.video_browse.setEnabled(False)
            self.start_seconds.setEnabled(False)
            self.stop_button.setEnabled(True)
            self.switch_button.setEnabled(False)
            self.status.setText("Starting Blender; waiting for its receiver before starting the input.")
            QTimer.singleShot(250, self._check_receiver_ready)
            return
        self._start_capture()

    def _start_capture(self, camera_index: int | None = None) -> None:
        model = PROJECT / "assets" / "face_landmarker.task"
        environment = QProcessEnvironment.systemEnvironment()
        old_pythonpath = environment.value("PYTHONPATH")
        environment.insert("PYTHONPATH", str(PROJECT / "src") + (os.pathsep + old_pythonpath if old_pythonpath else ""))
        self._capture.setProcessEnvironment(environment)
        self._capture.setWorkingDirectory(str(PROJECT))
        self._errors = ""
        self._stopping = False
        self.start_button.setEnabled(False)
        self.stop_button.setEnabled(True)
        self.switch_button.setEnabled(False)
        if self.source.currentData() == "video":
            self.camera.setEnabled(False)
            self.status.setText("Starting the local video preview. Playback is silent and may lag.")
            args = ["-m", "facekey.video_preview", "--video", self.video.text().strip().strip('"'),
                    "--model", str(model), "--port", str(self._port),
                    "--start-seconds", str(self.start_seconds.value())]
        else:
            self.camera.setEnabled(True)
            self.status.setText("Starting Blender and camera. Arrange their windows side by side.")
            args = ["-m", "facekey.live_capture", "--model", str(model),
                    "--camera", str(self.camera.value() if camera_index is None else camera_index),
                    "--port", str(self._port)]
        self._capture.start(sys.executable, args)

    def _cleanup_ready_dir(self) -> None:
        if self._ready_dir is not None:
            self._ready_dir.cleanup()
            self._ready_dir = None

    def _check_receiver_ready(self) -> None:
        if not self._waiting_receiver:
            return
        ready = Path(self._ready_dir.name) / "receiver-ready.json" if self._ready_dir else None
        if ready and ready.is_file():
            self._waiting_receiver = False
            try:
                marker = json.loads(ready.read_text(encoding="utf-8"))
                ok = isinstance(marker, dict) and marker.get("ready") is True and marker.get("port") == self._port
                reason = marker.get("error", "invalid receiver response") if isinstance(marker, dict) else "invalid receiver response"
            except (OSError, ValueError):
                ok, reason = False, "invalid receiver response"
            self._cleanup_ready_dir()
            if ok:
                self._start_capture()
            else:
                self._blender_process = None
                self._port = None
                self.start_button.setEnabled(True)
                self.character.setEnabled(True)
                self._unlock_source()
                self.stop_button.setEnabled(False)
                self.status.setText(f"Blender receiver could not start: {reason}")
        elif self._blender_process is None or self._blender_process.poll() is not None or time.monotonic() > self._ready_deadline:
            self._waiting_receiver = False
            self._cleanup_ready_dir()
            self._blender_process = None
            self._port = None
            self.start_button.setEnabled(True)
            self.character.setEnabled(True)
            self._unlock_source()
            self.stop_button.setEnabled(False)
            self.status.setText("Blender receiver did not start. Check the Blender window and try again.")
        else:
            QTimer.singleShot(250, self._check_receiver_ready)

    def _read_error(self) -> None:
        self._errors = (self._errors + bytes(self._capture.readAllStandardError()).decode("utf-8", "replace"))[-6000:]

    def _capture_started(self) -> None:
        is_video = self.source.currentData() == "video"
        self.switch_button.setEnabled(not is_video)
        self.status.setText("Video process started. Playback is silent and may lag; check tracking in the preview."
                            if is_video else "Camera process started. Check the camera and Blender windows for tracking status.")

    def _capture_error(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            if self.source.currentData() == "video":
                self._blender_process = None
                self._port = None
                self.start_button.setEnabled(True)
                self.character.setEnabled(True)
                self._unlock_source()
                self.stop_button.setEnabled(False)
                self.switch_button.setEnabled(False)
                self.status.setText("Could not start video process: " + self._capture.errorString())
                return
            self.start_button.setEnabled(True)
            self.stop_button.setEnabled(self._port is not None)
            self.switch_button.setEnabled(self._port is not None and self._blender_process is not None
                                          and self._blender_process.poll() is None)
            self.camera.setEnabled(True)
            self.status.setText("Could not start camera process: " + self._capture.errorString())

    def _capture_finished(self, code: int, _status: QProcess.ExitStatus) -> None:
        self._read_error()
        if self.source.currentData() == "video":
            self._blender_process = None
            self._port = None
            self.start_button.setEnabled(True)
            self.character.setEnabled(True)
            self._unlock_source()
            self.stop_button.setEnabled(False)
            self.switch_button.setEnabled(False)
            if not self._stopping and code != 0 and not self._closing:
                detail = self._errors.strip().splitlines()
                self.status.setText("Video stopped: " + (detail[-1] if detail else f"exit code {code}"))
            elif not self._closing:
                self.status.setText("Video ended or was stopped. Blender stays open.")
            return
        if self._pending_camera is not None and not self._closing:
            camera = self._pending_camera
            self._pending_camera = None
            if self._blender_process is not None and self._blender_process.poll() is None and self._port is not None:
                self._start_capture(camera)
                return
            self._stopping = False
            self._blender_process = None
            self._port = None
            self.start_button.setEnabled(True)
            self.character.setEnabled(True)
            self._unlock_source()
            self.stop_button.setEnabled(False)
            self.switch_button.setEnabled(False)
            self.camera.setEnabled(True)
            self.status.setText("Blender closed before the camera could be switched.")
            return
        if not self._stopping and code != 0 and not self._closing:
            self.start_button.setEnabled(True)
            self.stop_button.setEnabled(self._port is not None)
            self.camera.setEnabled(True)
            self.switch_button.setEnabled(self._port is not None and self._blender_process is not None
                                          and self._blender_process.poll() is None)
            detail = self._errors.strip().splitlines()
            self.status.setText("Camera stopped: " + (detail[-1] if detail else f"exit code {code}") +
                                ". Choose another number and press Switch camera to retry.")
            return
        # Do not reuse a port after capture ends: the Blender receiver could
        # have been stopped, allowing another local process to acquire it.
        self._blender_process = None
        self._port = None
        self.start_button.setEnabled(True)
        self.character.setEnabled(True)
        self._unlock_source()
        self.stop_button.setEnabled(False)
        self.switch_button.setEnabled(False)
        self.camera.setEnabled(True)
        if self._stopping or code == 0:
            self.status.setText("Camera stopped. Blender stays open. Starting again opens a new preview.")

    def switch_camera(self) -> None:
        """Stop the old capture before opening the selected index on the same receiver."""
        if self.source.currentData() == "video" or self._waiting_receiver or self._pending_camera is not None or self._port is None:
            return
        if self._blender_process is None or self._blender_process.poll() is not None:
            self.status.setText("Blender is not running. Start a new preview.")
            return
        index = self.camera.value()
        self.switch_button.setEnabled(False)
        self.start_button.setEnabled(False)
        self.camera.setEnabled(False)
        if self._capture.state() == QProcess.ProcessState.NotRunning:
            self._start_capture(index)
            return
        self._pending_camera = index
        self._stopping = True
        self.status.setText(f"Switching to camera {index}…")
        self._capture.terminate()
        QTimer.singleShot(1500, self._kill_capture_if_running)

    def stop(self) -> None:
        self._pending_camera = None
        self.switch_button.setEnabled(False)
        if self._waiting_receiver:
            self._waiting_receiver = False
            self._cleanup_ready_dir()
            self.start_button.setEnabled(True)
            self.character.setEnabled(True)
            self._unlock_source()
            self.stop_button.setEnabled(False)
            self.status.setText("Start cancelled. Input did not start; Blender stays open.")
            # A cancelled startup has no confirmed receiver to reuse.
            self._blender_process = None
            self._port = None
            return
        if self._capture.state() == QProcess.ProcessState.NotRunning:
            # After a failed capture, discard the receiver reference so the
            # user can select another character. Blender remains open.
            self._blender_process = None
            self._port = None
            self.start_button.setEnabled(True)
            self.character.setEnabled(True)
            self._unlock_source()
            self.stop_button.setEnabled(False)
            self.status.setText("Camera stopped. Blender stays open. Starting again opens a new preview.")
            return
        self._stopping = True
        self.status.setText("Stopping input…")
        self.stop_button.setEnabled(False)
        self._capture.terminate()
        QTimer.singleShot(1500, self._kill_capture_if_running)

    def _kill_capture_if_running(self) -> None:
        if self._stopping and self._capture.state() != QProcess.ProcessState.NotRunning:
            self._capture.kill()

    def _check_blender(self) -> None:
        if (self._blender_process is not None and self._blender_process.poll() is not None
                and self._capture.state() != QProcess.ProcessState.NotRunning):
            self.stop()
            self.status.setText("Blender closed; stopping input.")
            self._blender_process = None

    def closeEvent(self, event) -> None:
        self._closing = True
        self._pending_camera = None
        self._waiting_receiver = False
        self._cleanup_ready_dir()
        if self._capture.state() != QProcess.ProcessState.NotRunning:
            self._stopping = True
            self._capture.terminate()
            if not self._capture.waitForFinished(1500):
                self._capture.kill()
                self._capture.waitForFinished(1000)
        event.accept()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blender", default="", help="Path to Blender executable")
    parser.add_argument("--video", default="", help="Select a local video instead of the webcam")
    parser.add_argument("--start-seconds", type=float, default=0.0,
                        help="Start video this many seconds after the first source timestamp")
    parser.add_argument("--start", action="store_true", help="Start the selected input and Blender immediately")
    args = parser.parse_args()
    if not math.isfinite(args.start_seconds) or not 0 <= args.start_seconds <= 86400:
        parser.error("--start-seconds must be finite and between 0 and 86400")
    app = QApplication.instance() or QApplication(sys.argv[:1])
    window = LiveLauncher(args.blender, args.video, args.start_seconds)
    window.show()
    if args.start:
        QTimer.singleShot(0, window.start)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
