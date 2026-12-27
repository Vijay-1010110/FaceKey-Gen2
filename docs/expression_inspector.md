# Standalone expression inspector

The expression inspector compares a local video with a GLB character in one
window. It runs independently of Blender and does not open a webcam or upload
the video. It is an experimental visual tool, not a measure of expression
accuracy.

For local assistant or script control without operating the desktop interface,
see the [CLI and MCP guide](inspector_control.md).

## Open the prepared example

Install the project dependencies for Python 3.11 as described in the
[main README](../README.md). The inspector needs the full PySide6 installation,
including Qt WebEngine and Qt Multimedia, as well as the project's other
dependencies. From the project folder in Windows, run:

```powershell
.\run_expression_inspector.bat
```

The script uses `.venv\Scripts\python.exe` if present, otherwise `python` on
PATH. A fresh checkout opens the included procedural head. Try the expression
presets, or follow **Analyze a different local video** below. The video,
analysis and third-party avatar from the development preview are excluded
from Git. When those three local files are present, the script opens the
existing Avaturn-derived GLB, the silent downloaded Oxfam
video, and the saved full-video analysis including face transforms. It
starts at 36 seconds to show the open vowels and smiles around 37–41 seconds.
Head turns are visible around 90.88 and 96.64 seconds. See the
[video reference notes](../experiments/video_references/README.md) for the
source and attribution.

The prepared launcher enables **Loop tracked section**. During video playback
it returns from the last detected frame of the longest continuous run to the
first one (about 170.128 s back to 26.068 s here). Uncheck it to play through
the credits. The Python entry point defaults to a single pass unless given
`--loop-tracked`. Opening another video or analysis turns looping off.

To launch with explicit files, run from the project directory:

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) 'src'
python -m facekey.model_viewer.app `
  --model .\experiments\avaturn_expression_v2\avaturn_lip_candidate_strict.glb `
  --video .\experiments\video_references\oxfam_i_hear_you.mp4 `
  --analysis .\experiments\video_references\oxfam_expression.jsonl `
  --start-seconds 36
