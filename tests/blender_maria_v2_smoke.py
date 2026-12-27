"""Inspect a generated Maria GLB and render extreme controls in Blender.

blender -b --python-exit-code 1 --python tests/blender_maria_v2_smoke.py -- MODEL.glb OUTPUT_DIR
"""
import math
from pathlib import Path
import sys
import bpy

args = sys.argv[sys.argv.index('--') + 1:]
if len(args) != 2:
    raise ValueError('Expected MODEL.glb OUTPUT_DIR')
model, output = map(lambda x: Path(x).resolve(), args)
output.mkdir(parents=True, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=str(model))
obj = bpy.data.objects['Maria_J_J_Ong']
keys = obj.data.shape_keys.key_blocks
expected = ['mouthSmileLeft', 'mouthSmileRight', 'mouthFrownLeft', 'mouthFrownRight']
expected += ['eyeBlink'+side for side in ('Left', 'Right')]
expected += ['eyeLook'+direction+side for side in ('Left', 'Right')
             for direction in ('In', 'Out', 'Up', 'Down')]
assert set(keys.keys()) == set(expected + ['Basis']), list(keys.keys())
assert all(abs(keys[name].value) < 1e-6 for name in expected), 'All controls must default to zero'

changes = {}
for name in expected:
    changes[name] = {i for i, (a,b) in enumerate(zip(keys['Basis'].data, keys[name].data))
                     if (a.co-b.co).length > 1e-5}
    assert changes[name], name + ' has no deformation'
assert not (changes['eyeBlinkLeft'] & changes['eyeBlinkRight']), 'Blink sides must be independent'
assert (changes['mouthSmileLeft'] - changes['mouthSmileRight'] and
        changes['mouthSmileRight'] - changes['mouthSmileLeft']), 'Smile sides must have distinct influence'
for side in ('Left', 'Right'):
    for direction in ('In', 'Out', 'Up', 'Down'):
        assert len(changes['eyeLook'+direction+side]) == 16, 'Expected one eye component per gaze key'

arm = bpy.data.objects['Armature']
arm.data.pose_position = 'REST'
scene = bpy.context.scene
scene.render.engine = 'BLENDER_WORKBENCH'
scene.display.shading.light = 'STUDIO'
scene.display.shading.color_type = 'TEXTURE'
scene.render.resolution_x = 900
scene.render.resolution_y = 650
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = 'PNG'
camera_data = bpy.data.cameras.new('FaceKeyTestCamera')
camera = bpy.data.objects.new('FaceKeyTestCamera', camera_data)
scene.collection.objects.link(camera)
camera.location = (0,-1,1.602)
camera.rotation_euler = (math.pi/2,0,0)
camera_data.type = 'ORTHO'
camera_data.ortho_scale = .18
scene.camera = camera
cases = {
    'neutral': {},
    'blink_both': {'eyeBlinkLeft':1, 'eyeBlinkRight':1},
    'blink_left': {'eyeBlinkLeft':1},
    'blink_right': {'eyeBlinkRight':1},
    'gaze_in': {'eyeLookInLeft':1, 'eyeLookInRight':1},
    'gaze_up': {'eyeLookUpLeft':1, 'eyeLookUpRight':1},
    # Receiver suppresses gaze on the closed side; this checks a simultaneous
    # closed left eye and right gaze using the output weights it applies.
    'blink_left_gaze_right': {'eyeBlinkLeft':1, 'eyeLookUpRight':1},
    'smile': {'mouthSmileLeft':1, 'mouthSmileRight':1},
    'frown': {'mouthFrownLeft':1, 'mouthFrownRight':1},
}
for name, active in cases.items():
    for control in expected:
        keys[control].value = active.get(control, 0)
    scene.render.filepath = str(output / (name + '.png'))
    bpy.ops.render.render(write_still=True)
print('Maria GLB controls and renders verified:', model)
