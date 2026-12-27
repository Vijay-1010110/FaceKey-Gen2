# Maria experimental facial rig, v4

`final/maria_facekey_experimental.blend` is the editable Blender rig and
`final/maria_facekey_experimental.glb` is a portable glTF 2.0 copy. Both are
local experimental assets derived from the user-supplied Maria model; the
source and earlier rigs were left unchanged.

Compared with v3, this character-specific rig increases smile-corner travel
and the available mouth-opening range and adds five approximate brow shapes.
Blink and eye-direction shapes remain from v3. The photo-preview mapping uses
a separately adjustable blink gain: a gain that closes eyes in one photograph
can also over-close them when the detector gives a high blink score for an
open or oblique face. Hair occludes much of Maria's brows. The mouth is a
toothless dark surface placed over the original sealed mouth; lip texture
stretches and the interior is not anatomical. Candidate tooth surfaces were
rejected after showing distracting artifacts. No face, jaw angle or teeth were
measured from the character or fabricated as reference labels.

The design was compared qualitatively on the Icerko expression series,
`nikki_closed_eyes.jpg`, and `open_mouth_smile.jpg`. MediaPipe scores and
landmarks are approximate model outputs, and comparing distinct people to a
stylized character does not measure facial-animation accuracy. This version
has not been validated across speakers or recordings. See the photo evaluation
report for image provenance, comparison details and remaining limitations.

For reproduction, with Blender and the original glTF and its dependencies
available, choose a *new empty output directory* and run:

```powershell
& "PATH_TO_BLENDER.exe" --background --python-exit-code 1 `
  --python .\experiments\maria_live_v4\build_brow.py -- `
  --source "PATH_TO_ORIGINAL.gltf" --output-dir "PATH_TO_NEW_DIRECTORY" --mouth-placeholder
```

`check_glb.py` checks the reimported model's 20 targets, four representative
combinations and ten body clips. The original binary buffer, skin, nodes,
animation definitions and timings, and three embedded PNGs were independently
checked against the source. This verifies data preservation and basic
interoperability, not all engine behavior or all shape-key combinations.
