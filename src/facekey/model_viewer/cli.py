"""Control a running, opt-in FaceKey Expression Inspector over local IPC.

Example: python -m facekey.model_viewer.cli --endpoint SESSION status
All successful results are JSON. The CLI never starts a webcam or an app.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from facekey.model_viewer.control_tools import validate_arguments


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("--endpoint", default=os.environ.get("FACEKEY_INSPECTOR_ENDPOINT", ""),
                        help="Name of a running --control-endpoint (or FACEKEY_INSPECTOR_ENDPOINT)")
    commands = result.add_subparsers(dest="command", required=True)
    for name in ("status", "presets", "play", "pause", "view", "follow-video"):
        commands.add_parser(name)
    command = commands.add_parser("set-head-gain")
    command.add_argument("gain", type=float)
    command = commands.add_parser("set-smoothing")
    command.add_argument("percent", type=int)
    command.add_argument("--gap-ms", type=int)
    command = commands.add_parser("morphs")
    command.add_argument("--name", help="Exact morph name")
    command.add_argument("--contains", help="Filter morph names by substring")
    for name in ("set-morph", "set-gain"):
        command = commands.add_parser(name)
        command.add_argument("name")
        command.add_argument("value", type=float)
    command = commands.add_parser("set-mode")
    command.add_argument("mode", choices=("video", "manual", "preset"))
    command = commands.add_parser("set-response")
    command.add_argument("response", choices=("direct", "avaturn"))
    command = commands.add_parser("set-view")
    command.add_argument("--yaw", type=float, default=0, help="Horizontal angle in degrees (-180 to 180)")
    command.add_argument("--pitch", type=float, default=0, help="Vertical angle in degrees (-80 to 80)")
    command.add_argument("--zoom", type=float, default=1, help="Zoom factor relative to the initial view (0.2–5)")
    command = commands.add_parser("preset")
    command.add_argument("name")
    command.add_argument("--intensity", type=float)
    command.add_argument("--category", choices=("builtin", "custom"))
    command = commands.add_parser("seek")
    command.add_argument("seconds", type=float)
    for name in ("load-model", "load-video", "load-analysis"):
        command = commands.add_parser(name)
        command.add_argument("path")
    command = commands.add_parser("screenshot")
    command.add_argument("--target", choices=("model", "video", "window"), default="model")
    command.add_argument("--output", required=True, help="Local PNG output path")
    command.add_argument("--overwrite", action="store_true", help="Allow replacing the output file")
    command.add_argument("--max-width", type=int, default=800, help="Maximum PNG width in pixels (64–2048)")
    return result


def arguments_for(namespace: argparse.Namespace) -> tuple[str, dict]:
    command = namespace.command.replace("-", "_")
    data = vars(namespace).copy()
    data.pop("endpoint", None)
    data.pop("command", None)
    if command == "screenshot":
        data["path"] = data.pop("output")
    data = {key: value for key, value in data.items() if value is not None}
    return validate_arguments("inspector_" + command, data)


def main() -> None:
    argument_parser = parser()
    args = argument_parser.parse_args()
    if not args.endpoint.strip():
        argument_parser.error("Specify --endpoint or FACEKEY_INSPECTOR_ENDPOINT")
    try:
        method, params = arguments_for(args)
        from facekey.model_viewer.ipc_client import request
        result = request(args.endpoint, method, params)
        print(json.dumps(result, ensure_ascii=True, allow_nan=False, indent=2))
    except (ImportError, OSError, RuntimeError, ValueError, TypeError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=True), file=sys.stderr)
        raise SystemExit(1) from error


if __name__ == "__main__":
    main()
