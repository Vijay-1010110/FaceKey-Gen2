# Expression playback check

For the recorded-motion check run `python experiments/expression_check/motion_check.py`
with `PYTHONPATH=src`. It compares the extra smoothing at 70% with the prior
control response at matching timestamps. Mean absolute second differences
reflect motion roughness and can also decrease when intentional motion is
softened. The script then withholds one or two samples at a time in memory
and compares interpolation against holding the previous pose, using the
original preview trajectory as a reference. Neither comparison measures
anatomical accuracy. The original rendered comparisons below predate this
additional filter.

Open [review.html](review.html) locally to compare six moments from the
[Oxfam reference](../video_references/README.md) using frames decoded at
the source PTS, the earlier head-tracking viewer and the landmark response.
The revised preview also changes lighting and reduces pitch, so these
images compare the whole presentation. Use the earlier renderer comparison
link for the 14 fixed-head samples described below. For those samples,
the video seeks just inside each selected frame. The
browser controls actual decoding. Keep the local folders together.

The current head and landmark check can be repeated using
`python experiments/expression_check/capture.py fresh_folder --head --landmarks`
with the same environment as below. This checks playback from the Worried
preset, missing detections and recovery. See the [mapping notes](../../docs/expression_inspector.md).

## Earlier fixed-head comparison

The bundled Three.js r128 WebGL morph code selects the eight strongest
weights, sorts them by index and, with morph normals, uses only four in
the vertex shader. The head has 73 potential targets. The updated viewer
accumulates all weighted position and normal deltas on the CPU from the
neutral mesh before GPU skinning. The Avaturn response is a separate
display adjustment. It preserves the estimated jaw control and reduces
the additional lip deformation when jaw opening or funnel is active.
Its blink and brow responses are artistic settings for this particular GLB.

## Sample check

The baseline and tuned runs used the same framing and 59 valid source PTS.
The first 14 probes include deliberately selected poses. The other 45
sample a range of times in the same clip. We used these samples during
tuning. They do not constitute held-out validation.

| Projected quantity | Original mean absolute difference | Updated |
| --- | ---: | ---: |
| Inner lip gap | 58.96 | 8.46 |
| Mouth width | 52.01 | 30.47 |
| Mean eyelid gap | 17.69 | 9.66 |
| Mean brow height | 32.27 | 28.59 |
| Mouth corner lift | 67.63 | 42.71 |

Units are thousandths of the projected distance from landmark 33 to 263,
computed separately on the source and rendered face. Both use the same
local MediaPipe Face Landmarker in image mode. An unmirrored pixel frame
has x right and y down. Project y onto the downward perpendicular to the
eye line, with that line at zero. Inner gap is positive separation of
13 and 14. Width is distance from 61 to 291. Lid gap averages 145 minus
159 and 374 minus 386. Brow height negates the mean of 105 and 334.
Corner lift subtracts mean corner y from mean inner-lip center y.
These diagnostic point choices use the MediaPipe FaceLandmarker contour
topology referenced in [topology.py](../../src/facekey/tracking/topology.py).

Different proportions, perspective, head motion and detector bias all affect
the numbers. The detector may report a residual gap even on a visually
closed lid. This does not establish accurate expression transfer or recover
hidden anatomy. Mouth corners and tooth exposure still differ, especially
on wide smiles. The viewer does not follow head rotation.

## Repeat the check

From the project root with the local model and reference in place, use a
fresh output directory name. The hidden inspector uses the local controller.
It samples the saved timeline for stills and then checks actual playback.
The comparison uses the original saved baseline and matches by source PTS.

```powershell
$env:PYTHONPATH = "src"
python experiments/expression_check/capture.py new_run
python experiments/expression_check/measure.py baseline new_run
```

The prepared video's origin is 0 with time base 1/24000. Still probes
select the last analysis sample at or before a requested time. The separate
playback probe compared 48 consecutive Qt frame start times with selected
analysis timestamps, with a maximum difference below one microsecond.
This tests frame selection only. GPU latency, screen presentation and
sustained playback rates were not measured.
