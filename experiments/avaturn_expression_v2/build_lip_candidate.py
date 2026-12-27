"""Create a separate Avaturn lip-gap preview from the existing Blender copy.

The new control is an artistic deformation derived from the avatar's authored
mouthClose morph, not a measurement of jaw rotation, depth, or hidden anatomy.
The input blend file stays untouched; no webcam or external service is used.
"""
from pathlib import Path
import bpy

output = Path(__file__).resolve().parent / 'avaturn_lip_candidate_strict.blend'
if output.exists():
    raise FileExistsError(f'Refusing to overwrite {output}')
head = bpy.data.objects['Head_Mesh']
keys = head.data.shape_keys.key_blocks
if 'lipSeparation' in keys:
    raise ValueError('Source already has a lipSeparation key')
base, closed = keys['Basis'], keys['mouthClose']
lip = head.shape_key_add(name='lipSeparation', from_mix=False)
count = 0
for dest, neutral, source in zip(lip.data, base.data, closed.data):
    z = (head.matrix_world @ neutral.co).z
    # Existing scene coordinates, meters; this is a hand-tuned geometric
    # falloff, not a claim that the height boundary identifies anatomy.
    weight = max(0.0, min(1.0, (z - 1.650) / 0.020))
    weight = weight * weight * (3.0 - 2.0 * weight)
    dest.co = neutral.co - (source.co - neutral.co) * weight * 0.55
    if z <= 1.650 and (dest.co - neutral.co).length != 0:
        raise AssertionError('Unexpected movement in fixed chin region')
    count += (dest.co - neutral.co).length > 1e-7
if not count:
    raise ValueError('No vertices moved')
for ob in bpy.context.scene.objects:
    if ob.type == 'MESH' and ob.data.shape_keys:
        for key in ob.data.shape_keys.key_blocks:
            if key.name != 'Basis':
                key.value = 0
bpy.context.scene['facekey_lip_shape_note'] = (
    'Artistic inverse-mouthClose shape; lower head z<=1.650 fixed in the source model. '
    'This does not establish anatomical lip thickness or jaw rotation.'
)
bpy.ops.wm.save_as_mainfile(filepath=str(output))
print('Saved candidate:', output, 'changed vertices:', count)
