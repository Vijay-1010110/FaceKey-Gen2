# Programmatic inspector control

The expression inspector has a local CLI and an MCP stdio server. They control
the same running inspector the user sees, without desktop UI automation,
opening a camera, or uploading the video. The model and control values are
experimental visual tools; they do not establish expression accuracy.

## Start a controllable inspector

Run `run_expression_inspector.bat` from the project. It enables the local
endpoint `facekey-lab` for that instance. An inspector opened before this
feature was added must be reopened. Two instances cannot use the same endpoint;
set `FACEKEY_INSPECTOR_ENDPOINT` to a different short name before launching an
additional instance. This environment variable affects only the process where
it is set and its children.

The general Python entry point starts with control disabled unless
`--control-endpoint NAME` or `FACEKEY_INSPECTOR_ENDPOINT` is supplied. The
endpoint is a local Qt socket with user access restriction where Qt supports
it; no HTTP server or remote network listener is started. Only enable it when
local programmatic control is wanted. It can load local files and modify the
inspector's current preview pose.

## CLI

From the project directory in PowerShell, for the default endpoint:

```powershell
.\facekey_control.bat status
.\facekey_control.bat follow-video
.\facekey_control.bat set-head-gain 1.0
.\facekey_control.bat set-smoothing 70 --gap-ms 140
.\facekey_control.bat set-response avaturn
.\facekey_control.bat set-response direct
.\facekey_control.bat morphs --name jawOpen
.\facekey_control.bat preset Happy --intensity 0.5
.\facekey_control.bat set-morph jawOpen 0.6
.\facekey_control.bat set-view --yaw 25 --pitch 0 --zoom 2
.\facekey_control.bat screenshot --target model --output .\examples\inspector_view.png --max-width 640
```

The wrapper locates the project and uses `facekey-lab` by default. Set
`FACEKEY_INSPECTOR_ENDPOINT` or supply `--endpoint NAME` for another instance.
The module can also be invoked as `python -m facekey.model_viewer.cli` with
the project installed or `src` on `PYTHONPATH`. Other commands
include `presets`, `morphs --contains smile`, `set-gain`, `set-mode`, `play`,
`pause`, `seek SECONDS`, `load-model`, `load-video`, and `load-analysis`.
Use `view` to inspect the current camera angle and zoom, and `set-view` to
set a reproducible viewpoint around the current target. Angles are in degrees
and zoom is relative to the model's initial framing.
`set-morph` enables a manual override. Presets are artistic poses, and gains
change the display without changing saved video measurements. Use
`set-mode video` to return to video estimates. `--help` lists arguments.

`set-response` (MCP `inspector_set_response`) selects either the Avaturn
video adjustments or direct estimates. This affects video-driven rows only.
`status` reports the selection as `response`. Loading a new model resets
this choice according to its filename. Both paths blend all active targets.

`play` switches a preset or manual pose back to video mode when analysis
matches the video. `follow-video` (MCP `inspector_follow_video`) also
clears individual locks and seeks the next detection if necessary.
`set-head-gain` (MCP `inspector_set_head_gain`) accepts 0 through 2.
Rotation is independent of the interactive orbit camera. `status` reports
rig support, tracking mode, head status and the most recent requested
[pitch, yaw, roll] in degrees. A held pose is not a new observation.
The CLI and MCP status response also reports `loop_tracked` and, when the
model is ready, `renderer`. Compare two status calls during playback.
`poses` counts received pose updates, `drawnPose` is the last pose number
submitted by the WebGL animation loop and `draws` counts those render calls.
The `subframes` counter tracks draws between video keys. Screenshot
renders are excluded. These counters do not measure monitor
presentation, and a minimized window may throttle rendering.

`set-smoothing` (MCP `inspector_set_smoothing`) takes integer `percent`
from 0 to 100 and optional `gap_ms` from 0 to 250. Zero disables each
option independently. Status reports `smoothing_percent`, `gap_ms`,
`interpolated_samples` and whether the current video sample uses a gap
repair (`interpolated`). Interpolation does not change detection validity.

Screenshot targets are `model`, `video`, and `window`. The CLI writes PNGs
only under the project directory, refuses to overwrite unless explicitly
requested, and reports image size, playback position and sample status. A video
frame may not be available until playback has started; seeking can also take
time. A video screenshot reports Qt's actual frame start time in microseconds
when available; do not assume the player position and decoded frame match
immediately after a seek. The source analysis retains its own presentation
timestamps. Model snapshots can be inspected directly as image files.

## MCP

`run_expression_inspector_mcp.bat` starts a local MCP **stdio** server for
`facekey-lab`. It does not start the inspector. Its 16 tools expose status,
filtered morphs, presets, pose and gain changes, playback, local asset loading,
and image capture; model/video/window captures can be returned as MCP image
content without writing a file. The implementation supports the tools subset
of MCP 2025-06-18 and uses no additional MCP package.

An MCP host must be configured to start the server and then reconnected or
restarted according to that host's instructions. A newly created local server
is not automatically registered in an already-running chat. For a host that
supports this style of configuration, a template is:

```json
{
  "mcpServers": {
    "facekey-inspector": {
      "command": "python",
      "args": ["-m", "facekey.model_viewer.mcp_server", "--endpoint", "facekey-lab"],
      "env": {"PYTHONPATH": "REPLACE_WITH_ABSOLUTE_PROJECT_PATH/src"}
    }
  }
}
```

Use the Python environment where the project and PySide6 are installed. MCP
host configuration formats vary. For Windows clients that run batch files,
the supplied `.bat` wrapper sets `PYTHONPATH` from its own location. It does
not install or configure a host. To use another endpoint, set
`FACEKEY_INSPECTOR_ENDPOINT` for both the inspector and the server.

On the current machine, the server was also registered globally in Codex as
`facekey-inspector`. A new or reconnected Codex session is needed to discover
it; this does not change the tools already available in an active session. The
registration points to the present project and Python installation, so update
it if either is moved. The CLI can be used immediately.

Some managed Windows sandboxes block local named-pipe access. In that case the
CLI reports an endpoint connection error; it needs an authorized invocation
with local socket access. This is separate from whether the inspector is open.
