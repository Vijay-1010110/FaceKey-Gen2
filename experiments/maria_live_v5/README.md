# Maria lip-separation experiment

This candidate adds a `lipSeparation` morph independently of `jawOpen`. The
former moves a small area around the lips and the dark stylized opening insert;
it leaves the lower chin region fixed. The latter retains the previous lower
face/chin and mouth-opening visual deformation. Neither shape measures jaw
rotation or hidden anatomy. The new morph is based on the supplied Maria mesh
and its existing UVs, not an anatomical face model.

The shaping script uses Blender's imported, z-up world coordinates. Its lower
lip displacement is at most 0.0105 Blender units and is tapered to zero below
world z=1.551; the upper lip moves at most 0.0015 units. These constants are
artistic, character-specific choices, not measurements of a real face. At high
values the lip texture stretches and the mouth remains a simple toothless dark
insert. The glTF preserves the original binary buffer, skin, node definitions,
textures and 10 body-animation definitions; this is verified for the supplied
source, not a guarantee for arbitrary other meshes.

The separate projected gap signal is an image-space inner-lip distance divided
by the 33–263 eye-corner distance, not jaw movement. Its mapping to this shape
is provisional and affected by identity, head pose and perspective. To limit
overlap when both controls are present, the live receiver applies the artistic
mix `lip_weight = gap_control * (1 - applied_jaw_weight)`. Raw jaw scores and
raw/normalized image-space gaps must remain separately available; neither
infers the other. Missing values must not be treated as observations of zero.

`candidate/` contains the separate experimental `.blend` and portable `.glb`.
`checks/` contains offline renders of neutral and representative lip/jaw
combinations. `check_rig.py` verifies that the lip key leaves vertices below
z=1.545 fixed while the jaw key moves some of them, and checks the imported
GLB's body action count. It does not establish anatomical or animation accuracy.

To rebuild with Blender, supply your own original model path and a **new**
output directory; the script will not overwrite existing rig assets:

```powershell
& "PATH_TO_BLENDER.exe" -b --python-exit-code 1 --python .\experiments\maria_live_v5\build_lip.py -- `
  --source "PATH_TO_ORIGINAL_MARIA.gltf" --output-dir "NEW_OUTPUT_DIRECTORY" --mouth-placeholder
```
