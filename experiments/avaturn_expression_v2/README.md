# Experimental avatar lip control

This is a separate derivative test copy of the existing Avaturn avatar from
`experiments/avaturn_preview`, not a newly created original character. The
source avatar and earlier preview remain untouched. It is intended for local
research and visual testing; the avatar's distribution terms have not been
verified.

The new `lipSeparation` shape is an artistic deformation formed from the
avatar's existing `mouthClose` shape with its direction reversed, reduced in
strength, and smoothly faded toward the lower face. On this particular asset,
all `Head_Mesh` vertices with world z <= 1.650 m have exactly zero delta in
this shape. This threshold is a geometric boundary, not an anatomical label.
`jawOpen` remains a separate authored target. The input lip-gap signal is a
normalized 2D landmark proxy; neither the shape nor its input measures jaw
rotation, anatomical lip thickness, or depth.

- `avaturn_lip_candidate_strict.blend`: editable test copy.
- `avaturn_lip_candidate_strict.glb`: exported test model for the custom viewer.
- `candidate_render/video_40s_approx.png`: one qualitative pose with approximate
  current controls sampled from the selected video, not an accuracy metric.
- `trial_strict/`: previous frontal and 25-degree Workbench pose reviews; black
  eyes in those images are Workbench transparency artifacts, not eye colors.

The GLB reimport check confirmed the new target and zero movement below the
boundary. The Blender receiver passed with synthetic input. These checks do not
establish expression-matching accuracy. The lips can expose closed teeth when
lip separation is applied without jaw opening, and inherited mouth geometry
has gaps from some angles. Strong or overlapping expressions can still clip.
The exporter reported reducing some vertices with over four joint influences
to four and selecting one texture sampler for some multi-image shader nodes;
full body-animation equivalence has not been checked. The viewer must drive
matching morph names across all relevant meshes and keep jaw and lip controls
separate; the existing live mapping visually attenuates lip-gap weight by
`(1 - jawOpen)` to reduce overlap.
