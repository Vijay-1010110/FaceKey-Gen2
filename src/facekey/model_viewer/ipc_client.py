"""Synchronous client for an explicitly enabled local inspector endpoint."""
from __future__ import annotations

import json
import time
import uuid
from typing import Any

from PySide6.QtCore import QCoreApplication
from PySide6.QtNetwork import QLocalSocket

MAX_RESPONSE = 16 * 1024 * 1024
_application = None


def request(endpoint: str, method: str, params: dict[str, Any] | None = None,
            timeout_ms: int = 10000) -> Any:
    """Send one request and return its result, or raise RuntimeError.

    This helper is intended for separate CLI/MCP processes. Calling it on the
    inspector's GUI thread would block that same server's event loop.
    """
    global _application
    if not isinstance(endpoint, str) or not endpoint or len(endpoint) > 100 or any(c in endpoint for c in "/\\\0"):
        raise ValueError("Endpoint must be a short local name")
    if not isinstance(method, str) or not method or not isinstance(params or {}, dict):
        raise ValueError("method must be a string and params an object")
    if isinstance(timeout_ms, bool) or not isinstance(timeout_ms, int) or not 1 <= timeout_ms <= 120000:
        raise ValueError("timeout_ms must be an integer from 1 to 120000")
    if QCoreApplication.instance() is None:
        _application = QCoreApplication([])
    socket = QLocalSocket()
    deadline = time.monotonic() + timeout_ms / 1000
    def remaining() -> int:
        return max(1, int((deadline - time.monotonic()) * 1000))
    socket.connectToServer(endpoint)
    if not socket.waitForConnected(remaining()):
        raise RuntimeError(f"Inspector endpoint unavailable: {socket.errorString()}")
    ident = uuid.uuid4().hex
    try:
        payload = (json.dumps({"id": ident, "method": method, "params": params or {}},
                              allow_nan=False, separators=(",", ":")) + "\n").encode("utf-8")
        if len(payload) > 256 * 1024:
            raise ValueError("Request exceeds size limit")
        if socket.write(payload) < 0:
            raise RuntimeError("Failed to write inspector request")
        if socket.bytesToWrite():
            # A fast server can process and reply before Qt reports a write
            # notification; waitForBytesWritten may then return False even
            # though the operation succeeded. The matching response below,
            # rather than the transient write signal, confirms the request.
            socket.waitForBytesWritten(remaining())
        response = bytearray()
        while b"\n" not in response:
            if socket.bytesAvailable() == 0 and not socket.waitForReadyRead(remaining()):
                raise RuntimeError(f"Inspector did not respond: {socket.errorString()}")
            response.extend(bytes(socket.readAll()))
            if len(response) > MAX_RESPONSE:
                raise RuntimeError("Inspector response exceeds size limit")
            if time.monotonic() >= deadline and b"\n" not in response:
                raise RuntimeError("Inspector request timed out")
        try:
            document = json.loads(response.split(b"\n", 1)[0])
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise RuntimeError("Inspector returned invalid JSON") from error
        if not isinstance(document, dict) or document.get("id") != ident or not isinstance(document.get("ok"), bool):
            raise RuntimeError("Inspector returned an invalid response")
        if not document["ok"]:
            raise RuntimeError(str(document.get("error", "Unknown inspector error")))
        return document.get("result")
    finally:
        socket.abort()
