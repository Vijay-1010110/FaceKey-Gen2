# Original FaceKey test face

This original stylized head was built from simple procedural meshes for testing
the FaceKey preview. It is an artistic character, not a realistic anatomy
model or a calibrated representation of a person. The mouth interior, eyelids,
eyes, and other facial details use shallow surfaces; extreme angles and
combinations of controls can reveal intersections.

The repository includes the [GLB file](facekey_original.glb) and its
[procedural generator](build_original_face.py). Rebuilding locally also
produces the editable Blender file and five preview images.

The `FaceKey Head Rig` armature has one `Head` bone. Facial movement is stored
as mesh shape keys rather than requiring custom Blender drivers. The face has
separate keys on its components for left and right smile and frown, opening
and inner-lip gap, left and right blink, eye direction, and brow movement.
In Blender, select an individual face part and open **Object Data Properties >
Shape Keys** to adjust its keys. The same control name can occur on several
parts, so adjust each matching key together when posing manually; the FaceKey
receiver does this automatically.

The GLB carries the mesh morphs and head skin. Importers differ in how they
expose morph targets, so external applications need to apply the same named
control across all relevant mesh parts. Neither the GLB nor this character
includes the FaceKey tracking or its live control mapping. Some applications
may need explicit mapping for the individual targets. The live receiver
attenuates the lip-gap visual weight when jaw opening also acts, and reduces
eye-direction movement as the eyelid closes; these are artistic overlap
adjustments, not measurements of anatomy.

`jawOpen` in FaceKey is an estimated control. `lipSeparation` derives from a
normalized 2D inner-lip gap. Neither establishes jaw rotation, lip depth, or
hidden anatomy. Expressions will not exactly match every person, and the
preview does not provide a complete ARKit target set. This model does not
establish tracking accuracy or create a validated dataset.

To rebuild using an installed Blender, run from the project directory:

```powershell
blender -b --python-exit-code 1 --python experiments/original_face/build_original_face.py
```

This regenerates the Blender and GLB outputs and the static previews; it does
not open a camera or download content.
