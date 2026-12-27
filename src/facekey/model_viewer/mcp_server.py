"""Local stdio MCP adapter for an opt-in FaceKey inspector control endpoint.

Implements the tools subset of MCP protocol 2025-06-18 over newline-delimited
JSON-RPC. It does not listen on a network port, start an inspector, or open a
camera. The controlling client must choose an already-running local endpoint.
"""
from __future__ import annotations

import argparse
import base64
import binascii
import json
import os
import sys
from typing import Any, BinaryIO, Callable

from facekey.model_viewer.control_tools import mcp_tools, validate_arguments

PROTOCOL_VERSION = "2025-06-18"
MAX_MESSAGE_BYTES = 1024 * 1024
MAX_IMAGE_BYTES = 10 * 1024 * 1024


def _error(code: int, message: str, request_id: Any = None) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _tool_result(value: Any) -> dict[str, Any]:
    """Return PNG inline for screenshots; all other responses remain JSON text."""
    if isinstance(value, dict) and value.get("mime_type") == "image/png" and "data" in value:
        data = value["data"]
        if not isinstance(data, str) or len(data) > (MAX_IMAGE_BYTES * 4 // 3 + 8):
            raise ValueError("Inspector returned an invalid or oversized image")
        try:
            decoded = base64.b64decode(data, validate=True)
        except (binascii.Error, ValueError) as error:
            raise ValueError("Inspector returned invalid base64 image data") from error
        if len(decoded) > MAX_IMAGE_BYTES or not decoded.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("Inspector returned an invalid or oversized PNG")
        metadata = {key: item for key, item in value.items() if key != "data"}
        return {"content": [{"type": "text", "text": json.dumps(metadata, ensure_ascii=False, allow_nan=False)},
                            {"type": "image", "data": data, "mimeType": "image/png"}], "isError": False}
    return {"content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False, allow_nan=False)}],
            "isError": False}


class InspectorMCP:
    """Minimal MCP tools server; request_fn is injectable for functional tests."""

    def __init__(self, endpoint: str, request_fn: Callable[..., Any] | None = None) -> None:
        if not isinstance(endpoint, str) or not endpoint.strip():
            raise ValueError("An inspector control endpoint is required")
        self.endpoint = endpoint
        self._request_fn = request_fn
        self.initialized = False

    def _call_inspector(self, method: str, args: dict[str, Any]) -> Any:
        if self._request_fn is None:
            # Import lazily so initialize and tool discovery do not require Qt
            # initialization or a currently running inspector.
            from facekey.model_viewer.ipc_client import request
            self._request_fn = request
        if method == "screenshot" and "max_width" not in args:
            args = {**args, "max_width": 800}
        return self._request_fn(self.endpoint, method, args)

    def handle(self, message: Any) -> dict[str, Any] | None:
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
            return _error(-32600, "Invalid JSON-RPC request")
        request_id = message.get("id")
        is_notification = "id" not in message
        if not is_notification and (isinstance(request_id, bool) or not isinstance(request_id, (int, str, type(None)))):
            return _error(-32600, "Invalid request id")
        method = message["method"]
        params = message.get("params", {})
        if not isinstance(params, dict):
            return None if is_notification else _error(-32602, "Parameters must be an object", request_id)
        if is_notification:
            # Includes notifications/initialized and notifications/cancelled.
            # This server sends no unsolicited notifications or requests.
            return None
        result: Any
        if method == "initialize":
            if not isinstance(params.get("protocolVersion"), str):
                return _error(-32602, "A protocolVersion is required", request_id)
            self.initialized = True
            result = {"protocolVersion": PROTOCOL_VERSION, "capabilities": {"tools": {"listChanged": False}},
                      "serverInfo": {"name": "facekey-expression-inspector", "version": "0.1.0"},
                      "instructions": "Connects to a user-enabled local inspector. Values are visual controls, not verified measurements."}
        elif method == "ping":
            result = {}
        elif not self.initialized:
            return _error(-32002, "Initialize the MCP session first", request_id)
        elif method == "tools/list":
            if params.get("cursor") is not None:
                return _error(-32602, "This server has no additional tool pages", request_id)
            result = {"tools": mcp_tools()}
        elif method == "tools/call":
            try:
                name = params.get("name")
                if not isinstance(name, str):
                    raise ValueError("Tool name must be a string")
                ipc_method, args = validate_arguments(name, params.get("arguments", {}))
            except ValueError as error:
                return _error(-32602, str(error), request_id)
            try:
                result = _tool_result(self._call_inspector(ipc_method, args))
            except (ImportError, OSError, RuntimeError, ValueError, TypeError) as error:
                result = {"content": [{"type": "text", "text": str(error)}], "isError": True}
        else:
            return _error(-32601, "Method not found", request_id)
        return {"jsonrpc": "2.0", "id": request_id, "result": result}


def serve(server: InspectorMCP, input_stream: BinaryIO, output_stream: BinaryIO) -> None:
    """Read one UTF-8 JSON-RPC message per line; stdout contains protocol only."""
    while True:
        line = input_stream.readline(MAX_MESSAGE_BYTES + 1)
        if not line:
            return
        if len(line) > MAX_MESSAGE_BYTES:
            while not line.endswith(b"\n"):
                line = input_stream.readline(MAX_MESSAGE_BYTES + 1)
                if not line:
                    break
            response = _error(-32600, "Message exceeds size limit")
        else:
            try:
                message = json.loads(line.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                response = _error(-32700, "Invalid JSON")
            else:
                response = server.handle(message)
        if response is not None:
            output_stream.write((json.dumps(response, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n").encode("utf-8"))
            output_stream.flush()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint", default=os.environ.get("FACEKEY_INSPECTOR_ENDPOINT", ""),
                        help="Name of a running --control-endpoint (or FACEKEY_INSPECTOR_ENDPOINT)")
    args = parser.parse_args()
    if not args.endpoint.strip():
        parser.error("Specify --endpoint or FACEKEY_INSPECTOR_ENDPOINT")
    serve(InspectorMCP(args.endpoint), sys.stdin.buffer, sys.stdout.buffer)


if __name__ == "__main__":
    main()
