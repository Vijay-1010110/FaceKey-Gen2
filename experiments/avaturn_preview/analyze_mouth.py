"""Report coarse displacement statistics for an existing mouth morph."""
from collections import defaultdict
import bpy

obj = bpy.data.objects['Head_Mesh']
keys = obj.data.shape_keys.key_blocks
reference, target = keys['Basis'], keys['mouthOpen']
bins = defaultdict(list)
for base, posed in zip(reference.data, target.data):
    d = posed.co - base.co
    if d.length > .0001:
        bins[round(base.co.z / .01) * .01].append((base.co.x, base.co.y, d.length, d.z))
for z, rows in sorted(bins.items()):
    print('Z', round(z,3), 'N', len(rows), 'x', round(min(r[0] for r in rows),3), round(max(r[0] for r in rows),3), 'y', round(min(r[1] for r in rows),3), round(max(r[1] for r in rows),3), 'max_delta', round(max(r[2] for r in rows),4), 'avg_dz', round(sum(r[3] for r in rows)/len(rows),4))
