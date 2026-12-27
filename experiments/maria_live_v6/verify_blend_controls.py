"""Check editable Maria mouth-control links in a loaded Blender file."""
import bpy

face = bpy.data.objects['Maria_J_J_Ong']
tongue = bpy.data.objects['FaceKey tongue']
inserts = [bpy.data.objects[name] for name in (
    'FaceKey mouth opening', 'FaceKey upper teeth', 'FaceKey lower teeth', 'FaceKey tongue')]
keys = face.data.shape_keys.key_blocks
for key in keys:
    if key.name != 'Basis':
        key.value = 0
keys['jawOpen'].value = .4
keys['lipSeparation'].value = .1
keys['mouthSmileLeft'].value = .3
tongue['Tongue extend'] = .8
tongue.update_tag()
bpy.context.view_layer.update()
for insert in inserts:
    for name, expected in [('jawOpen',.4), ('lipSeparation',.1), ('mouthSmileLeft',.3)]:
        actual = insert.data.shape_keys.key_blocks[name].value
        assert abs(actual-expected)<1e-5, (insert.name, name, actual, expected)
assert abs(tongue.data.shape_keys.key_blocks['tongueExtend'].value-.8)<1e-5
keys['jawOpen'].value = 0; keys['lipSeparation'].value = 0
bpy.context.view_layer.update()
assert abs(tongue.data.shape_keys.key_blocks['tongueExtend'].value)<1e-5
print('PASS: matching face controls drive all inserts; manual tongue closes safely')
