# Experimental FaceKey preview on Maria

This workflow is a local visual experiment. The character-specific shape keys
and the direct mapping from MediaPipe's estimated blendshape scores are not
calibrated or validated. The FaceKey laboratory itself does not yet contain a
3D viewer. Blender is used for the preview, and the rigged GLB can also be
tried in software that supports glTF skins, animation and morph targets.
Import and playback support varies between applications.

The source model remains separate from the rigged copy. The GLB's body rig and
animation clips should be checked in the intended application as well. The
character does not have a constructed mouth interior; the available facial
controls do not establish anatomically accurate motion or speech.

The current Maria test rig has four experimental controls: `mouthSmileLeft`,
`mouthSmileRight`, `mouthFrownLeft`, and `mouthFrownRight`. It has no usable
jaw-opening, lip-sync, or eye-blink control. Opening the original lips exposed
an unmodeled interior during inspection. The four names are a direct test
mapping to similarly named MediaPipe scores; this does not establish that the
expressions match the captured face.

The portable GLB adds those morph targets to the original glTF data. The source
binary buffer, skin, node and animation definitions, and embedded image bytes
were checked against the supplied model. Blender is needed to edit the `.blend`
or run this preview, but not necessarily to use the GLB in another application.

## Try the synthetic example

The included `experiments/maria_facial_rig/maria_synthetic_demo.blend` is a
ready-to-open demonstration. From the project directory in PowerShell, you can
also make a new preview using the command below. Replace `PATH_TO_BLENDER.exe`
with your Blender executable path. Choose a new output path; the script refuses
to overwrite an existing file.

```powershell
& "PATH_TO_BLENDER.exe" -b -noaudio --python-exit-code 1 --python .\tools\blender_facekey_preview.py -- `
  --model .\experiments\maria_facial_rig\maria_facekey_experimental.glb `
  --controls .\examples\synthetic_preview_controls.json `
  --output "maria_preview.blend"
```

Open the resulting `.blend` in Blender and play or scrub the timeline. The
example uses invented control values solely to check the pipeline; it is not a
recording or dataset.

## Try a recording analyzed by FaceKey

1. Open and analyze a video in the laboratory, review tracking and annotate
   invalid or occluded frames, then save a `.facekey.json` session.
2. Convert that session to a control file. With the project installed in its
   virtual environment, run:

   ```powershell
   .\.venv\Scripts\python.exe -m facekey.retarget "PATH_TO_SESSION.facekey.json" "controls.json"
   ```

3. Run the Blender command above with `--controls "controls.json"` and a new
   `--output` path. Open the resulting `.blend` for inspection.

The export retains source presentation timestamps and explicit missing or
invalid observations. `yes` annotations for tracking failure, occlusion or an
invalid frame invalidate the controls for that sample; `uncertain` annotations
are retained for review. Scores are passed through directly rather than
calibrated to this character. Controls without matching shape keys are reported
and are not animated.

The preview uses frame 1 for the first source timestamp, records the source
origin in the Blender scene, and holds each sample until the next timestamp.
It hides the character during invalid samples or when any matched control is
missing. It refuses missing, duplicate or non-monotonic timestamps and skipped
frame indices rather than inventing their timing. The timeline uses Blender's
frame rate, with fractional frame positions for the source times; this is an
inspection approximation, not proof of frame-accurate playback in other
software. Neither the model's animation nor the preview has been validated on
held-out recordings or speakers.