```

Use **Play + track** and the timeline to inspect the reference. With matching
analysis, starting playback returns from a static preset or manual mode to
video mode. Existing overrides made in video mode remain active. **Follow
video** clears manual overrides, re-enables disabled head motion, and plays
from a detected sample. If the current sample is missing it seeks forward
to the next detection, wrapping at the end. During continuous playback,
short interruptions can be interpolated. Other undetected frames hold
the previous pose and are marked unavailable.
Drag the 3D view to
orbit and use the wheel to zoom. In **Video estimates** mode, matching control
names receive the estimated video values. **Avaturn video tuning** starts on
for `avaturn_lip_candidate_strict.glb` and off for other filenames. It reduces
overlapping lip opening from jaw and funnel shapes, moderates upper lip lift,
and adjusts blink, squint, downward gaze and brow response. It assumes the
default lip-gap full scale of 0.30 outer eye-corner distances for older
exports. For new exports the landmark adjustments below apply. The input
column still shows the original estimate. Uncheck tuning for direct weights
and set both motion options to zero to inspect the original control samples.
Each row's gain is applied after tuning. Check **Manual** on a row to replace that input with the
slider or numeric value. **Manual controls** switches all rows to manual
values, and **Reset manual** clears the manual overrides. Use the search box
or **Show all model morphs** to find other targets. Adjustments affect the
displayed model; they do not alter the saved source measurements.

## Smoothing recorded motion

Use **Smoothing** under the reference video to blend from the previous
frame-by-frame response at 0% to the full filter at 100%. The default is 70%.
It affects only video-driven rows and head rotation. Manual settings and
presets stay immediate. Smoothing uses both earlier and later samples from
the recording. It does not change the webcam pipeline.

**Bridge gaps** defaults to 140 ms between the good samples on either side.
That covers one or two missing frames at the sample clip's cadence. Choose
Off to keep the last pose instead. A preview can interpolate an individual
control, a missing head rotation or a short absence of the face. The sample
label flags interpolation, the raw column leaves missing inputs blank and
the recording and JSONL retain their original data and validity flags.
Long absences, missing endpoints, invalid timing boundaries, obvious scale
changes and large orientation jumps block repair. Cuts are heuristic and
small changes in viewpoint can still pass. Interpolation cannot recover
unobserved motion such as a blink that occurs wholly inside a gap.

The display layer uses the actual PTS. Short bounded gaps are filled linearly
before filtering. A two-sided Gaussian kernel uses up to four neighbors per
side within 160 ms, reducing the weight of large changes. Its temporal widths
are 28 ms for blinks, 42 ms for speech, 60 ms for other controls and 65 ms for
the head. Mouth controls are filtered separately across the projected lip
closure threshold of 0.012 outer eye-corner distances. During playback with
smoothing enabled, bounded cubic Hermite curves connect each displayed sample
to the next. Tangents flatten at local peaks. A new decoded frame reanchors
the curve and playback never extrapolates beyond its next key. Pausing
restores the sample pose for inspection. The control panel shows key values,
while the 3D view can display intermediate poses.

## Landmark tracking

New video exports retain a sparse set of MediaPipe landmark estimates in
`landmarks_xyz`, in the order given by `landmark_indices` from
[`topology.py`](../src/facekey/tracking/topology.py). Missing faces have
null landmarks. The raw normalized coordinates, source timing and blendshape
scores are preserved. The viewer scales x by width, y by negative height
and z by negative width, centers on the midpoint of points 33 and 263,
applies the inverse estimated rotation and divides by their estimated 3D
span. Model-relative z is uncertain. This is a pose compensation heuristic.

For at least 12 usable samples, the viewer computes percentiles over the
loaded clip for a single speaker. The 18th percentile of vertical distance
from point 2 to the average of 152 and 175 provides a chin reference. The
relative chin signal supplements the jaw score. It cannot determine true
jaw angle. The projected 2D inner gap drives a separate opening or closing
correction using approximate vertical motion at vertices 3459 and 2291 of
this GLB's Head_Mesh. The factor of 88 mm per unit lip gap is an artistic
scale for this avatar. Lower and upper lip rolls are limited to avoid
crossing the teeth. The teeth and tongue also receive darker preview lighting.
The tongue follows its existing rig. Its position is not measured.

The brow response uses 336/107 and 334/105 relative to clip medians.
Lid openings use 386–374 and 159–145 relative to their 65th percentiles.
Corners 291 and 61 are compared with the midpoint of 13 and 14 and the
40th percentile of the resulting offsets. Mouth width is relative to its
median. Neighboring samples within 65 ms can reduce jitter. Missing cues
use the earlier response or hold the prior pose on missing detections.
This can drift across shots, speakers and unusual sustained expressions.
The tuned response reduces pitch to 55% before the head gain to limit
exaggerated nods during speech. Direct estimates bypass that adjustment.

## Head motion

**Head motion** scales the estimated rotations between 0× and 2×. At 1×
the prepared avatar turns, nods and tilts with the clip. A value of zero
returns the head to its imported rest rotation. The camera and torso stay
fixed. Translation, body lean and changes of camera framing are excluded.
Models need a bone named Head (case insensitive). A direct parent named Neck
receives a quarter of the rotation, with the head receiving the remainder.
The display resets the head in preset and manual modes. Earlier JSONL exports
without transforms still animate expressions. To add head motion to those
clips, run the analysis command below with a fresh output path.

The video exporter requests the optional facial transformation matrices
from the installed MediaPipe Face Landmarker and preserves each finite 4×4
estimate as rows in `face_transform`, or null when unavailable. The inspector
uses the normalized rotation columns, in right-handed camera coordinates
(+X right, +Y up, +Z toward the viewer). It extracts Rz(roll) Ry(yaw) Rx(pitch).
Positive pitch nods down, positive yaw turns toward screen right and positive
roll tilts counterclockwise. For at least 12 valid poses the median pitch of
the loaded clip is subtracted to reduce camera bias. This assumes ordinary
frontal posture and can remove a sustained nod. It is not a neutral calibration.
Each observation can be smoothed with its immediate neighbors within 90 ms,
weighted by 1 − elapsed seconds / 0.09. Gaps and changes greater than 12°
are excluded. Malformed, reflected or extreme (>80°) orientations are rejected.
After gain the rig limits pitch, yaw and roll to ±40°, ±65° and ±45°.
These choices are display heuristics. Lens effects, edits and facial changes
can influence the apparent head pose.

The shown character is a derivative of an existing Avaturn avatar in a
separate local project, not a new original model. Its `lipSeparation` morph is
an experimental artistic adjustment; it does not measure jaw rotation or lip
depth. Strong combinations can clip and the mouth has gaps at some side
angles. See the [avatar notes](../experiments/avaturn_expression_v2/README.md).

## Expression presets

Choose an expression under **Artistic expression presets** to pose the model.
The selection switches the inspector to **Expression preset** mode. Use
**Intensity** from 0% to 100% to scale the selected pose. Each preset is a
creative starting point, not an inference about anyone's emotions.

Edit an individual slider or its numeric field, or check its **Manual** box,
to lock that control while the intensity setting adjusts the other controls.
Selecting another preset clears these locks. Switch back to **Video estimates**
to resume using the analyzed video controls. Some avatars may be missing
targets used by a preset; the inspector reports the missing names.

Use **Save pose…** to name and save the currently displayed weights in a JSON
file, then **Load…** to add that file's saved poses to the preset list.
The saved values are artistic weights and do not change the video analysis.
Wide-mouth poses may show rough teeth or clipping in this experimental avatar.

## Analyze a different local video

The inspector opens an existing analysis; it does not run analysis itself.
Use an existing local Face Landmarker `.task` model and choose a **new** output
path so that existing data is not overwritten. From the project directory:

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) 'src'
python -m facekey.video_analysis `
  --video 'PATH_TO_VIDEO' `
  --model .\assets\face_landmarker.task `
  --output '.\experiments\video_references\my_analysis.jsonl'
```

Optionally add `--start-seconds` and `--duration-seconds` to analyze a shorter
range, then open the corresponding video and analysis using the buttons in
the inspector. Start and duration use the source timeline, relative to its
first usable presentation timestamp. Analysis decodes one frame at a time;
large JSONL exports can still require memory when opened in the inspector.
Interrupting analysis leaves an output marked incomplete. Recordings remain
local, and no model or video is downloaded automatically.

The JSONL preserves source presentation timestamps, raw blendshape estimates,
and a separate projected 2D lip-gap proxy. Invalid or missing observations are
not neutral expressions. The full export contains 4,370 timestamps with
3,864 detections and 506 missing faces. There are gaps at approximately
5.51–9.18, 14.51–17.94, 24.15–26.07 and 170.17 seconds through the end.
This is a report for that
video, not an accuracy or generalization result. Gains and manual controls
are visual tuning, and playback or source/model differences can still make
the result look unlike the speaker.

During playback the viewer uses decoded frame start times when available,
falling back to the player clock while waiting for a frame. A decoded frame
can correct a tentative pose after seeking. The original source time origin
is added in both cases. The renderer blends all active position and normal
targets before skinning to avoid the bundled Three.js shader's limit.
See the [render comparison](../experiments/expression_check/README.md)
for the local test and its limitations.
