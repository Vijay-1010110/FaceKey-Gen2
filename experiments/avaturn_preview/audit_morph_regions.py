"""Summarize mouth morph displacement by world-height band for offline review."""
import bpy
from collections import defaultdict

obj = bpy.data.objects['Head_Mesh']
blocks = obj.data.shape_keys.key_blocks
basis = blocks['Basis']
target = blocks['mouthOpen']
stats = defaultdict(list)
for base, morphed in zip(basis.data, target.data):
    world = obj.matrix_world @ base.co
    delta = obj.matrix_world.to_3x3() @ (morphed.co - base.co)
    if abs(world.x) < .06 and world.y < 0:
        stats[round(world.z / .01)*.01].append(delta.length)
for z, values in sorted(stats.items()):
    count = sum(x > .0001 for x in values)
    if count:
        print(f'z={z:.2f}: affected={count}/{len(values)} max={max(values):.4f}')
