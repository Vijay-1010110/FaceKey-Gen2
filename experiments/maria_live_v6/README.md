# Maria v6 mouth interior experiment

These files add a stylized upper and lower tooth row, a tongue, and a dark
mouth backing to the existing v5 facial rig. They are visual approximations:
the original face was not reconstructed into an anatomical oral cavity, and
the inserted parts are shallow surfaces rather than complete solid teeth or a
full tongue. The original source asset and the v5 files remain separate.

The offline candidate files are:

- [Editable Blender model](final_candidate3/maria_facekey_v6.blend)
- [Portable glTF binary](final_candidate3/maria_facekey_v6.glb)
- [Open-mouth preview](final_candidate3/wide_neutral.png)
- [Manual tongue preview](final_candidate3/tongue_manual.png)

## Blender controls

Open the `.blend` in Blender. Select the `Maria_J_J_Ong` face object and use
the shape keys under **Object Data Properties > Shape Keys**. `jawOpen` and
`lipSeparation` are separate artistic controls; the face's expression keys
include smile, frown, blink, brow, and eye-direction controls. Blender drivers
make the mouth backing, teeth, and tongue follow the corresponding face keys.
For a bounded opening, avoid setting both opening keys to 1 simultaneously;
the existing receiver mixes them to reduce overlapping movement.

For the tongue, select the `FaceKey tongue` object and adjust **Object
Properties > Custom Properties > Tongue extend**. This is a manual artistic
control, not a measurement or prediction. A Blender driver fades extension
out as the mouth closes. With a partly open mouth, larger slider values can
place the tongue across the lower lip; adjust the pose as needed.

## Portable GLB

The GLB keeps the mouth parts in the same skinned mesh as the face, with
matching morph targets. Set the mesh morph weights in the destination engine;
`tongueExtend` is a manual target. Blender drivers and the **Tongue extend**
custom-property gate are not part of glTF, so an engine must implement its own
closed-mouth gate if needed. Without that gate, extending the tongue with the
mouth closed can intersect the lips. Some importers expose morphs and
materials differently; verify the model in the intended application.

The source body animation channels, timing, skin bindings, and textures were
checked against the original asset by the project's GLB preservation check.
The GLB was also reimported into Blender and reviewed in closed, open, smile,
oblique, and tongue poses. The mouth is most suitable for front and modestly
oblique views; shading and clipping can appear at stronger angles or extreme
control combinations. The shape is stylized, and no anatomical accuracy or
generalization to other characters is claimed.

An [offline photo comparison](../maria_live_v6_validation/photo_candidate3_review.png)
uses the existing estimated controls for three distinct photos. The smile now
shows teeth, but a tilted, partly occluded wide-open face is still estimated
almost closed. This is a known extraction/mapping failure that the new mouth
geometry does not fix. This small qualitative check is not an accuracy test.

The live launcher can open v6 by choosing **Maria experimental v6** in its
character selector. This experiment has not been validated for live expression
accuracy. No camera was used for this build. The
scripts in this directory build and test this specific experimental asset;
they do not change the original input model.
