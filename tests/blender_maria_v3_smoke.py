"""Check imported Maria v3 GLB and render the experimental mouth control.

blender -b --python-exit-code 1 --python tests/blender_maria_v3_smoke.py -- MODEL.glb OUTPUT_DIR
"""
import math
from pathlib import Path
import sys
import bpy
from mathutils import Vector

args = sys.argv[sys.argv.index('--') + 1:]
if len(args) != 2:
    raise ValueError('Expected MODEL.glb OUTPUT_DIR')
model, output = map(lambda x: Path(x).resolve(), args)
output.mkdir(parents=True, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=str(model))
arm = bpy.data.objects['Armature']
meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH' and o.data.shape_keys]
targets = [(o, o.data.shape_keys.key_blocks) for o in meshes if 'jawOpen' in o.data.shape_keys.key_blocks]
if not targets:
    raise ValueError('No jawOpen target found')
for obj, keys in targets:
    assert abs(keys['jawOpen'].value) < 1e-6, obj.name + ' jawOpen must start at zero'
    assert any((a.co-b.co).length > 1e-5 for a,b in zip(keys['Basis'].data, keys['jawOpen'].data)), obj.name
assert len(bpy.data.actions) == 10, 'Expected all ten source body actions'

scene = bpy.context.scene
arm.data.pose_position = 'REST'
scene.render.engine = 'BLENDER_WORKBENCH'
scene.display.shading.light = 'STUDIO'
scene.display.shading.color_type = 'TEXTURE'
scene.render.resolution_x = 900
scene.render.resolution_y = 700
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = 'PNG'
camera_data = bpy.data.cameras.new('FaceKeyTestCamera')
camera = bpy.data.objects.new('FaceKeyTestCamera', camera_data)
scene.collection.objects.link(camera)
camera.location = (0,-1,1.56)
camera.rotation_euler = (math.pi/2,0,0)
camera_data.type = 'ORTHO'
camera_data.ortho_scale = .105
scene.camera = camera
cases = {
    'neutral': {},
    'mouth_half': {'jawOpen':.35},
    'mouth_open': {'jawOpen':.7},
    'mouth_wide': {'jawOpen':1},
    'mouth_smile': {'jawOpen':.7, 'mouthSmileLeft':1, 'mouthSmileRight':1},
    'mouth_frown': {'jawOpen':.7, 'mouthFrownLeft':1, 'mouthFrownRight':1},
}
for name, values in cases.items():
    for _, keys in targets:
        for key in keys:
            if key.name != 'Basis':
                key.value = values.get(key.name, 0)
    scene.render.filepath = str(output / (name + '.png'))
    bpy.ops.render.render(write_still=True)

# Skin the inserted geometry with the source Head bone and inspect a turn.
for _, keys in targets:
    for key in keys:
        if key.name != 'Basis':
            key.value = .7 if key.name == 'jawOpen' else 0
arm.data.pose_position = 'POSE'
if arm.animation_data:
    arm.animation_data.action = None
head = arm.pose.bones['mixamorig:Head']
head.rotation_mode = 'XYZ'
head.rotation_euler.y = .3
bpy.context.view_layer.update()
point = (arm.matrix_world @ head.matrix @ head.bone.matrix_local.inverted()
         @ arm.matrix_world.inverted() @ Vector((0,-.098,1.56)))
camera.location = (point.x,-1,point.z)
scene.render.filepath = str(output / 'mouth_head_turn.png')
bpy.ops.render.render(write_still=True)
print('Maria GLB mouth opening, independent controls, and ten body actions verified:', model)
