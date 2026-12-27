"""Exercise camera switching without touching a real webcam or Blender."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QProcess
from PySide6.QtWidgets import QApplication

import facekey.live_launcher as live_launcher
from facekey.live_launcher import LiveLauncher


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class FakeCapture:
    def __init__(self):
        self.running = True
        self.terminations = 0

    def state(self):
        return QProcess.ProcessState.Running if self.running else QProcess.ProcessState.NotRunning

    def terminate(self):
        self.terminations += 1

    def readAllStandardError(self):
        return b""


class FakeBlender:
    def poll(self):
        return None


@pytest.fixture
def launcher(app):
    window = LiveLauncher()
    window._monitor.stop()
    window._capture = FakeCapture()
    window._blender_process = FakeBlender()
    window._port = 43123
    return window


def test_switch_waits_for_old_process_and_reuses_receiver(launcher, monkeypatch):
    launched = []
    monkeypatch.setattr(launcher, "_start_capture", lambda index: launched.append((index, launcher._port)))
    launcher.camera.setValue(1)
    launcher.switch_camera()
    launcher.switch_camera()
    assert launcher._capture.terminations == 1
    assert launched == []
    launcher._capture.running = False
    launcher._capture_finished(1, QProcess.ExitStatus.CrashExit)
    assert launched == [(1, 43123)]


def test_stop_cancels_pending_switch(launcher, monkeypatch):
    launched = []
    monkeypatch.setattr(launcher, "_start_capture", lambda index: launched.append(index))
    launcher.camera.setValue(1)
    launcher.switch_camera()
    launcher.stop()
    launcher._capture.running = False
    launcher._capture_finished(1, QProcess.ExitStatus.CrashExit)
    assert launched == []
    assert launcher._port is None


def test_failed_camera_can_retry_without_new_blender(launcher, monkeypatch):
    launcher._capture.running = False
    launcher._errors = "Could not open camera 1"
    launcher._capture_finished(1, QProcess.ExitStatus.NormalExit)
    assert launcher._port == 43123
    launched = []
    monkeypatch.setattr(launcher, "_start_capture", lambda index: launched.append((index, launcher._port)))
    launcher.camera.setValue(0)
    launcher.switch_camera()
    assert launched == [(0, 43123)]


def test_character_selection_and_camera_default_launch_requested_scene(app, monkeypatch, tmp_path):
    monkeypatch.setattr(live_launcher, "PROJECT", tmp_path)
    monkeypatch.setattr(live_launcher.QTimer, "singleShot", lambda *_: None)
    launched = []
    monkeypatch.setattr(live_launcher.subprocess, "Popen",
                        lambda args, **kwargs: launched.append(args) or FakeBlender())
    blender = tmp_path / "blender.exe"
    blender.touch()
    for path in ("assets/face_landmarker.task", "tools/blender_live_facekey.py",
                 "experiments/avaturn_preview/final/avaturn_facekey_preview.blend",
                 "experiments/original_face/facekey_original.blend",
                 "experiments/maria_live_v6/final_candidate3/maria_facekey_v6.blend"):
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.touch()
    window = LiveLauncher(str(blender))
    window._monitor.stop()
    assert window.camera.value() == 1
    assert window.character.currentText() == "Existing Avaturn avatar"
    window.character.setCurrentIndex(2)
    window.start()
    assert launched and launched[0][1] == str(tmp_path / window.character.currentData())
    assert not window.character.isEnabled()
    window.stop()
    assert window.character.isEnabled()
    window.close()


def test_stop_after_failed_capture_allows_selecting_another_character(launcher):
    launcher.character.setEnabled(False)
    launcher._capture.running = False
    launcher.stop()
    assert launcher.character.isEnabled()
    assert launcher._port is None
    assert launcher._blender_process is None


def test_video_mode_selects_video_process_and_never_camera(app, tmp_path):
    video = tmp_path / "source.mp4"
    video.touch()
    window = LiveLauncher(video=str(video), start_seconds=35.0)
    window._monitor.stop()
    assert window.source.currentData() == "video"
    assert window.camera.value() == 1
    assert not window.camera.isEnabled()
    assert window.video.isEnabled()

    class FakeVideoCapture(FakeCapture):
        def __init__(self):
            super().__init__()
            self.args = None

        def setProcessEnvironment(self, environment):
            pass

        def setWorkingDirectory(self, path):
            pass

        def start(self, executable, args):
            self.args = args

    window._capture = FakeVideoCapture()
    window._port = 43123
    window._start_capture()
    window._capture_started()
    assert window._capture.args[:2] == ["-m", "facekey.video_preview"]
    assert "--video" in window._capture.args
    assert str(video) in window._capture.args
    assert window._capture.args[window._capture.args.index("--start-seconds") + 1] == "35.0"
    assert "--camera" not in window._capture.args
    assert not window.switch_button.isEnabled()
    window._capture.running = False
    window._capture_finished(0, QProcess.ExitStatus.NormalExit)
    assert "Video ended" in window.status.text()
    window.close()


def test_missing_video_does_not_start_blender(app, monkeypatch, tmp_path):
    window = LiveLauncher(video=str(tmp_path / "missing.mp4"))
    window._monitor.stop()
    launched = []
    monkeypatch.setattr(live_launcher.subprocess, "Popen", lambda *args, **kwargs: launched.append(args))
    window.start()
    assert not launched
    assert "existing local video" in window.status.text()
    window.close()
