"""Opt-in local IPC for the running expression inspector.

Requests are one newline-terminated JSON object per connection. All methods
run in the GUI event loop; WebEngine completion is acknowledged asynchronously.
The socket is restricted to the current user where Qt supports that option.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import math
from pathlib import Path
import tempfile
from typing import Any, Callable

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QLockFile, QObject
from PySide6.QtGui import QImage
from PySide6.QtNetwork import QLocalServer, QLocalSocket

MAX_REQUEST = 256 * 1024
MAX_PNG = 10 * 1024 * 1024
PROJECT_ROOT = Path(__file__).resolve().parents[3]


def _number(value: Any, label: str, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a number")
    value = float(value)
    if not math.isfinite(value) or not minimum <= value <= maximum:
        raise ValueError(f"{label} must be between {minimum} and {maximum}")
    return value


def _existing_file(value: Any) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("path must be a non-empty local path")
    path = Path(value).expanduser().resolve()
    if not path.is_file():
        raise ValueError("file does not exist")
    return path


def _png_bytes(image: QImage, max_width: int) -> tuple[bytes, int, int]:
    if image.isNull():
        raise ValueError("No image is currently available for this target")
    if image.width() > max_width:
        image = image.scaledToWidth(max_width)
    raw = QByteArray()
    buffer = QBuffer(raw)
    if not buffer.open(QIODevice.OpenModeFlag.WriteOnly) or not image.save(buffer, "PNG"):
        raise ValueError("Could not encode screenshot")
    data = bytes(raw)
    if len(data) > MAX_PNG:
        raise ValueError("Screenshot exceeds the size limit; use a smaller max_width")
    return data, image.width(), image.height()


class InspectorController:
    """Translate validated requests into ordinary inspector operations."""

    def __init__(self, window, output_root: Path = PROJECT_ROOT) -> None:
        self.window = window
        self.output_root = Path(output_root).resolve()

    def _ready(self) -> None:
        if not self.window.rows or self.window._model_poll.isActive():
            raise ValueError("Model is not ready; inspect status and wait for loading")

    def status(self) -> dict[str, Any]:
        w = self.window
        selected = w._selected_preset()
        return {
            "model": str(w.model_path) if w.model_path else None,
            "model_ready": bool(w.rows) and not w._model_poll.isActive(),
            "model_status": w.state_label.text(),
            "video": str(w.video_path) if w.video_path else None,
            "analysis": str(w.analysis_path) if w.analysis_path else None,
            "position_seconds": w.player.position() / 1000,
            "duration_seconds": w.player.duration() / 1000,
            "playback_state": w.player.playbackState().name,
            "loop_tracked": w.loop_tracked.isChecked(),
            "smoothing_percent": w.smoothing.value(),
            "gap_ms": w.gap_ms.value(),
            "interpolated_samples": int(w.motion.bridged.sum()) if w.motion else 0,
            "interpolated": bool(w.motion and w._last_index is not None
                                 and w.motion.bridged[w._last_index] and w.mode.currentIndex() == 0),
            "sample_status": w.sample_status.text(),
            "mode": ("video", "manual", "preset")[w.mode.currentIndex()],
            "response": "avaturn" if w.avatar_tuning.isChecked() else "direct",
            "landmark_response": bool(w.current_sample and "fitted" in w.current_sample
                                      and w.avatar_tuning.isChecked() and w.mode.currentIndex() == 0),
            "head_rig": w.head_rig,
            "head_gain": w.head_gain.value(),
            "head_status": w.head_label.text(),
            "head_pitch_yaw_roll_deg": w.applied_head,
            "tracking": bool(w.current_sample and w.current_sample["valid"] and w.mode.currentIndex() == 0),
            "preset": selected[0] if selected else None,
            "preset_intensity": w.preset_intensity.value() / 100,
            "morph_count": len(w.rows),
        }

    def _row(self, name: Any):
        self._ready()
        if not isinstance(name, str) or name not in self.window.rows:
            raise ValueError("Unknown morph name")
        return self.window.rows[name]

    def _flush(self, result: Any, done: Callable[[Any], None]) -> None:
        # Queued after the control's runJavaScript calls; reply after they run.
        self.window.web.page().runJavaScript("true", lambda _result: done(result))

    def dispatch(self, method: str, params: dict[str, Any], done: Callable[[Any], None]) -> None:
        w = self.window
        if method == "status":
            state = self.status()
            if not state["model_ready"]:
                done(state)
                return
            def progress(raw):
                state["renderer"] = json.loads(raw) if isinstance(raw, str) else None
                done(state)
            w.web.page().runJavaScript("JSON.stringify(window.facekey && window.facekey.progress)", progress)
        elif method == "morphs":
            self._ready()
            name_filter = params.get("name")
            contains = params.get("contains")
            if name_filter is not None and (not isinstance(name_filter, str) or not name_filter):
                raise ValueError("name must be a non-empty string")
            if contains is not None and not isinstance(contains, str):
                raise ValueError("contains must be a string")
            done({"morphs": [{"name": name, "input": row.raw.text(), "gain": row.gain.value(),
                              "value": row.value.value(), "manual": row.override.isChecked()}
                             for name, row in w.rows.items()
                             if (name_filter is None or name == name_filter)
                             and (contains is None or contains.casefold() in name.casefold())]})
        elif method == "presets":
            from facekey.expression_presets import BUILTIN_PRESETS
            done({"builtin": list(BUILTIN_PRESETS), "custom": list(w.custom_presets)})
        elif method in ("view", "set_view"):
            self._ready()
            if method == "set_view":
                yaw = _number(params.get("yaw", 0), "yaw", -180, 180)
                pitch = _number(params.get("pitch", 0), "pitch", -80, 80)
                zoom = _number(params.get("zoom", 1), "zoom", 0.2, 5)
                operation = f"window.setFacekeyView({yaw},{pitch},{zoom})"
            else:
                operation = "window.getFacekeyView()"
            script = ("JSON.stringify((() => { try { return " + operation
                      + "; } catch (e) { return {error:String(e)}; } })())")
            def receive_view(raw: Any) -> None:
                try:
                    result = json.loads(raw) if isinstance(raw, str) else None
                    if not isinstance(result, dict) or "error" in result:
                        raise ValueError(str(result.get("error", "View control failed")) if isinstance(result, dict) else "View control failed")
                    done(result)
                except (ValueError, TypeError) as error:
                    done(_DeferredError(str(error)))
            w.web.page().runJavaScript(script, receive_view)
        elif method in ("set_morph", "set_gain"):
            row = self._row(params.get("name"))
            value = _number(params.get("value"), "value", 0, 1 if method == "set_morph" else 5)
            if method == "set_morph":
                row.override.setChecked(True)
                row.value.setValue(value)
                result = {"name": row.name, "value": row.value.value(), "manual": True}
            else:
                row.gain.setValue(value)
                result = {"name": row.name, "gain": row.gain.value()}
            self._flush(result, done)
        elif method == "set_response":
            self._ready()
            response = params.get("response")
            if response not in ("direct", "avaturn"):
                raise ValueError("response must be direct or avaturn")
            w.avatar_tuning.setChecked(response == "avaturn")
            self._flush({"response": response}, done)
        elif method == "set_mode":
            self._ready()
            mode = params.get("mode")
            if mode not in ("video", "manual", "preset"):
                raise ValueError("mode must be video, manual, or preset")
            w.mode.setCurrentIndex(("video", "manual", "preset").index(mode))
            self._flush({"mode": mode}, done)
        elif method == "preset":
            self._ready()
            name = params.get("name")
            category = params.get("category", "builtin")
            if not isinstance(name, str) or category not in ("builtin", "custom"):
                raise ValueError("preset requires a name and builtin/custom category")
            intensity = _number(params.get("intensity", 1), "intensity", 0, 1)
            index = next((i for i in range(w.preset_choice.count())
                          if w.preset_choice.itemData(i) in ((category, name), [category, name])), -1)
            if index < 0:
                raise ValueError("Unknown preset")
            previous = w.preset_choice.currentIndex()
            w.preset_choice.setCurrentIndex(index)
            if previous == index:
                w._preset_selected(index)
            w.preset_intensity.setValue(round(intensity * 100))
            self._flush({"name": name, "category": category,
                         "intensity": w.preset_intensity.value() / 100}, done)
        elif method == "set_smoothing":
            percent, gap_ms = params.get("percent"), params.get("gap_ms", w.gap_ms.value())
            if type(percent) is not int or not 0 <= percent <= 100:
                raise ValueError("percent must be an integer from 0 to 100")
            if type(gap_ms) is not int or not 0 <= gap_ms <= 250:
                raise ValueError("gap_ms must be an integer from 0 to 250")
            w.gap_ms.setValue(gap_ms)
            w.smoothing.setValue(percent)
            self._flush(self.status(), done)
        elif method == "set_head_gain":
            self._ready()
            w.head_gain.setValue(_number(params.get("gain"), "gain", 0, 2))
            self._flush(self.status(), done)
        elif method in ("play", "pause", "follow_video"):
            if w.video_path is None:
                raise ValueError("No video is loaded")
            {"play": w.start_playback, "pause": w.player.pause, "follow_video": w.follow_video}[method]()
            done({"requested": method, "playback_state": w.player.playbackState().name})
        elif method == "seek":
            if w.video_path is None:
                raise ValueError("No video is loaded")
            seconds = _number(params.get("seconds"), "seconds", 0, 86400)
            duration = w.player.duration() / 1000
            if duration <= 0:
                raise ValueError("Video duration is not ready")
            if seconds > duration:
                raise ValueError("Requested time is beyond video duration")
            w._seek(round(seconds * 1000))
            done({"requested_seconds": seconds, "position_seconds": w.player.position() / 1000,
                  "note": "Seeking can complete asynchronously; check status."})
        elif method in ("load_model", "load_video", "load_analysis"):
            path = _existing_file(params.get("path"))
            if method == "load_model" and path.suffix.lower() != ".glb":
                raise ValueError("Model must be a GLB file")
            if method == "load_analysis":
                # Validate before touching the current selection.
                from facekey.model_viewer.app import read_analysis
                read_analysis(path)
            getattr(w, method)(path)
            done({"path": str(path), "state": "loading" if method != "load_analysis" else "loaded"})
        elif method == "screenshot":
            self._capture(params, done)
        else:
            raise ValueError("Unknown method")

    def _capture(self, params: dict[str, Any], done: Callable[[Any], None]) -> None:
        target = params.get("target", "model")
        if target not in ("model", "video", "window"):
            raise ValueError("target must be model, video, or window")
        max_width = params.get("max_width", 1600)
        if isinstance(max_width, bool) or not isinstance(max_width, int) or not 64 <= max_width <= 2048:
            raise ValueError("max_width must be an integer between 64 and 2048")
        path_value = params.get("path")
        output = None
        if path_value is not None:
            if not isinstance(path_value, str) or not path_value.strip():
                raise ValueError("path must be a non-empty local path")
            output = Path(path_value).expanduser().resolve()
            if output.suffix.lower() != ".png" or not output.is_relative_to(self.output_root):
                raise ValueError("Screenshot path must be a PNG inside the project workspace")
            if not output.parent.is_dir():
                raise ValueError("Screenshot parent directory does not exist")
            if output.exists() and params.get("overwrite") is not True:
                raise ValueError("Screenshot path exists; supply overwrite=true explicitly")
        if "overwrite" in params and not isinstance(params["overwrite"], bool):
            raise ValueError("overwrite must be a boolean")

        def finish(data: bytes, width: int, height: int, frame_start_us: int | None = None) -> None:
            if not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data) > MAX_PNG:
                raise ValueError("Invalid or oversized PNG screenshot")
            result = {"mime_type": "image/png", "target": target, "width": width, "height": height,
                      "position_seconds": self.window.player.position() / 1000,
                      "sample_status": self.window.sample_status.text()}
            # QMediaPlayer position and the displayed frame can differ while a
            # seek is decoding. Keep Qt's own frame time explicit and do not
            # infer it from a frame index or claim that a seek has completed.
            if target == "video":
                result["video_frame_start_us"] = frame_start_us
            index = self.window._last_index
            if index is not None and self.window.current_sample is not None and 0 <= index < len(self.window.times):
                result["sample_source_timestamp_seconds"] = self.window.times[index]
            else:
                result["sample_source_timestamp_seconds"] = None
            if output is not None:
                with output.open("wb" if params.get("overwrite") is True else "xb") as file:
                    file.write(data)
                result["path"] = str(output)
            else:
                result["data"] = base64.b64encode(data).decode("ascii")
            done(result)

        if target == "model":
            self._ready()
            script = ("JSON.stringify((() => { try { return window.captureFacekeyFrame("
                      + str(max_width) + "); } catch (e) { return {error:String(e)}; } })())")
            def receive(raw: Any) -> None:
                try:
                    result = json.loads(raw) if isinstance(raw, str) else None
                    if not isinstance(result, dict) or "error" in result:
                        raise ValueError(str(result.get("error", "Model capture failed")) if isinstance(result, dict) else "Model capture failed")
                    value = result.get("data", "")
                    if not isinstance(value, str) or not value.startswith("data:image/png;base64,"):
                        raise ValueError("Model capture did not return a PNG")
                    data = base64.b64decode(value.split(",", 1)[1], validate=True)
                    finish(data, int(result["width"]), int(result["height"]))
                except (ValueError, OSError, KeyError, TypeError, binascii.Error) as error:
                    done(_DeferredError(str(error)))
            self.window.web.page().runJavaScript(script, receive)
        else:
            frame = self.window.video_widget.videoSink().videoFrame() if target == "video" else None
            image = frame.toImage() if frame is not None else self.window.grab().toImage()
            data, width, height = _png_bytes(image, max_width)
            timestamp = frame.startTime() if frame is not None else -1
            finish(data, width, height, timestamp if timestamp >= 0 else None)


class _DeferredError:
    def __init__(self, message: str) -> None:
        self.message = message


class InspectorIPCServer(QObject):
    """One bounded request per local socket; no server is started by default."""
    def __init__(self, window, endpoint: str, output_root: Path = PROJECT_ROOT) -> None:
        super().__init__(window)
        if not isinstance(endpoint, str) or not endpoint or len(endpoint) > 100 or any(c in endpoint for c in "/\\\0"):
            raise ValueError("Endpoint must be a short local name without path separators")
        self.controller = InspectorController(window, output_root)
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.server.newConnection.connect(self._accept)
        # On Windows multiple servers can listen on the same named pipe.
        # Protect the endpoint with a per-user lock so commands cannot be
        # delivered nondeterministically to a second inspector instance.
        lock_dir = Path(tempfile.gettempdir()) / "facekey-inspector-locks"
        lock_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        lock_name = hashlib.sha256(endpoint.encode("utf-8")).hexdigest() + ".lock"
        self._endpoint_lock = QLockFile(str(lock_dir / lock_name))
        self._endpoint_lock.setStaleLockTime(0)
        if not self._endpoint_lock.tryLock(0):
            raise RuntimeError("Control endpoint is already in use")
        # Never unlink or replace an existing name: it may belong to another app.
        if not self.server.listen(endpoint):
            self._endpoint_lock.unlock()
            raise RuntimeError("Could not start control endpoint: " + self.server.errorString())
        self.endpoint = endpoint
        self.clients: dict[QLocalSocket, bytearray] = {}

    def _accept(self) -> None:
        while self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()
            self.clients[socket] = bytearray()
            socket.readyRead.connect(lambda s=socket: self._read(s))
            socket.disconnected.connect(lambda s=socket: self._disconnected(s))

    def _disconnected(self, socket: QLocalSocket) -> None:
        self.clients.pop(socket, None)
        socket.deleteLater()

    def _reply(self, socket: QLocalSocket, request_id: Any, result: Any = None, error: str | None = None) -> None:
        if socket not in self.clients:
            return
        if isinstance(result, _DeferredError):
            error, result = result.message, None
        document = {"id": request_id, "ok": error is None}
        document["result" if error is None else "error"] = result if error is None else error
        socket.write((json.dumps(document, allow_nan=False, separators=(",", ":")) + "\n").encode("utf-8"))
        socket.flush()
        socket.disconnectFromServer()

    def _read(self, socket: QLocalSocket) -> None:
        if socket not in self.clients:
            return
        buffer = self.clients[socket]
        buffer.extend(bytes(socket.readAll()))
        if len(buffer) > MAX_REQUEST:
            self._reply(socket, None, error="Request exceeds size limit")
            return
        if b"\n" not in buffer:
            return
        request_id = None
        try:
            line, remainder = bytes(buffer).split(b"\n", 1)
            if remainder.strip():
                raise ValueError("Only one request per connection is supported")
            request = json.loads(line)
            if not isinstance(request, dict):
                raise ValueError("Request must be an object")
            request_id = request.get("id")
            method, params = request.get("method"), request.get("params", {})
            if not isinstance(method, str) or not isinstance(params, dict):
                raise ValueError("method must be a string and params an object")
            self.controller.dispatch(method, params,
                                     lambda result: self._reply(socket, request_id, result=result))
        except (ValueError, OSError, TypeError, json.JSONDecodeError) as error:
            self._reply(socket, request_id, error=str(error))
