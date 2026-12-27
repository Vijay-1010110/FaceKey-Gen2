"""Offline mouth-cavity prototype; loads an existing v5 blend.

The geometry is a stylized model, not an anatomical reconstruction. No camera.
"""
import argparse
import math
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector

p = argparse.ArgumentParser()
p.add_argument('--output-dir', type=Path, required=True)
p.add_argument('--component', choices=('all','face','cavity','upper','lower','tongue'), default='all')
p.add_argument('--no-cut', action='store_true')
p.add_argument('--correct-lips', action='store_true')
a = p.parse_args(sys.argv[sys.argv.index('--')+1:])
a.output_dir.mkdir(parents=True, exist_ok=True)
face = bpy.data.objects['Maria_J_J_Ong']
arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
arm.data.pose_position = 'REST'
inverse = face.matrix_world.inverted()
inverse3 = face.matrix_world.to_3x3().inverted()

def smooth(a,b,x):
    t=max(0,min(1,(x-a)/(b-a)))
    return t*t*(3-2*t)

old = bpy.data.objects.get('FaceKey mouth opening')
if old:
    bpy.data.objects.remove(old, do_unlink=True)

# Remove only the tiny triangles bridging the original seam. Vertices and
# deformation keys are retained; the original file is never edited.
before = {k.name: [v.co.copy() for v in k.data] for k in face.data.shape_keys.key_blocks}
bm = bmesh.new()
bm.from_mesh(face.data)
bm.faces.ensure_lookup_table()
cut = []
for poly in bm.faces:
    pts = [face.matrix_world @ v.co for v in poly.verts]
    if max(abs(p.x) for p in pts) < .017 and max(p.y for p in pts) < -.06 and min(p.z for p in pts) < 1.5645 < max(p.z for p in pts):
        cut.append(poly)
print('removed seam triangles', len(cut))
if len(cut) != 16:
    raise ValueError('Unexpected seam topology')
if not a.no_cut:
    bmesh.ops.delete(bm, geom=cut, context='FACES_ONLY')
bm.to_mesh(face.data)
bm.free()
face.data.update()
for k in face.data.shape_keys.key_blocks:
    if len(k.data) != len(before[k.name]) or max((a.co-b).length for a,b in zip(k.data,before[k.name])) > 1e-8:
        raise ValueError('Shape keys changed while cutting the seam')

if a.correct_lips:
    # The source has an existing opening boundary. Its upper chain was being
    # pulled down with the lower lip, so the black patch hid distorted faces.
    # Correct only the upper chain and its two neighboring rings.
    upper=[5273,5271,5270,5269,5268,5267,5553,5738,5737,5741,5744,5743,5749]
    lower={5275,5277,5279,5282,5569,5755,5829,5883,5753}
    neighbors=[set() for _ in face.data.vertices]
    for poly in face.data.polygons:
        ids=list(poly.vertices)
        for u,v in zip(ids,ids[1:]+ids[:1]):neighbors[u].add(v);neighbors[v].add(u)
    distances={i:0 for i in upper};frontier=set(upper)
    for level in (1,2):
        nxt=set()
        for i in frontier:
            for j in neighbors[i]:
                if j not in distances and j not in lower:
                    distances[j]=level;nxt.add(j)
        frontier=nxt
    basis=face.data.shape_keys.key_blocks['Basis']
    for name in ('jawOpen','lipSeparation'):
        key=face.data.shape_keys.key_blocks[name]
        for i,level in distances.items():
            p=face.matrix_world @ face.data.vertices[i].co
            if abs(p.x) > .019 or not 1.562 < p.z < 1.575:continue
            # Fade across neighboring rings and toward fixed corners.
            weight=(1,.65,.3)[level]*(1-smooth(.012,.019,abs(p.x)))
            original=key.data[i].co.copy()
            delta_world=face.matrix_world.to_3x3() @ (original-basis.data[i].co)
            key.data[i].co=original + inverse3 @ Vector((0,0,-delta_world.z*weight))

names = [k.name for k in face.data.shape_keys.key_blocks if k.name != 'Basis']
def make_mesh(name, world_vertices, polygons, color, deformations=None):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([inverse @ Vector(v) for v in world_vertices], [], polygons)
    mesh.update()
    for poly in mesh.polygons: poly.use_smooth = True
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.parent = arm
    obj.matrix_world = face.matrix_world.copy()
    group = obj.vertex_groups.new(name='mixamorig:Head')
    group.add(list(range(len(mesh.vertices))), 1, 'REPLACE')
    mod = obj.modifiers.new('Armature', 'ARMATURE'); mod.object = arm
    mat = bpy.data.materials.new(name+' material')
    mat.diffuse_color = (*color, 1)
    mat.use_nodes = True
    bsdf=mat.node_tree.nodes['Principled BSDF']
    bsdf.inputs['Base Color'].default_value = (*color, 1)
    bsdf.inputs['Roughness'].default_value = .8
    mesh.materials.append(mat)
    obj.shape_key_add(name='Basis', from_mix=False)
    for control in names:
        key = obj.shape_key_add(name=control, from_mix=False); key.value=0
        if deformations:
            for idx,v in enumerate(mesh.vertices):
                world = obj.matrix_world @ v.co
                delta = deformations(control, world, idx)
                key.data[idx].co = v.co + inverse3 @ Vector(delta)
    return obj

