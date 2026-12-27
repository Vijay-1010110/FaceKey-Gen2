# Live webcam character preview

This is a local experiment that uses the existing MediaPipe Face Landmarker
model and a webcam to drive experimental character shape keys in Blender.
No camera images or landmarks are saved or uploaded. Estimated scores and
tracking status are sent to Blender over a local UDP port on `127.0.0.1`.

Maria's experimental v6 rig supports left and right smile, frown and blink,
subtle brow and eye-direction movements, and separate jaw-estimate and lip-gap
controls. The mouth has stylized teeth, a tongue and a dark backing built from
shallow surfaces, not a modeled anatomical cavity. Maria does not yet have full
lip-sync or a complete ARKit set; her hair obscures much of the brow. The direct
score-to-shape mapping is uncalibrated and may not match a person's expression.
MediaPipe landmarks and scores are estimates, not ground truth.

For Maria's manual tongue control and GLB export limitations, see the
[v6 guide](../experiments/maria_live_v6/README.md). The separate original
FaceKey face is a stylized control demonstration, not a validated likeness or
a guarantee of accurate expression tracking.

The default **Existing Avaturn avatar** is an experimental preview made from
an avatar already present in the local project files. It is not a newly created
character. Its available facial morphs can react to supported controls, but
this candidate has no `lipSeparation` morph: the image-space lip-gap proxy
cannot independently drive lip separation on this avatar. Its mouth opening
depends on the separate `jawOpen` estimate, which can be unreliable.

## Start

For a local video instead of a webcam, choose **Local video** in the launcher's
**Input** selector, browse to the video, and press **Start preview**. The
camera is not opened in this mode. Set **Video start** to skip to a given
number of seconds after the first usable source timestamp. Alternatively, choose and start a video
directly from the command line (replace the example paths):

```powershell
python .\src\facekey\live_launcher.py --blender "PATH_TO_BLENDER.exe" --video "PATH_TO_VIDEO.mp4" --start-seconds 35 --start
```

The video preview is silent and decodes one frame at a time. It schedules
frames from their actual presentation timestamps, but detector or rendering
cost can make it lag; this is not frame-accurate playback. Frames with missing,
duplicate, invalid or non-monotonic timestamps are marked in the preview and
do not create a fresh pose. Press **Q** or **Esc** in the video window, or use
**Stop preview** in the launcher. **L** toggles the landmark overlay. Source
frames remain local and are not saved by the preview. The character's mapped
controls and the tracker's known limitations still apply.
The displayed jaw estimate and normalized 2D lip-gap proxy are separate
approximate inputs; neither is a direct measurement of jaw rotation.

## Camera

Install the project as described in the main README and keep an existing
MediaPipe Face Landmarker model at `assets/face_landmarker.task`. From the
project directory, open the launcher:

```powershell
.\.venv\Scripts\python.exe .\src\facekey\live_launcher.py
```

Choose your Blender executable and character, select **Camera** and a camera index,
and press **Start preview**. The existing Avaturn avatar is selected by default;
the original FaceKey face and Maria remain available in the character selector. Stop the preview before
choosing a different character. Blender and a separate camera preview open; arrange the windows so
you can see both. The camera preview is mirrored, but inference uses the
unmirrored camera image. In the camera window, press **L** to toggle landmarks
or **Q** / **Esc** to stop capture. You can also use **Stop camera** in the
launcher. Closing the launcher stops the camera and leaves Blender open.

To change devices during capture, select another camera number in the launcher
and choose **Switch camera**. The current camera closes before the new one is
opened; Blender stays open. Camera numbers are assigned by OpenCV and may not
match the order of device names shown by Windows. If a number does not open the
desired camera, try another.

The launcher defaults to camera index 1 on the next launch; you can select a
different number before starting or switch while it is running.

The camera preview displays the available face landmarks, mouth scores and
two blink scores. In Blender's **FaceKey** sidebar, **Expression gain**,
**Blink gain**, **Gaze gain**, **Brow gain**, **Mouth opening gain** and **Lip
gap gain** adjust the visible response where the character has a corresponding
shape key; these are artistic multipliers, not measurement calibration. The lip-gap control comes from the projected central
inner-lip separation divided by the 33–263 eye-corner distance. By default a
ratio of 0.30 maps to full control; the direct capture CLI can change this via
`--lip-gap-full-scale`. No neutral baseline is inferred. This 2D proxy is not
jaw rotation, and identity, head pose, perspective and occlusion can affect it.
The receiver reduces overlapping visual lip movement when both jaw and lip-gap
controls are present, without changing the source measurements.

An absolute 2D eye-line roll above 30 degrees displays a review warning. This
is an unvalidated heuristic, not an occlusion detector, confidence measure or
proof that other frames are reliable. The frozen photo test includes a tilted,
partly occluded image in which the tracker missed a visibly open mouth.
If tracking is lost or data becomes stale, the character holds the last pose
and Blender displays a warning; that pose is not a new observation. Starting or
stopping the receiver resets the controls. The live preview does not create an
animation recording. To use recorded video, see the separate
[Maria preview guide](maria_preview.md).

If the camera does not open, check Windows camera access, close other apps using
it, and try a different camera index. The launcher reports startup errors.
Performance and responsiveness depend on the machine and have not been
benchmarked; this is not a real-time performance claim.
