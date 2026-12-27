"""Verify saved experimental lip shape and lower-head immobility."""
import bpy

head=bpy.data.objects['Head_Mesh']
keys=head.data.shape_keys.key_blocks
base, lip=keys['Basis'],keys['lipSeparation']
assert 'jawOpen' in keys
assert lip.value == 0.0 and keys['jawOpen'].value == 0.0
groups={'z<=1.630': [],'1.630<z<=1.650': [], 'z>1.650': []}
for neutral, posed in zip(base.data,lip.data):
    z=(head.matrix_world @ neutral.co).z
    band='z<=1.630' if z<=1.630 else ('1.630<z<=1.650' if z<=1.650 else 'z>1.650')
    groups[band].append((posed.co-neutral.co).length)
assert max(groups['z<=1.630'], default=0)==0
assert max(groups['1.630<z<=1.650'], default=0)==0
assert max(groups['z>1.650'], default=0)>0.001
print('Lip candidate fixed region, max moved distance by band:', {k:round(max(v,default=0),7) for k,v in groups.items()})
