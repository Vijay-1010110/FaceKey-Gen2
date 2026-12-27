"""Temporary mouth-boundary deformation and depth probe; never saves source.

Run in Blender with an opened v5 blend and --output-dir in the workspace.
This is a qualitative experiment, not anatomical geometry.
"""
import argparse
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

parser = argparse.ArgumentParser()
parser.add_argument('--output-dir', type=Path, required=True)
args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
args.output_dir.mkdir(parents=True, exist_ok=True)
obj = bpy.data.objects['Maria_J_J_Ong']
arm = next(o for o in bpy.context.scene.objects if o.type == 'ARMATURE')
arm.data.pose_position = 'REST'
overlay = bpy.data.objects.get('FaceKey mouth opening')
if overlay:
    overlay.hide_render = True

# Verified 24-edge existing loop, classified by texture UV V. Preserve Basis,
# vertices, polygons and UVs. Only the copied, in-memory morph values change.
upper = [5274,5273,5271,5270,5269,5268,5267,5553,5738,5737,5741,5744,5743,5749,5748]
lower = [5274,5275,5277,5279,5282,5569,5755,5829,5883,5753,5748]
ring = upper + list(reversed(lower[1:-1]))
keys = obj.data.shape_keys.key_blocks
world3 = obj.matrix_world.to_3x3()
inv3 = world3.inverted()
basis = keys['Basis']
for name in ('jawOpen','lipSeparation'):
    key = keys[name]
    for i in upper[1:-1]:
        original = basis.data[i].co
        delta = world3 @ (key.data[i].co-original)
        # Keep the upper inner rim from following the lower lip down.
        delta.z = 0.0008 if name == 'lipSeparation' else 0.0
        key.data[i].co = original + inv3 @ delta

face_keys = [key for key in keys if key.name != 'Basis']
inverse = obj.matrix_world.inverted()

def make_object(name, verts, polys, color, deformer=None):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([inverse @ Vector(v) for v in verts], [], polys)
    mesh.update()
    for poly in mesh.polygons: poly.use_smooth = True
    item = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(item)
    item.matrix_world = obj.matrix_world.copy()
    item.parent = arm
    group = item.vertex_groups.new(name='mixamorig:Head')
    group.add(list(range(len(mesh.vertices))), 1, 'REPLACE')
    item.modifiers.new('Armature', 'ARMATURE').object = arm
    material = bpy.data.materials.new(name+' material')
    material.diffuse_color = (*color, 1)
    mesh.materials.append(material)
    item.shape_key_add(name='Basis', from_mix=False)
    for old in face_keys:
        key = item.shape_key_add(name=old.name, from_mix=False)
        key.value = 0
        if deformer:
            for i, v in enumerate(mesh.vertices):
                key.data[i].co = v.co + inv3 @ Vector(deformer(old, i, item.matrix_world @ v.co))
    return item

# Copy the actual upper/lower boundary into a recessed, two-ring dark surface.
# Each boundary point follows the same source shape-key displacement.
n = len(ring)
boundary = [obj.matrix_world @ basis.data[i].co for i in ring]
center = sum(boundary, Vector()) / n
verts=[]
for row in (0,1):
    for p in boundary:
        q=p.copy()
        q.x=center.x + (p.x-center.x)*(1 if row==0 else .6)
        q.z=center.z + (p.z-center.z)*(1 if row==0 else .6)
        q.y += .001 if row==0 else .010
        verts.append(tuple(q))
verts.append((center.x,center.y+.012,center.z))
polys=[]
for i in range(n):
    j=(i+1)%n
    polys.append((i,j,n+j,n+i))
    polys.append((n+i,n+j,2*n))
def cavity_delta(old,i,p):
    if i==2*n:
        ds=[world3 @ (old.data[k].co-basis.data[k].co) for k in ring]
        return tuple(sum(ds,Vector())/n)
    k=ring[i%n]
    return tuple(world3 @ (old.data[k].co-basis.data[k].co))
make_object('Boundary-probe cavity',verts,polys,(.065,.006,.012),cavity_delta)

def tooth_row(upper_row):
    verts=[]; polys=[]; centers=[-.011,-.0078,-.0046,-.0015,.0015,.0046,.0078,.011]
    nu,nv=12,8
    for x in centers:
        start=len(verts)
        y=-.0885+.009*(x/.018)**2
        z=1.5623 if upper_row else 1.5588
        rx,ry,rz=.00145,.0013,(.0018 if upper_row else .0015)
        for j in range(nv+1):
            lat=-math.pi/2+math.pi*j/nv
            for i in range(nu):
                lon=2*math.pi*i/nu
                verts.append((x+rx*math.cos(lat)*math.cos(lon),y+ry*math.cos(lat)*math.sin(lon),z+rz*math.sin(lat)))
        for j in range(nv):
            for i in range(nu):
                q=(i+1)%nu
                polys.append((start+j*nu+i,start+j*nu+q,start+(j+1)*nu+q,start+(j+1)*nu+i))
    def delta(old,i,p):
        return (0,0,-.0105 if not upper_row and old.name=='jawOpen' else 0)
    make_object('Boundary-probe upper teeth' if upper_row else 'Boundary-probe lower teeth',verts,polys,(.76,.71,.65),delta)
tooth_row(True);tooth_row(False)

scene=bpy.context.scene
scene.render.engine='BLENDER_WORKBENCH';scene.display.shading.light='STUDIO';scene.display.shading.color_type='TEXTURE'
scene.render.resolution_x=800;scene.render.resolution_y=800;scene.render.resolution_percentage=100
cam_data=bpy.data.cameras.new('Boundary-probe camera');camera=bpy.data.objects.new('Boundary-probe camera',cam_data);scene.collection.objects.link(camera)
camera.location=(0,-3,1.59);camera.rotation_euler=(Vector((0,0,1.59))-camera.location).to_track_quat('-Z','Y').to_euler();cam_data.type='ORTHO';cam_data.ortho_scale=.26;scene.camera=camera
for label, values in {'neutral':{},'partial':{'jawOpen':.15,'lipSeparation':.4},'wide':{'jawOpen':.565,'lipSeparation':.435,'mouthSmileLeft':1,'mouthSmileRight':1},'lip_only':{'lipSeparation':.6}}.items():
    for item in scene.objects:
        if item.type=='MESH' and item.data.shape_keys:
            for key in item.data.shape_keys.key_blocks:
                if key.name!='Basis':key.value=values.get(key.name,0)
    scene.render.filepath=str((args.output_dir/(label+'.png')).resolve())
    bpy.ops.render.render(write_still=True)
print('Boundary probe complete; no source file saved')
