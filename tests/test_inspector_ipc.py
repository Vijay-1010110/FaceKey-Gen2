from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import uuid

import pytest
from PySide6.QtGui import QImage

from facekey.model_viewer.ipc import InspectorController
from facekey.model_viewer.ipc_client import request


class _Field:
    def __init__(self, value=None):
        self.current = value

    def value(self):
        return self.current

    def setValue(self, value):
        self.current = value

    def setChecked(self, value):
        self.current = value

    def isChecked(self):
        return self.current


def _controller(tmp_path: Path):
    row = SimpleNamespace(name="jawOpen", value=_Field(0.0), gain=_Field(1.0), override=_Field(False))
    page = SimpleNamespace(runJavaScript=lambda _script, callback: callback(True))
    window = SimpleNamespace(rows={"jawOpen": row}, _model_poll=SimpleNamespace(isActive=lambda: False),
                             web=SimpleNamespace(page=lambda: page))
    return InspectorController(window, tmp_path), row


def test_manual_morph_validates_before_mutating_and_acks(tmp_path):
    controller, row = _controller(tmp_path)
    results = []
    controller.dispatch("set_morph", {"name": "jawOpen", "value": .65}, results.append)
    assert row.value.value() == .65
    assert row.override.isChecked()
    assert results == [{"name": "jawOpen", "value": .65, "manual": True}]
    with pytest.raises(ValueError):
        controller.dispatch("set_morph", {"name": "jawOpen", "value": float("nan")}, results.append)
    assert row.value.value() == .65
    with pytest.raises(ValueError):
        controller.dispatch("set_morph", {"name": "missing", "value": .2}, results.append)


def test_screenshot_refuses_paths_outside_workspace(tmp_path):
    controller, _ = _controller(tmp_path)
    with pytest.raises(ValueError, match="inside the project"):
        controller.dispatch("screenshot", {"target": "model", "path": str(tmp_path.parent / "outside.png")}, lambda _: None)
    with pytest.raises(ValueError, match="max_width"):
        controller.dispatch("screenshot", {"max_width": 100000}, lambda _: None)


def test_fast_reply_survives_missing_write_signal(monkeypatch):
    """A completed operation is acknowledged even if Qt's write signal races."""
    import json
    from facekey.model_viewer import ipc_client

    class FastSocket:
        def __init__(self):
            self.reply = b""
        def connectToServer(self, _endpoint):
            pass
        def waitForConnected(self, _timeout):
            return True
        def write(self, payload):
            ident = json.loads(payload)["id"]
            self.reply = (json.dumps({"id": ident, "ok": True, "result": {"paused": True}}) + "\n").encode()
            return len(payload)
        def bytesToWrite(self):
            return 1
        def waitForBytesWritten(self, _timeout):
            return False
        def bytesAvailable(self):
            return len(self.reply)
        def readAll(self):
            data, self.reply = self.reply, b""
            return data
        def abort(self):
            pass

    monkeypatch.setattr(ipc_client, "QLocalSocket", FastSocket)
    monkeypatch.setattr(ipc_client, "QCoreApplication", SimpleNamespace(instance=lambda: object()))
    assert ipc_client.request("test", "pause") == {"paused": True}


def test_video_screenshot_reports_actual_qt_frame_time(tmp_path):
    controller, _ = _controller(tmp_path)
    image = QImage(4, 3, QImage.Format.Format_RGB32)
    image.fill(0)
    frame = SimpleNamespace(toImage=lambda: image, startTime=lambda: 40_250_000)
    controller.window.video_widget = SimpleNamespace(videoSink=lambda: SimpleNamespace(videoFrame=lambda: frame))
    controller.window.player = SimpleNamespace(position=lambda: 40_500)
    controller.window.sample_status = SimpleNamespace(text=lambda: "Detected")
    controller.window._last_index = 0
    controller.window.current_sample = {"valid": True}
    controller.window.times = [40.29]
    results = []
    controller.dispatch("screenshot", {"target": "video", "path": str(tmp_path / "frame.png")}, results.append)
    assert results[0]["position_seconds"] == 40.5
    assert results[0]["video_frame_start_us"] == 40_250_000
    assert results[0]["sample_source_timestamp_seconds"] == 40.29
    assert (tmp_path / "frame.png").read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


def test_local_server_round_trip_and_duplicate_endpoint():
    endpoint = "facekey-test-" + uuid.uuid4().hex
    code = r'''
import sys
from PySide6.QtCore import QCoreApplication, QObject
from facekey.model_viewer.ipc import InspectorIPCServer
app = QCoreApplication([])
owner = QObject()
owner.custom_presets = {"Custom pose": {}}
server = InspectorIPCServer(owner, sys.argv[1])
try:
    InspectorIPCServer(owner, sys.argv[1])
except RuntimeError:
    print("READY", flush=True)
else:
    print("DUPLICATE_ALLOWED", flush=True)
app.exec()
'''
    env = os.environ.copy()
    src = str(Path(__file__).resolve().parents[1] / "src")
    env["PYTHONPATH"] = src + os.pathsep + env.get("PYTHONPATH", "")
    child = subprocess.Popen([sys.executable, "-c", code, endpoint], stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, env=env)
    try:
        assert child.stdout is not None
        ready = child.stdout.readline().strip()
        if not ready:
            detail = child.stderr.read() if child.stderr is not None else ""
            if sys.platform == "win32" and "Access is denied" in detail:
                pytest.skip("Windows sandbox denied local named-pipe creation")
            pytest.fail("Local IPC server failed to start: " + detail[-1500:])
        assert ready == "READY"
        # Windows named pipes can otherwise accept a second server on the
        # same name. Test the ownership lock across processes, not just twice
        # in the original process.
        duplicate = subprocess.run([sys.executable, "-c", code, endpoint], capture_output=True,
                                   text=True, env=env, timeout=10)
        assert duplicate.returncode != 0
        assert "already in use" in duplicate.stderr
        response = request(endpoint, "presets", timeout_ms=5000)
        assert "Happy" in response["builtin"]
        assert response["custom"] == ["Custom pose"]
        with pytest.raises(RuntimeError, match="Unknown method"):
            request(endpoint, "not_a_method", timeout_ms=5000)
    finally:
        child.terminate()
        child.wait(timeout=10)
