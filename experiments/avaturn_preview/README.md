# Existing Avaturn avatar preview

This is a local test copy of an existing Avaturn-generated GLB found in a
separate FaceKey project. The avatar was not created for this project. Its
source file is untouched; the Blender file here embeds its imported textures.
The avatar's license and provenance beyond the generator metadata have not
been verified.

The saved Blender file starts in a neutral pose. FaceKey can drive the
avatar's existing `jawOpen`, smile, frown, blink, gaze, and brow shape keys.
It does **not** contain a `lipSeparation` key, so the independently measured
image-space lip-gap signal currently has no effect on this avatar. This can
leave the mouth too closed when `jawOpen` is underestimated. A masked
experimental lip morph was rejected after it pinched the lower face; it is
not included in the final file. No tracking accuracy is established by this
preview.

The final [Eevee neutral](final/eevee/neutral.png),
[jaw-open](final/eevee/jaw_open.png), [smile](final/eevee/smile.png), and
[blink](final/eevee/blink.png) images were rendered offline. Eevee respects
the transparent eye meshes; Blender's Workbench preview does not, causing
the eyes to look black. The mouth has visible geometry gaps at some side
angles. Tests of Blender's synthetic receiver are not tests of live accuracy.

To prepare a copy from a local GLB, run the import script in Blender with an
explicit source and output directory. No model or camera is downloaded or
opened by the preparation script.

```powershell
blender -b --python-exit-code 1 --python experiments/avaturn_preview/prepare_preview.py -- --source path/to/avatar.glb --output-dir experiments/avaturn_preview/new-preview
```
