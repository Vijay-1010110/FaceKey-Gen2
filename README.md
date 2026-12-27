# FaceKey Gen2 · Prototype 1

The standalone **Expression Inspector** previews facial controls on a 3D
character. It supports local video analysis, head rotation, expression
presets, adjustable smoothing, short gap interpolation and local CLI/MCP
control. The first snapshot is tagged `prototype-1`.

After the Windows setup below, run `run_expression_inspector.bat` and
choose a preset to try the included [procedural sample face](experiments/original_face/README.md).
The sample has a limited set of controls. The third-party avatars, source
recordings, tracking model and facial measurements stay on the development
machine. See [video setup](docs/expression_inspector.md) to use your own
recording and GLB, or [programmatic controls](docs/inspector_control.md)
to drive the inspector from a script.

## Facial Measurement Laboratory

FaceKey AI is a local-first research project exploring how to distinguish jaw, upper-lip, lower-lip and mouth-opening motion in video before attempting audio-driven animation. The laboratory is an early research prototype: its landmarks and derived measurements are approximate image-space observations, not validated anatomical ground truth. No audio-to-face model or trained dataset is included.

## Windows setup

Use 64-bit Python 3.11. In PowerShell, from the project directory:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[test]"
.\.venv\Scripts\facekey-lab.exe
```

The install requires network access to retrieve Python packages; it does not upload recordings. See [Qt for Python's installation guide](https://doc.qt.io/qtforpython-6/gettingstarted.html) for platform setup. If PowerShell blocks script activation, the commands above invoke the environment directly and do not need activation.

For detection, select the local `assets/face_landmarker.task` when prompted. This workspace has a copy of the model linked from [Google's Face Landmarker page](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker); it is ignored by Git and is not bundled with the source. On a fresh checkout, download the model from that page and put it in `assets`. Check its terms before redistribution. Recordings remain local and are referenced rather than copied; exports may contain sensitive facial data.

Run the tests with:

```powershell
.\.venv\Scripts\python -m pytest
```

## Using the lab

1. Open a video and wait for indexing. Use the timeline or frame buttons to inspect decoded frames. Mouse wheel zooms each viewport and dragging pans; the mouth viewport crops around the lip landmarks after analysis. Playback speed is approximate and playback is currently silent.
2. Choose **Analyze** and select the `.task` model. Analysis runs in the background and can be cancelled. The progress bar tracks analyzed frames. Four separately colored lip contours, jaw and reference points can be toggled; the optional landmark cloud helps inspect failures. Reanalysis replaces prior measurements and calibration after a warning.
3. Set both range endpoints to one neutral frame, or mark the start and end of a neutral range, then choose **Calibrate range**. Frames marked yes for invalid frame, occlusion or tracking failure are excluded. Deltas are displayed for the current frame. Reset removes the reference.
4. Choose a manual annotation and state, then apply it to the current frame or selected inclusive range. Save a `.facekey.json` session and reopen it later. Export produces CSV measurements, a numeric NPZ with landmarks and blendshapes, and JSON metadata, calibration and annotations. The NPZ has explicit masks for missing integer PTS/time-base fields and NaN for absent floating-point values.
5. The graph uses presentation timestamps when usable (otherwise frame index), skips frames without PTS on a time axis, and uses independent vertical scales for each normalized series. Click to seek. Manual invalidity labels are retained separately from automatic validity; review and filter them before downstream use.

## Current limits and verification

Indexing and analysis run in background threads. Exact uncached backwards seeks decode again from the start, so long seeks may take time; closing or replacing a video waits for any decode already in progress. Video frames are cached in bounded numbers, but analysis results and landmarks are currently held in memory and saved as JSON: use short recordings until chunked storage and memory benchmarking are added. Playback can drift because decoding time is added to the frame interval. Audio playback, audio extraction and acoustic features are not implemented. The displayed pose is in-plane roll only, and normalization does not compensate for yaw, pitch or perspective. No audio-to-animation training is included.

On the development machine, Python 3.11, PyAV 17.1, PySide6 6.11 and MediaPipe 0.10.33 were exercised. Automated synthetic tests cover geometry, calibration, session export, variable-rate timestamp handling, asynchronous navigation and the rational master clock. An offscreen test also opened a synthetic video in the UI and analyzed its blank frames with the official model; landmark overlay rendering was exercised separately. Face detection on a real subject, user interaction with real recordings, clean-environment installation, clinical/anatomical accuracy and performance remain unverified. The existing shared Python installation reports unrelated missing Jupyter dependencies and a missing `opencv-contrib-python` distribution; use the isolated setup above rather than relying on that shared environment.

## Interpreting the measurements

The displayed contours are MediaPipe landmark approximations. Pixel distances are projected 2D distances; normalization by a reference distance can reduce scale effects but does not correct perspective or head rotation. Visible lip height is not anatomical tissue thickness. Chin displacement is a jaw-motion proxy, not measured jaw rotation; mouth opening and jaw movement are separate quantities. Teeth and tongue visibility, contact and tracking failure need human review. Missing detection is not a neutral face. See [architecture](docs/architecture.md) and [research notes](docs/research_notes.md) for equations, limitations and validation ideas.

See the [roadmap](docs/roadmap.md) for planned stages. Accuracy, performance and generalization must be evaluated on controlled recordings before the exported measurements are treated as reliable research labels.

The proposed later audio-to-rig pipeline is documented in [audio-to-rig design](docs/audio_to_rig_design.md). A standalone exact rational frame/sample clock has been implemented as groundwork; it is not yet connected to media ingestion or the laboratory.

An experimental, local Blender workflow for trying FaceKey's video-derived scores on Maria is described in [the Maria preview guide](docs/maria_preview.md). This is a limited character-specific test, not a validated facial retargeter or audio-driven animation system.

For a live webcam experiment, see [the live camera guide](docs/live_camera.md). It displays locally estimated landmarks and drives Maria's experimental mouth opening, smile, frown, blink, brow and limited gaze controls in Blender. This is not a complete ARKit rig, and live capture is not recorded or uploaded. The [offline photo report](docs/photo_comparison.md) documents known tracking and geometry failures before any further webcam test.

For a local video and GLB comparison without Blender or a webcam, see the
[standalone expression inspector guide](docs/expression_inspector.md).
