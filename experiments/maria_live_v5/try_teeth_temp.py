import argparse
import math
import sys
from pathlib import Path
import bpy
from mathutils import Vector

p = argparse.ArgumentParser()
p.add_argument('--output-dir', type=Path, required=True)
a = p.parse_args(sys.argv[sys.argv.index('--')+1:])
a.output_dir.mkdir(parents=True, exist_ok=True)
face = bpy.data.objects['Maria_J_J_Ong']
arm = next(obj for obj in bpy.data.objects if obj.type == 'ARMATURE')
arm.data.pose_position = 'REST'
inv = face.matrix_world.to_3x3().inverted()

def smooth(a,b,x):
    t = max(0,min(1,(x-a)/(b-a)))
    return t*t*(3-2*t)

mesh = bpy.data.meshes.new('Test teeth')
verts, polygons = [], []
segments = 32
for i in range(segments+1):
    t = i/segments*2-1
    x = .0138*t
    y = -.1014+.015*(x/.019)**2
    z = 1.5641+.00125*smooth(0,.006,abs(x))
    falloff = (max(0,1-t*t))**.5
    for off in (0,-.00001*falloff):
        verts.append(face.matrix_world.inverted() @ Vector((x,y,z+off)))
for i in range(segments):
    polygons.append((i*2,i*2+1,i*2+3,i*2+2))
mesh.from_pydata(verts,[],polygons)
mesh.update()
for poly in mesh.polygons: poly.use_smooth = True
obj = bpy.data.objects.new('Test teeth',mesh)
bpy.context.collection.objects.link(obj)
obj.matrix_world=face.matrix_world.copy()
material=bpy.data.materials.new('Test teeth shade')
material.diffuse_color=(.69,.64,.60,1)
mesh.materials.append(material)
obj.shape_key_add(name='Basis',from_mix=False)
for name in ('jawOpen','lipSeparation','mouthSmileLeft','mouthSmileRight','mouthFrownLeft','mouthFrownRight'):
    key=obj.shape_key_add(name=name,from_mix=False); key.value=0
    for i,v in enumerate(mesh.vertices):
        x,y,z=obj.matrix_world@v.co
        t=x/.0138
        if name in ('jawOpen','lipSeparation'):
            f=math.sqrt(max(0,1-t*t))
            dz=(.0001 if i%2==0 else -.0026)*f
            key.data[i].co=v.co+inv@Vector((0,0,dz))
        else:
            side=1 if name.endswith('Left') else -1
            dz=.006 if 'Smile' in name else -.0025
            weight=math.exp(-((x-side*.020)/.016)**2-((z-1.565)/.012)**2)
            dx=.003 if 'Smile' in name else .0017
            key.data[i].co=v.co+inv@Vector((side*dx*weight,0,dz*weight))

scene=bpy.context.scene
scene.render.engine='BLENDER_WORKBENCH'
scene.display.shading.light='STUDIO';scene.display.shading.color_type='MATERIAL'
# Existing character texture needs TEXTURE; material-only teeth retain their color.
scene.display.shading.color_type='TEXTURE'
scene.render.resolution_x=800;scene.render.resolution_y=800;scene.render.resolution_percentage=100
cam_data=bpy.data.cameras.new('test');cam=bpy.data.objects.new('test',cam_data);scene.collection.objects.link(cam)
cam.location=(0,-3,1.59);cam.rotation_euler=(Vector((0,0,1.59))-cam.location).to_track_quat('-Z','Y').to_euler()
cam_data.type='ORTHO';cam_data.ortho_scale=.26;scene.camera=cam
cases={'closed':{},'smile_open':{'jawOpen':.1,'lipSeparation':.495,'mouthSmileLeft':1,'mouthSmileRight':1},'wide':{'jawOpen':.565,'lipSeparation':.435,'mouthSmileLeft':1,'mouthSmileRight':1}}
for name,values in cases.items():
    for item in scene.objects:
        if item.type=='MESH' and item.data.shape_keys:
            for key in item.data.shape_keys.key_blocks:
                if key.name!='Basis': key.value=values.get(key.name,0)
    scene.render.filepath=str(a.output_dir.resolve()/(name+'.png'))
    bpy.ops.render.render(write_still=True)
