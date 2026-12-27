"""Shared descriptions for the opt-in local inspector control interface.

These tools manipulate a running inspector; they do not launch a camera or a
viewer. JSON Schemas make the same commands discoverable through MCP.
"""
from __future__ import annotations

import math
from typing import Any


def _schema(properties: dict[str, Any] | None = None, required: list[str] | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {"type": "object", "properties": properties or {}, "additionalProperties": False}
    if required:
        result["required"] = required
    return result


_name = {"type": "string", "minLength": 1}
_weight = {"type": "number", "minimum": 0, "maximum": 1}
_path = {"type": "string", "minLength": 1, "description": "Path on the same computer as the inspector."}

# (MCP name, local IPC method, description, JSON Schema)
TOOL_SPECS: tuple[tuple[str, str, str, dict[str, Any]], ...] = (
    ("inspector_status", "status", "Inspect loaded files, playback, pose mode and tracking state.", _schema()),
    ("inspector_morphs", "morphs", "List morph controls, optionally restricted by exact name or substring.",
     _schema({"name": _name, "contains": _name})),
    ("inspector_presets", "presets", "List the available built-in and loaded custom artistic presets.", _schema()),
    ("inspector_set_response", "set_response", "Choose direct video weights or tuned Avaturn video weights.",
     _schema({"response": {"type": "string", "enum": ["direct", "avaturn"]}}, ["response"])),
    ("inspector_view", "view", "Read the model camera angle and zoom.", _schema()),
    ("inspector_set_view", "set_view", "Set the model camera angle and zoom for inspection.",
     _schema({"yaw": {"type": "number", "minimum": -180, "maximum": 180},
              "pitch": {"type": "number", "minimum": -80, "maximum": 80},
              "zoom": {"type": "number", "minimum": 0.2, "maximum": 5}})),
    ("inspector_set_morph", "set_morph", "Set a named morph weight as a manual override.",
     _schema({"name": _name, "value": _weight}, ["name", "value"])),
    ("inspector_set_gain", "set_gain", "Set a visual gain for a video-driven morph; source measurements are unchanged.",
     _schema({"name": _name, "value": {"type": "number", "minimum": 0, "maximum": 5}}, ["name", "value"])),
    ("inspector_set_mode", "set_mode", "Choose video estimates, manual controls, or an artistic preset.",
     _schema({"mode": {"type": "string", "enum": ["video", "manual", "preset"]}}, ["mode"])),
    ("inspector_preset", "preset", "Apply an artistic preset by name and optional intensity.",
     _schema({"name": _name, "intensity": _weight,
              "category": {"type": "string", "enum": ["builtin", "custom"]}}, ["name"])),
    ("inspector_play", "play", "Play and use video mode when a matching analysis is loaded.", _schema()),
    ("inspector_follow_video", "follow_video", "Clear manual locks, enable head tracking and play from a detected face.", _schema()),
    ("inspector_set_smoothing", "set_smoothing", "Set video smoothing strength and optional maximum gap span in milliseconds. Zero disables each feature.",
     _schema({"percent": {"type": "integer", "minimum": 0, "maximum": 100},
              "gap_ms": {"type": "integer", "minimum": 0, "maximum": 250}}, ["percent"])),
    ("inspector_set_head_gain", "set_head_gain", "Set head rotation strength. Zero disables head motion.",
     _schema({"gain": {"type": "number", "minimum": 0, "maximum": 2}}, ["gain"])),
    ("inspector_pause", "pause", "Pause the selected local reference video.", _schema()),
    ("inspector_seek", "seek", "Seek the local reference video to a position in seconds.",
     _schema({"seconds": {"type": "number", "minimum": 0}}, ["seconds"])),
    ("inspector_load_model", "load_model", "Open a local GLB model in the inspector.", _schema({"path": _path}, ["path"])),
    ("inspector_load_video", "load_video", "Open a local reference video without using a camera.", _schema({"path": _path}, ["path"])),
    ("inspector_load_analysis", "load_analysis", "Open an existing local timestamped FaceKey JSONL analysis.", _schema({"path": _path}, ["path"])),
    ("inspector_screenshot", "screenshot", "Capture the model, video, or window as PNG. With no path, return the image directly.",
     _schema({"target": {"type": "string", "enum": ["model", "video", "window"]},
              "path": _path, "overwrite": {"type": "boolean"},
              "max_width": {"type": "integer", "minimum": 64, "maximum": 2048,
                            "description": "Downsampled image width, default 800."}}, ["target"])),
)

TOOLS_BY_NAME = {name: (method, schema) for name, method, _description, schema in TOOL_SPECS}


def mcp_tools() -> list[dict[str, Any]]:
    return [{"name": name, "description": description, "inputSchema": schema}
            for name, _method, description, schema in TOOL_SPECS]


def validate_arguments(name: str, arguments: Any) -> tuple[str, dict[str, Any]]:
    """Validate the narrow tool schemas before forwarding anything to Qt."""
    if name not in TOOLS_BY_NAME:
        raise ValueError(f"Unknown inspector tool: {name}")
    method, schema = TOOLS_BY_NAME[name]
    if not isinstance(arguments, dict):
        raise ValueError("Tool arguments must be an object")
    properties = schema["properties"]
    missing = set(schema.get("required", [])) - set(arguments)
    extra = set(arguments) - set(properties)
    if missing or extra:
        raise ValueError(f"Missing arguments: {sorted(missing)}; unexpected arguments: {sorted(extra)}")
    for key, value in arguments.items():
        spec = properties[key]
        expected = spec["type"]
        if expected == "string":
            if not isinstance(value, str) or len(value) < spec.get("minLength", 0):
                raise ValueError(f"{key} must be a nonempty string")
        elif expected in ("number", "integer"):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{key} must be a number")
            if expected == "integer" and not isinstance(value, int):
                raise ValueError(f"{key} must be an integer")
            try:
                finite = math.isfinite(value)
            except OverflowError:
                finite = False
            if not finite or value < spec.get("minimum", -math.inf) or value > spec.get("maximum", math.inf):
                raise ValueError(f"{key} is outside its supported range")
        elif expected == "boolean" and not isinstance(value, bool):
            raise ValueError(f"{key} must be a boolean")
        if "enum" in spec and value not in spec["enum"]:
            raise ValueError(f"{key} must be one of {spec['enum']}")
    return method, arguments
