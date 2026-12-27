# Offline photo comparison: Maria v5

This is an exploratory visual check, not a validated dataset or accuracy
benchmark. Public photographs and their licences are listed in the
[reference manifest](../experiments/photo_references/README.md). Image files
are analyzed locally with the existing MediaPipe Face Landmarker model; no
webcam, remote face-analysis service, or model training is used.

## What changed

The earlier rig drove mouth opening only from the model's `jawOpen` estimate.
On two photographs of the same smiling person with visible lip separation,
that estimate was approximately 0.04 and 0.10 and the character's mouth
remained nearly closed. Those photographs were initially reserved from v4
design, but after revealing this issue they were used as diagnostic examples
for v5; they are **not** held-out evidence for v5.

The v5 rig adds a separate `lipSeparation` shape. It moves the lip region and
stylized mouth insert while leaving the lower chin fixed. The original
`jawOpen` shape remains independent and moves the lower-face/chin region. The
input is the projected central inner-lip gap between MediaPipe points 13 and
14, in pixels, divided by the 33–263 eye-corner distance. This ratio is an
approximate image-space proxy, not a jaw-rotation measurement. The artistic
default maps a ratio of 0.30 to full control, with no inferred neutral baseline;
`--lip-gap-full-scale` can change it. A visual blend reduces double opening
when jaw and lip-gap shapes act together. Raw pixels, normalized measurements
and the separate jaw score remain available in the exported data.

The [design comparison](../experiments/photo_evaluation/v5_design_comparison.png)
shows examples from the diagnostic and design photos. For one diagnostic
photo, the same landmark model estimated a normalized central mouth gap of
0.165 on the source, 0.002 on the earlier rig render and 0.088 on the new rig
render. These are **descriptive 2D proxies**, not a percentage error or
accuracy: the person and character have different identity, pose, proportions,
lighting and topology, and the detector is not validated on this stylized
character. The revised rig visibly opens more but does not reproduce the
person's teeth or exact lip shape.

## Post-design checks and unresolved failures

After the v5 shape was frozen, three additional photos were rendered without
changing the rig. The [post-design comparison](../experiments/photo_evaluation/v5_unseen_comparison.png)
shows the references, v4 and v5. One closed-mouth case remained closed and one
smiling case opened more with the new lip proxy. In the tilted, partly occluded
open-mouth case, the tracker estimated a very small gap and the mouth stayed
nearly closed. An exploratory retry using the exact estimated roll changed the
normalized gap from about 0.014 to 0.142 after rotation and 0.122 after an
additional white-padded crop. In a repeat using the same crop procedure but
angles rounded to -38.000° and -38.009°, the respective retry gaps were about
0.170 and 0.044. The results are sensitive to preprocessing; they
do not establish which landmarks are correct or validate the retry. It is not
automatically selected for the rig. This photo was used to develop the
roll-review cue and diagnostic, so it is no longer independent evidence for
either.

The [landmark diagnostic](../experiments/photo_evaluation/tilted_landmark_diagnostic.png)
shows why: the model places both central inner-lip points close together near
the upper lip, despite the visible opening. This is a tracking failure in this
image, not evidence that the photographed mouth was closed. The overlays are
model outputs, not manually corrected labels.

The opt-in [upright retry results](../experiments/photo_evaluation/upright_retry_results.json)
retain original, rotated and cropped estimates separately along with the
applied transforms. They are for manual inspection, not a replacement for the
original result or a validated live-tracking fix. On the tilted photo, small
changes in rotation or crop shifted the estimated mouth gap substantially.
The [retry landmark overlay](../experiments/photo_evaluation/upright_retry_images/retry_00_landmarks.png)
is in the transformed crop's coordinate system; the direct diagnostic above is
in the original image coordinate system.

An absolute image eye-line roll above 30 degrees now produces a **review**
flag; the approximately 38-degree tilted example is flagged. This threshold is
an unvalidated heuristic: it does not detect occlusion, yaw, pitch, tracking
accuracy or confidence. It does not mark measurements invalid or modify their
values, and a missing flag is not proof of reliability. The open-mouth failure
remains unresolved and needs better tracking or manual review, not fabricated
hidden lip landmarks.

The rig still has a simple dark, toothless mouth insert, stretched lip textures
at large openings, and subtle brows partly covered by hair. The image tracker
also gave near-zero frown scores for some visibly downturned examples. Blink
gain was raised from 1.0 to 1.5 for the experimental visual mapping, which can
also make partially open eyes squint; gaze gain remains independent. No fixed
mapping has been validated across people or recordings, and no real-time
performance has been established. The result is not yet a complete facial rig
or a substitute for a properly modeled mouth and teeth.

## Reproduce

With the project installed and a separately obtained local model file:

```powershell
.\.venv\Scripts\python.exe -m facekey.photo_evaluation `
  "PATH_TO_IMAGE.jpg" --model .\assets\face_landmarker.task `
  --output "NEW_SCORES.json"

& "PATH_TO_BLENDER.exe" -b "PATH_TO_MARIA.blend" --python-exit-code 1 `
  --python .\tools\render_photo_rig.py -- `
  --scores "NEW_SCORES.json" --output-dir "NEW_RENDER_DIRECTORY"
```

Results retain the original projected measurements and model scores,
explicitly represent missing detection, and record the chosen visual gains.
`tools/photo_contact_sheet.py` and `tools/photo_compare_versions.py` build
inspection images from these outputs. The [v5 rig notes](../experiments/maria_live_v5/README.md)
document its model-specific construction and GLB checks.

To run the optional retry separately, with a new output path:

```powershell
.\.venv\Scripts\python.exe -m facekey.photo_retry "PATH_TO_IMAGE.jpg" `
  --model .\assets\face_landmarker.task --output "NEW_RETRY.json"
```

Use `--image-dir "NEW_DIRECTORY"` to save the transformed crop and landmark
overlay. The retry does not change the original image, choose a result
automatically, or affect the live preview.
