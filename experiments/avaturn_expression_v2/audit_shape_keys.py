"""Inspect existing Avaturn facial shape deltas without changing the asset."""
from collections import defaultdict
import bpy

head = bpy.data.objects['Head_Mesh']
keys = head.data.shape_keys.key_blocks
base = keys['Basis']
for key in keys:
    if not any(s in key.name.lower() for s in ('jaw', 'mouth', 'lip')):
        continue
    bands = defaultdict(list)
    for v, posed in zip(base.data, key.data):
        p = head.matrix_world @ v.co
        d = head.matrix_world.to_3x3() @ (posed.co - v.co)
        if abs(p.x) < .06 and p.y < 0 and d.length > 1e-6:
            bands[round(p.z / .01) * .01].append(d.length)
    low = [d for z, ds in bands.items() if z < 1.64 for d in ds]
    high = [d for z, ds in bands.items() if 1.65 <= z <= 1.71 for d in ds]
    print('SHAPE',key.name, 'lip_max',round(max(high,default=0),6),'chin_max',round(max(low,default=0),6),
          'bands',[(round(z,3),round(max(v),5),len(v)) for z,v in sorted(bands.items()) if 1.61<=z<=1.71])
