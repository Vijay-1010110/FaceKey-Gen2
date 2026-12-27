"""Independently import candidate GLB and verify saved facial morph data."""
from pathlib import Path
import bpy

path=Path(__file__).resolve().parent/'avaturn_lip_candidate_strict.glb'
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=str(path))
head=bpy.data.objects['Head_Mesh']
keys=head.data.shape_keys.key_blocks
assert 'jawOpen' in keys and 'lipSeparation' in keys
assert keys['jawOpen'].value == 0.0 and keys['lipSeparation'].value == 0.0
maximum_fixed=0.0
maximum_moving=0.0
for base,lip in zip(keys['Basis'].data,keys['lipSeparation'].data):
    z=(head.matrix_world@base.co).z
    delta=(head.matrix_world.to_3x3()@(lip.co-base.co)).length
    if z<=1.65:maximum_fixed=max(maximum_fixed,delta)
    else:maximum_moving=max(maximum_moving,delta)
assert maximum_fixed<1e-6,maximum_fixed
assert maximum_moving>0.001,maximum_moving
meshes=[o for o in bpy.data.objects if o.type=='MESH']
assert len(meshes)>=10
print('GLB REIMPORT PASS:',len(meshes),'meshes; fixed max',maximum_fixed,'moving max',maximum_moving)
