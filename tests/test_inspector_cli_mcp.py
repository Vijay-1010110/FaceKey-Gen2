"""Functional tests for the local CLI and MCP adapters (no camera/GUI)."""
import base64
import io
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from facekey.model_viewer.cli import arguments_for, parser
from facekey.model_viewer.control_tools import TOOL_SPECS, validate_arguments
from facekey.model_viewer.mcp_server import InspectorMCP, PROTOCOL_VERSION, serve


def test_cli_maps_typed_commands_and_validates_ranges(tmp_path):
    args = parser().parse_args(["--endpoint", "test", "set-morph", "jawOpen", "0.4"])
    assert arguments_for(args) == ("set_morph", {"name": "jawOpen", "value": 0.4})
    args = parser().parse_args(["--endpoint", "test", "screenshot", "--target", "model", "--output", str(tmp_path / "view.png")])
    assert arguments_for(args) == ("screenshot", {"target": "model", "path": str(tmp_path / "view.png"), "overwrite": False, "max_width": 800})
    args = parser().parse_args(["--endpoint", "test", "morphs", "--name", "jawOpen"])
    assert arguments_for(args) == ("morphs", {"name": "jawOpen"})
    args = parser().parse_args(["--endpoint", "test", "set-view", "--yaw", "25", "--pitch", "-10", "--zoom", "2"])
    assert arguments_for(args) == ("set_view", {"yaw": 25.0, "pitch": -10.0, "zoom": 2.0})
    args = parser().parse_args(["--endpoint", "test", "set-view", "--zoom", "6"])
    with pytest.raises(ValueError):
        arguments_for(args)
    args = parser().parse_args(["--endpoint", "test", "preset", "Happy", "--intensity", "2"])
    with pytest.raises(ValueError):
        arguments_for(args)


def test_validators_reject_unexpected_and_nonfinite_values():
    with pytest.raises(ValueError):
        validate_arguments("inspector_set_morph", {"name": "jawOpen", "value": True})
    with pytest.raises(ValueError):
        validate_arguments("inspector_set_morph", {"name": "jawOpen", "value": float("nan")})
    with pytest.raises(ValueError):
        validate_arguments("inspector_status", {"extra": 1})
    with pytest.raises(ValueError):
        validate_arguments("inspector_unknown", {})


def test_mcp_protocol_initialization_discovery_and_tool_call():
    seen = []
    def request(endpoint, method, params):
        seen.append((endpoint, method, params))
        return {"mode": "video", "position_seconds": 35.1}
    server = InspectorMCP("private-test", request)
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": PROTOCOL_VERSION}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "inspector_set_morph", "arguments": {"name": "jawOpen", "value": .4}}},
    ]
    source = io.BytesIO(b"".join((json.dumps(m) + "\n").encode() for m in messages))
    sink = io.BytesIO()
    serve(server, source, sink)
    responses = [json.loads(line) for line in sink.getvalue().splitlines()]
    assert [row["id"] for row in responses] == [1, 2, 3]
    assert responses[0]["result"]["protocolVersion"] == PROTOCOL_VERSION
    assert len(responses[1]["result"]["tools"]) == len(TOOL_SPECS)
    assert json.loads(responses[2]["result"]["content"][0]["text"])["position_seconds"] == 35.1
    assert seen == [("private-test", "set_morph", {"name": "jawOpen", "value": .4})]


def test_mcp_screenshot_as_native_image_and_error_propagation():
    png = b"\x89PNG\r\n\x1a\n" + b"fixture"
    def request(endpoint, method, params):
        if method == "screenshot":
            return {"mime_type": "image/png", "data": base64.b64encode(png).decode()}
        raise RuntimeError("Inspector is not running")
    server = InspectorMCP("test", request)
    server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": PROTOCOL_VERSION}})
    response = server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "inspector_screenshot", "arguments": {"target": "model"}}})
    assert response["result"]["content"][1] == {"type": "image", "mimeType": "image/png", "data": base64.b64encode(png).decode()}
    response = server.handle({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "inspector_status"}})
    assert response["result"]["isError"] is True
    assert "not running" in response["result"]["content"][0]["text"]


def test_stdio_process_has_only_protocol_output():
    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src") + os.pathsep + env.get("PYTHONPATH", "")
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": PROTOCOL_VERSION}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "inspector_set_morph", "arguments": {"name": "jawOpen", "value": 2}}},
    ]
    process = subprocess.run([sys.executable, "-m", "facekey.model_viewer.mcp_server", "--endpoint", "test"],
                             input="".join(json.dumps(r) + "\n" for r in requests), capture_output=True,
                             text=True, env=env, timeout=20, check=True)
    output = [json.loads(line) for line in process.stdout.splitlines()]
    assert [item["id"] for item in output] == [1, 2, 3]
    assert output[2]["error"]["code"] == -32602
