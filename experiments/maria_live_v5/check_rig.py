"""Check the new projected-lip control in an imported GLB, without a camera."""
import argparse
import sys
from pathlib import Path

import bpy

parser = argparse.ArgumentParser()
parser.add_argument('--model', required=True, type=Path)
args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=str(args.model.resolve()))
meshes = [obj for obj in bpy.context.scene.objects if obj.type == 'MESH' and obj.data.shape_keys
          and 'lipSeparation' in obj.data.shape_keys.key_blocks]
if not meshes:
    raise AssertionError('lipSeparation shape key missing after glTF import')
face = max(meshes, key=lambda obj: len(obj.data.vertices))
basis = face.data.shape_keys.key_blocks['Basis']
lip = face.data.shape_keys.key_blocks['lipSeparation']
jaw = face.data.shape_keys.key_blocks['jawOpen']
assert lip.value == 0 and jaw.value == 0
lip_changed = jaw_chin_changed = 0
for vertex, a, b, c in zip(face.data.vertices, basis.data, lip.data, jaw.data):
    world_z = (face.matrix_world @ vertex.co).z
    lip_distance = (b.co - a.co).length
    jaw_distance = (c.co - a.co).length
    lip_changed += lip_distance > 1e-6
    if world_z < 1.545:
        assert lip_distance < 1e-6, 'lip shape must not move lower chin region'
        jaw_chin_changed += jaw_distance > 1e-6
assert lip_changed > 0 and jaw_chin_changed > 0
print(f'GLB controls verified: lip modifies {lip_changed} vertices, keeps lower chin fixed; jaw modifies {jaw_chin_changed} lower-chin vertices')
assert len(bpy.data.actions) >= 10
print('Original body action count:', len(bpy.data.actions))
