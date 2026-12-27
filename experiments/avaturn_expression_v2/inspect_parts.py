"""Summarize mesh sizes, transforms, and available lip controls."""
import bpy
for ob in bpy.context.scene.objects:
    if ob.type != 'MESH': continue
    keys=ob.data.shape_keys
    names=[k.name for k in keys.key_blocks] if keys else []
    print(ob.name, len(ob.data.vertices), [k for k in names if k in ('jawOpen','mouthOpen','mouthClose','mouthLowerDownLeft','mouthUpperUpLeft')], 'matrix', [list(r) for r in ob.matrix_world])
