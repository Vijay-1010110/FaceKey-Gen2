"""Render the Avaturn preview in offline expression combinations for inspection."""
from pathlib import Path
import math

import bpy
from mathutils import Vector

out = Path(__file__).resolve().parent / 'qa_combined'
out.mkdir(exist_ok=True)
scene = bpy.context.scene
scene.render.engine = 'BLENDER_WORKBENCH'
scene.display.shading.light = 'STUDIO'
scene.display.shading.color_type = 'TEXTURE'
scene.render.resolution_x = scene.render.resolution_y = 800
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = 'PNG'
camera = scene.camera
camera.data.type = 'ORTHO'
camera.data.ortho_scale = .17
target = Vector((0, -.01, 1.675))
poses = [
    ('neutral', {}, 0),
    ('jaw_only', {'jawOpen': .7}, 0),
    ('lip_only', {'lipSeparation': .8}, 0),
    ('combined', {'jawOpen': .5, 'lipSeparation': .35}, 0),
    ('combined_wide', {'jawOpen': .8, 'lipSeparation': .10}, 0),
    ('smile_open', {'jawOpen': .25, 'lipSeparation': .375,
                    'mouthSmileLeft': .8, 'mouthSmileRight': .8}, 0),
    ('combined_left', {'jawOpen': .5, 'lipSeparation': .35}, -25),
    ('combined_right', {'jawOpen': .5, 'lipSeparation': .35}, 25),
]
for name, values, angle in poses:
    for obj in scene.objects:
        if obj.type == 'MESH' and obj.data.shape_keys:
            for key in obj.data.shape_keys.key_blocks:
                if key.name != 'Basis':
                    key.value = values.get(key.name, 0.0)
    a = math.radians(angle)
    camera.location = target + Vector((3*math.sin(a), -3*math.cos(a), 0))
    camera.rotation_euler = (target-camera.location).to_track_quat('-Z', 'Y').to_euler()
    bpy.context.view_layer.update()
    scene.render.filepath = str(out / f'{name}.png')
    bpy.ops.render.render(write_still=True)
print('Wrote', len(poses), 'offline previews to', out)
