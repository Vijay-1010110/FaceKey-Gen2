# Research notes

## First question: jaw and lips

Can a monocular, stationary-camera recording distinguish chin motion from lip separation well enough for a useful research proxy? Lowering the jaw with lips in contact is a useful controlled test, but the chin also moves with head pose and skin deformation. Record a neutral baseline and vary jaw and lip movement separately; inspect landmark overlays and compare raw and normalized measurements. Repeat across lighting, head positions and recordings, and manually review failed frames. A plausible graph alone is not accuracy evidence.

For points `a` and `b`, Euclidean projected distance is `sqrt((ax-bx)^2 + (ay-by)^2)`. For a polygon with ordered points, projected opening area can be computed by the shoelace formula. Distances take constant time per point pair and polygon area takes linear time in contour points. A ratio to interocular distance reduces uniform scale effects, but not perspective, head rotation, camera distortion, expression or inconsistent tracking. Neutral displacement subtracts a baseline; it is meaningful only if the compared values use the same coordinates and normalization. Neither produces hidden 3D anatomy.

The implementation uses the two outer eye corners to define an origin, an eye-line x-axis and a perpendicular downwards y-axis. It projects landmark pixels into that frame, dividing distances by eye-corner distance and area by its square. Upper/lower visible height uses central outer-to-inner pairs, center opening uses the central inner pair, and maximum opening is the maximum of eleven paired vertical gaps. The inner contour polygon gives opening area; center-to-corner-chord height is a simple curvature proxy. Chin and mouth-corner coordinates are eye-relative. Calibration averages valid normalized measurements and subtracts that mean; `chin_y` change is a jaw-motion proxy. These operations take O(N) for N landmarks plus a fixed-size contour. Non-frontal pose, overlapping lip points, detector errors and non-anatomical deformation can invalidate the interpretation. Verify against manually reviewed, controlled jaw-only and lip-only recordings and compare repeated trials before treating the numbers as research labels.

Record whether a number is directly computed from landmarks, normalized, relative to calibration or inferred. In particular, the visible lip height is not anatomical thickness; lip contact requires inspection, and chin displacement is not a direct measurement of jaw angle. Specify units, axes, landmark mapping and invalidity in exports.

## Acoustic ambiguity

The forward production process maps changing vocal tract configurations and excitation to sound. Its inverse is ambiguous: different configurations can produce similar audio, and much of the tongue is not visible in frontal video. F1 may correlate with vowel openness in some settings but varies with speaker and articulation; it is not a direct jaw control. Silence, noise, unvoiced sounds and high pitch can make formant estimates unreliable. These are hypotheses to evaluate, not rules for fabricating labels.

## Temporal and evaluation concerns

Coarticulation and anticipation require temporal context. Offline use can examine future audio; a streaming mode must report any lookahead and total latency. Once measurements are reliable, compare causal and limited-lookahead models, including simple baselines. Avoid random splits of adjacent frames: hold out complete recording sessions and, when available, speakers. Report failure rate, errors and uncertainty alongside success cases.

## Suggested controlled recording

Use stationary frontal camera and even lighting; record relaxed neutral, jaw movement with lips closed, sustained vowels at varied pitches, vowel transitions, repeated MA/PA/BA, FA/VA and tongue-visible sounds, then natural Hindi/English/Hinglish speech. Record actual pronunciation, lighting, camera and subject/session metadata. Manually label visible teeth, tongue, contact, occlusion and uncertain tracking. Do not assign ground truth to hidden tongue positions.