# A shaded concave surface behind the newly cut lip seam. The ring expands
# with the two existing opening controls; it is not an anatomical estimate.
segments = 48
verts=[]; polys=[]
for row in range(3):
    for i in range(segments):
        angle=2*math.pi*i/segments
        width=[.018,.015,.003][row]
        height=[.0002,.0002,.0002][row]
        verts.append((width*math.cos(angle),[-.0938,-.086,-.081][row],1.5644+height*math.sin(angle)))
for row in range(2):
    for i in range(segments):
        j=(i+1)%segments;polys.append((row*segments+i,row*segments+j,(row+1)*segments+j,(row+1)*segments+i))
def cavity_delta(name,p,i):
    if name not in ('jawOpen','lipSeparation'): return (0,0,0)
    angle=2*math.pi*(i%segments)/segments
    s=math.sin(angle)
    amount= .0125 if name=='jawOpen' else .0105
    return (0,0,amount*(.12*s if s>0 else s))
make_mesh('FaceKey mouth cavity',verts,polys,(.075,.008,.014),cavity_delta)

# Rounded individual tooth volumes rather than an expanding white strip.
def tooth_row(upper):
    vertices=[]; faces=[]
    centers=[-.0126,-.0094,-.0058,-.00195,.00195,.0058,.0094,.0126]
    nu,nv=12,8
    for c in centers:
        start=len(vertices)
        rx=.0018 if abs(c)<.008 else .0015
        rz=.0021 if upper else .0017
        zc=1.5622 if upper else 1.5584
        # Behind the curved lip at rest; the source mesh's front is -Y.
        y=-.0875+.008*(c/.018)**2
        for j in range(nv+1):
            lat=-math.pi/2+math.pi*j/nv
            for i in range(nu):
                lon=2*math.pi*i/nu
                vertices.append((c+rx*math.cos(lat)*math.cos(lon),y+.0016*math.cos(lat)*math.sin(lon),zc+rz*math.sin(lat)))
        for j in range(nv):
            for i in range(nu):
                q=(i+1)%nu
                faces.append((start+j*nu+i,start+j*nu+q,start+(j+1)*nu+q,start+(j+1)*nu+i))
    def delta(name,p,i):
        if not upper and name == 'jawOpen':return (0,0,-.0125)
        return (0,0,0)
    return make_mesh('FaceKey upper teeth' if upper else 'FaceKey lower teeth',vertices,faces,(.76,.71,.65),delta)
tooth_row(True);tooth_row(False)

# Manual tongue control: the surface is a separate object and is never
# driven by MediaPipe mouth data. Static basis and jaw-relative following are
# visual rig behavior, not a measurement of tongue position.
verts=[]; polys=[];nu,nv=24,10
for j in range(nv+1):
    lat=-math.pi/2+math.pi*j/nv
    for i in range(nu):
        lon=2*math.pi*i/nu
        verts.append((.010*math.cos(lat)*math.cos(lon),-.086+.003*math.cos(lat)*math.sin(lon),1.556+.0017*math.sin(lat)))
for j in range(nv):
    for i in range(nu):
        k=(i+1)%nu;polys.append((j*nu+i,j*nu+k,(j+1)*nu+k,(j+1)*nu+i))
def tongue_delta(name,p,i):
    if name=='jawOpen': return (0,0,-.007)
    return (0,0,0)
tongue=make_mesh('FaceKey tongue',verts,polys,(.38,.09,.11),tongue_delta)
tongue.shape_key_add(name='tongueExtend',from_mix=False).value=0
for v,k in zip(tongue.data.vertices,tongue.data.shape_keys.key_blocks['tongueExtend'].data):
    k.co=v.co+inverse3@Vector((0,-.008,0))

if a.component != 'all':
    keep={'face':'Maria_J_J_Ong','cavity':'FaceKey mouth cavity','upper':'FaceKey upper teeth',
          'lower':'FaceKey lower teeth','tongue':'FaceKey tongue'}[a.component]
    for item in bpy.context.scene.objects:
        if item.type == 'MESH':
            item.hide_render = item.name != keep

scene=bpy.context.scene
scene.render.engine='BLENDER_WORKBENCH';scene.display.shading.light='STUDIO';scene.display.shading.color_type='TEXTURE'
scene.render.resolution_x=800;scene.render.resolution_y=800;scene.render.resolution_percentage=100
cam_data=bpy.data.cameras.new('Mouth test camera');cam=bpy.data.objects.new('Mouth test camera',cam_data);scene.collection.objects.link(cam)
cam.location=(0,-3,1.59);cam.rotation_euler=(Vector((0,0,1.59))-cam.location).to_track_quat('-Z','Y').to_euler();cam_data.type='ORTHO';cam_data.ortho_scale=.26;scene.camera=cam
conditions={'closed':{},'partial':{'jawOpen':.15,'lipSeparation':.4},'wide':{'jawOpen':.565,'lipSeparation':.435,'mouthSmileLeft':1,'mouthSmileRight':1},'tongue_manual':{'jawOpen':.565,'lipSeparation':.435,'tongueExtend':.8}}
for label,values in conditions.items():
    for obj in scene.objects:
        if obj.type=='MESH' and obj.data.shape_keys:
            for key in obj.data.shape_keys.key_blocks:
                if key.name!='Basis':key.value=values.get(key.name,0)
    scene.render.filepath=str(a.output_dir.resolve()/(label+'.png'))
    bpy.ops.render.render(write_still=True)
