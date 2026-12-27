"""Inspect a local GLB in Blender without saving or changing the source."""
from pathlib import Path
import json
import sys
import bpy

source = Path(sys.argv[sys.argv.index('--') + 1]).resolve()
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=False)
bpy.ops.import_scene.gltf(filepath=str(source))
for obj in bpy.data.objects:
    if obj.type == 'ARMATURE':
        print('ARMATURE', obj.name, 'matrix', [list(row) for row in obj.matrix_world])
        for bone in obj.data.bones:
            if 'head' in bone.name.lower() or 'neck' in bone.name.lower():
                print('BONE', bone.name, 'head', list(bone.head_local), 'tail', list(bone.tail_local))
    if obj.type == 'MESH':
        print('MESH', obj.name, 'loc', list(obj.matrix_world.translation), 'dims', list(obj.dimensions),
              'keys', [k.name for k in obj.data.shape_keys.key_blocks] if obj.data.shape_keys else [])
print('IMAGES', [(img.name, img.source, bool(img.packed_file)) for img in bpy.data.images])
