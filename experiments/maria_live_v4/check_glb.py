"""Noninteractive Blender functional checks for the experimental Maria GLB.

The test checks imported shape keys individually and representative combined
poses; it does not establish anatomical accuracy or exhaust combinations.
"""
import argparse
import math
import sys
from pathlib import Path

import bpy

parser = argparse.ArgumentParser()
parser.add_argument('--model', required=True, type=Path)
args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=str(args.model.resolve()))
meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH' and o.data.shape_keys]
assert meshes, 'No imported morph targets'
for obj in bpy.context.scene.objects:
    if obj.type == 'ARMATURE':
        obj.data.pose_position = 'REST'
keys = {key.name for obj in meshes for key in obj.data.shape_keys.key_blocks if key.name != 'Basis'}
expected = {'mouthSmileLeft', 'mouthSmileRight', 'mouthFrownLeft', 'mouthFrownRight',
    'eyeBlinkLeft', 'eyeBlinkRight', 'eyeLookInLeft', 'eyeLookOutLeft',
    'eyeLookUpLeft', 'eyeLookDownLeft', 'eyeLookInRight', 'eyeLookOutRight',
    'eyeLookUpRight', 'eyeLookDownRight', 'browInnerUp', 'browDownLeft',
    'browDownRight', 'browOuterUpLeft', 'browOuterUpRight', 'jawOpen'}
assert keys == expected, (sorted(keys - expected), sorted(expected - keys))
for obj in meshes:
    for key in obj.data.shape_keys.key_blocks:
        if key.name != 'Basis':
            assert abs(key.value) < 1e-7, f'{obj.name}: {key.name} not neutral'
for name in sorted(expected):
    changed = False
    for obj in meshes:
        blocks = obj.data.shape_keys.key_blocks
        key = blocks.get(name)
        if key is None:
            continue
        basis = blocks[0]
        for start, target in zip(basis.data, key.data):
            if not all(math.isfinite(float(x)) for x in target.co):
                raise AssertionError(f'{name} has nonfinite coordinates')
            if (target.co - start.co).length > 1e-7:
                changed = True
    assert changed, f'{name} has no visible geometric displacement'

poses = [
    {'jawOpen': 1, 'mouthSmileLeft': 1, 'mouthSmileRight': 1},
    {'jawOpen': 1, 'mouthFrownLeft': 1, 'mouthFrownRight': 1},
    {'eyeBlinkLeft': 1, 'eyeLookInRight': 1, 'browInnerUp': 1},
    {'eyeBlinkRight': 1, 'eyeLookOutLeft': 1, 'browDownLeft': 1},
]
for pose in poses:
    for obj in meshes:
        for key in obj.data.shape_keys.key_blocks:
            if key.name != 'Basis':
                key.value = pose.get(key.name, 0)
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    for obj in meshes:
        evaluated = obj.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()
        try:
            assert all(math.isfinite(float(x)) for v in mesh.vertices for x in v.co), pose
        finally:
            evaluated.to_mesh_clear()
actions = {action.name for action in bpy.data.actions}
expected_actions = {'idle','dance','death','kick','left_walk','right_walk',
                    'start_walking','stop_walking','t_pose','walk'}
assert expected_actions <= actions, sorted(expected_actions - actions)
print(f'Checked {len(keys)} imported morphs, {len(poses)} combined poses and {len(expected_actions)} body clips.')
