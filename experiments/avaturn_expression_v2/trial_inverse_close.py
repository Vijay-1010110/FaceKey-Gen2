"""Trial an independent lip-gap morph from inverted mouth-close deltas.

This is a visual experiment. The chin height cutoff is an asset-specific
geometric edit, not an anatomical measurement or automatic label.
"""
from pathlib import Path
import math
import bpy
from mathutils import Vector

out=Path(__file__).resolve().parent / 'trial_inverse'
out.mkdir(parents=True, exist_ok=True)
head=bpy.data.objects['Head_Mesh']
keys=head.data.shape_keys.key_blocks
base, source=keys['Basis'],keys['mouthClose']
if 'lipSeparation' in keys:
    raise RuntimeError('Trial expects no pre-existing lipSeparation')
target=head.shape_key_add(name='lipSeparation', from_mix=False)
max_chin=0.0
near_chin=0.0
for dest, neutral, closed in zip(target.data,base.data,source.data):
    z=(head.matrix_world @ neutral.co).z
    w=max(0.0,min(1.0,(z-1.630)/.030))
    w=w*w*(3-2*w)
    dest.co=neutral.co - (closed.co-neutral.co)*w*.70
    if z<=1.630:
        max_chin=max(max_chin,(dest.co-neutral.co).length)
    if z<=1.650:
        near_chin=max(near_chin,(dest.co-neutral.co).length)
assert max_chin == 0.0, max_chin
print('MAX_CHIN_DELTA',max_chin)
print('NEAR_CHIN_DELTA_Z_LE_1.650',near_chin)
scene=bpy.context.scene
scene.render.engine='BLENDER_WORKBENCH'
scene.display.shading.light='STUDIO'
scene.display.shading.color_type='TEXTURE'
scene.render.resolution_x=scene.render.resolution_y=800
scene.render.resolution_percentage=100
scene.render.image_settings.file_format='PNG'
camera=scene.camera
target_center=Vector((0,-.01,1.675))
camera.location=(0,-3,1.675)
camera.rotation_euler=(target_center-camera.location).to_track_quat('-Z','Y').to_euler()
camera.data.ortho_scale=.17
for name, pose in {
    'neutral':{}, 'lip_025':{'lipSeparation':.25}, 'lip_05':{'lipSeparation':.5},
    'lip_1':{'lipSeparation':1}, 'jaw_05_lip_025':{'jawOpen':.5,'lipSeparation':.25},
    'smile_lip':{'mouthSmileLeft':.6,'mouthSmileRight':.6,'lipSeparation':.5}
}.items():
    for ob in scene.objects:
        if ob.type=='MESH' and ob.data.shape_keys:
            for key in ob.data.shape_keys.key_blocks:
                if key.name!='Basis':key.value=pose.get(key.name,0.0)
    bpy.context.view_layer.update()
    scene.render.filepath=str(out / (name+'.png'))
    bpy.ops.render.render(write_still=True)
for name, angle in [('lip_left',-25),('lip_right',25)]:
    for ob in scene.objects:
        if ob.type=='MESH' and ob.data.shape_keys:
            for key in ob.data.shape_keys.key_blocks:
                if key.name!='Basis':key.value=.6 if key.name=='lipSeparation' else 0.0
    a=math.radians(angle)
    camera.location=target_center+Vector((3*math.sin(a),-3*math.cos(a),0))
    camera.rotation_euler=(target_center-camera.location).to_track_quat('-Z','Y').to_euler()
    bpy.context.view_layer.update()
    scene.render.filepath=str(out / (name+'.png'))
    bpy.ops.render.render(write_still=True)
print('Trial rendered to',out)
