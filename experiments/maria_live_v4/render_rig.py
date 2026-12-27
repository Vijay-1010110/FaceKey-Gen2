"""Render a few fixed control combinations for qualitative rig inspection.

Use Blender with an existing .blend, then --output-dir after --. No camera is
used and no source files are changed.
"""
import argparse
import sys
from pathlib import Path

import bpy
from mathutils import Vector

parser = argparse.ArgumentParser()
parser.add_argument('--output-dir', required=True, type=Path)
args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
if not args.output_dir.is_absolute():
    raise ValueError('Use an absolute output directory to avoid Blender resolving paths outside the workspace')
args.output_dir.mkdir(parents=True, exist_ok=True)
for obj in bpy.data.objects:
    if obj.type == 'ARMATURE':
        obj.data.pose_position = 'REST'
scene = bpy.context.scene
scene.render.engine = 'BLENDER_WORKBENCH'
scene.display.shading.light = 'STUDIO'
scene.display.shading.color_type = 'TEXTURE'
scene.render.resolution_x = 800
scene.render.resolution_y = 800
scene.render.resolution_percentage = 100
camera_data = bpy.data.cameras.new('FaceKey comparison camera')
camera = bpy.data.objects.new('FaceKey comparison camera', camera_data)
scene.collection.objects.link(camera)
camera_data.type = 'ORTHO'
camera_data.ortho_scale = .26
camera.location = (0, -3, 1.59)
camera.rotation_euler = (Vector((0, 0, 1.59)) - camera.location).to_track_quat('-Z', 'Y').to_euler()
scene.camera = camera
conditions = {
    'neutral': {},
    'smile': {'mouthSmileLeft': 1, 'mouthSmileRight': 1},
    'jaw_open': {'jawOpen': 1},
    'smile_open': {'mouthSmileLeft': 1, 'mouthSmileRight': 1, 'jawOpen': .565},
    'blink_smile': {'eyeBlinkLeft': .601, 'eyeBlinkRight': .638, 'mouthSmileLeft': 1, 'mouthSmileRight': 1},
    'brow_up': {'browInnerUp': 1, 'browOuterUpLeft': 1, 'browOuterUpRight': 1},
    'brow_down': {'browDownLeft': 1, 'browDownRight': 1},
}
for name, values in conditions.items():
    for obj in bpy.context.scene.objects:
        if obj.type == 'MESH' and obj.data.shape_keys:
            for key in obj.data.shape_keys.key_blocks:
                if key.name != 'Basis':
                    key.value = values.get(key.name, 0)
    scene.render.filepath = str(args.output_dir / (name + '.png'))
    bpy.ops.render.render(write_still=True)
