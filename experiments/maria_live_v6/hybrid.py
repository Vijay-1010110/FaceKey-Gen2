"""Build and review a stylized shallow mouth insert for the v5 Maria rig.

The insert is an artistic approximation, not an anatomical reconstruction.
Run in Blender with the existing editable blend loaded. No camera is used.
"""
import argparse
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

parser = argparse.ArgumentParser()
parser.add_argument('--output-dir', required=True, type=Path)
args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
args.output_dir.mkdir(parents=True, exist_ok=True)
face = bpy.data.objects['Maria_J_J_Ong']
patch = bpy.data.objects['FaceKey mouth opening']
arm = next(o for o in bpy.data.objects if o.type == 'ARMATURE')
arm.data.pose_position = 'REST'
inv = face.matrix_world.inverted()
inv3 = face.matrix_world.to_3x3().inverted()
controls = [k.name for k in patch.data.shape_keys.key_blocks if k.name != 'Basis']

def edge(x, keyname, edge_index):
    # The v5 patch stores upper/lower vertices alternately in X order.
    key = patch.data.shape_keys.key_blocks[keyname]
    p = max(0.0, min(40.0, (x / .019 + 1) * 20))
    i = min(39, int(p)); f = p - i
    a = patch.matrix_world @ key.data[2*i + edge_index].co
    b = patch.matrix_world @ key.data[2*(i+1) + edge_index].co
    return a.lerp(b, f)

def create(name, pieces, color, depth, curve=.7):
    verts, faces, coords, centers_idx = [], [], [], set()
    # Each piece is a rounded rectangle in (X, fraction down the mouth).
    for cx, width, top, bottom, corner in pieces:
        outline = []
        for ox, oy, start in [(1,-1,-90),(1,1,0),(-1,1,90),(-1,-1,180)]:
            for i in range(5):
                angle = math.radians(start + i*90/4)
                x = cx + ox*(width/2-corner*width) + corner*width*math.cos(angle)
                v = (top+bottom)/2 + oy*((bottom-top)/2-corner*(bottom-top)) + corner*(bottom-top)*math.sin(angle)
                outline.append((x,v))
        start = len(coords)
        centers_idx.add(start)
        coords.append((cx,(top+bottom)/2)); coords.extend(outline)
        for i in range(len(outline)):
            faces.append((start, start+1+i, start+1+(i+1)%len(outline)))
    for x, v in coords:
        pos = edge(x, 'Basis', 0)
        # Keep the rows level: the source patch rises substantially at its
        # ends, which otherwise folds a rigid dental row into a sharp V.
        center = edge(0, 'Basis', 0)
        pos.z = center.z + curve*(pos.z-center.z)
        # Preserve a nonzero height in the basis: exporters may discard a
        # triangle that is degenerate before morphing it open.
        pos.z += .00010*(.5-v)
        pos.y += .00010
        verts.append(inv @ pos)
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces); mesh.update()
    for poly in mesh.polygons: poly.use_smooth = True
    obj = bpy.data.objects.new(name, mesh); bpy.context.collection.objects.link(obj)
    obj.parent = arm; obj.matrix_world = face.matrix_world.copy()
    obj.vertex_groups.new(name='mixamorig:Head').add(list(range(len(verts))), 1.0, 'REPLACE')
    obj.modifiers.new('Armature', 'ARMATURE').object = arm
    mat = bpy.data.materials.new(name + ' material'); mat.diffuse_color = (*color, 1)
    mat.use_nodes = True
    shader = mat.node_tree.nodes['Principled BSDF']
    shader.inputs['Base Color'].default_value = (*color,1)
    shader.inputs['Roughness'].default_value = .72
    mat.use_backface_culling = False
    mesh.materials.append(mat)
    obj.shape_key_add(name='Basis', from_mix=False)
    for control in controls:
        target = obj.shape_key_add(name=control, from_mix=False)
        for i,(x,v) in enumerate(coords):
            base_top = edge(x, 'Basis', 0)
            center_top = edge(0, 'Basis', 0)
            top = edge(0,control,0); bottom = edge(0,control,1)
            side_top = edge(x,control,0)
            side_bottom = edge(x,control,1)
            if control in ('jawOpen','lipSeparation'):
                center_dz = top.lerp(bottom,v).z - center_top.z
                side_dz = side_top.lerp(side_bottom,v).z - base_top.z
                dz = (1-curve)*center_dz + curve*side_dz
                # A small raised center makes each visible face shallowly
                # convex; it is still not an enclosed anatomical volume.
                delta = Vector((0, -depth-(.0002 if i in centers_idx else 0), dz))
            else:
                delta = Vector((side_top.x-base_top.x,side_top.y-base_top.y,
                                (1-curve)*(top.z-center_top.z)+curve*(side_top.z-base_top.z)))
            target.data[i].co = mesh.vertices[i].co + inv3 @ delta
    return obj, coords

centers = [-.0111,-.0081,-.0049,-.00165,.00165,.0049,.0081,.0111]
upper = [(x,.0029 if abs(x)<.009 else .0026,.025,.27,.20) for x in centers]
lower = [(x,.0028 if abs(x)<.009 else .0024,.65,.78,.22) for x in centers]
create('FaceKey upper teeth',upper,(.83,.78,.69),.0008)
create('FaceKey lower teeth',lower,(.77,.72,.65),.0007)
tongue, tongue_coords = create('FaceKey tongue',[(0,.015,.38,.70,.46)],(.65,.22,.27),.0005,curve=0)
tongue.shape_key_add(name='tongueExtend',from_mix=False)
for key in tongue.data.shape_keys.key_blocks:
    key.value=0
for v,k,(_,fraction) in zip(tongue.data.vertices,tongue.data.shape_keys.key_blocks['tongueExtend'].data,tongue_coords):
    # The manual control brings the tongue forward and broadens its exposed
    # surface; no tracker predicts this control.
    k.co=v.co+inv3 @ Vector((0,-.004,-.0015-(fraction-.54)*.020))

# In the editable Blender file, the face's controls drive the matching keys
# on the insert. Exported formats need their own matching-control routing;
# Blender drivers are not a portable glTF feature.
for insert in (patch, bpy.data.objects['FaceKey upper teeth'],
               bpy.data.objects['FaceKey lower teeth'], tongue):
    for name in controls:
        key = insert.data.shape_keys.key_blocks[name]
        curve = key.driver_add('value')
        driver = curve.driver
        driver.type = 'SCRIPTED'; driver.expression = 'face_control'
        var = driver.variables.new(); var.name = 'face_control'; var.type = 'SINGLE_PROP'
        var.targets[0].id_type = 'KEY'
        var.targets[0].id = face.data.shape_keys
        var.targets[0].data_path = f'key_blocks["{name}"].value'

# Blender-only safety gate for the manual tongue slider: the extension is
# suppressed while the mouth is closed. It is not a prediction of tongue
# position. Other applications must implement equivalent routing themselves.
tongue['Tongue extend'] = 0.0
tongue.id_properties_ui('Tongue extend').update(min=0.0, max=1.0, description='Manual tongue extension; open the mouth first')
driver = tongue.data.shape_keys.key_blocks['tongueExtend'].driver_add('value').driver
driver.type = 'SCRIPTED'; driver.expression = 'amount * min(1.0, max(0.0, 2.0 * (jaw + lip)))'
for name, target, path, kind in [
        ('amount', tongue, '["Tongue extend"]', 'OBJECT'),
        ('jaw', face.data.shape_keys, 'key_blocks["jawOpen"].value', 'KEY'),
        ('lip', face.data.shape_keys, 'key_blocks["lipSeparation"].value', 'KEY')]:
    var=driver.variables.new(); var.name=name; var.type='SINGLE_PROP'
    var.targets[0].id_type=kind; var.targets[0].id=target; var.targets[0].data_path=path

scene = bpy.context.scene
scene.render.engine='BLENDER_WORKBENCH'; scene.display.shading.light='STUDIO'; scene.display.shading.color_type='TEXTURE'
scene.render.resolution_x=800; scene.render.resolution_y=800; scene.render.resolution_percentage=100
cam_data=bpy.data.cameras.new('Mouth test camera'); cam=bpy.data.objects.new('Mouth test camera',cam_data); scene.collection.objects.link(cam)
cam_data.type='ORTHO';cam_data.ortho_scale=.22;scene.camera=cam
tests = {
    'closed': {},
    'partial': {'jawOpen':.15,'lipSeparation':.4},
    'wide': {'jawOpen':.565,'lipSeparation':.435,'mouthSmileLeft':1,'mouthSmileRight':1},
    'wide_neutral': {'jawOpen':.565,'lipSeparation':.435},
    'tongue_manual': {'jawOpen':.565,'lipSeparation':.435,'tongueExtend':.8},
    'tongue_closed': {'tongueExtend':.8},
    'tongue_partial': {'jawOpen':.15,'lipSeparation':.4,'tongueExtend':.8},
    'tongue_smile': {'jawOpen':.565,'lipSeparation':.435,'mouthSmileLeft':1,'mouthSmileRight':1,'tongueExtend':.8},
    'wide_angle': {'jawOpen':.565,'lipSeparation':.435},
    'wide_angle_left': {'jawOpen':.565,'lipSeparation':.435},
    'jaw_only': {'jawOpen':1},
    'lip_only': {'lipSeparation':1},
}
for label,values in tests.items():
    for key in face.data.shape_keys.key_blocks:
        if key.name!='Basis': key.value=values.get(key.name,0)
    tongue['Tongue extend']=values.get('tongueExtend',0)
    tongue.update_tag()
    bpy.context.view_layer.update()
    cam.location=(.9 if label=='wide_angle' else (-.9 if label=='wide_angle_left' else 0),-3,1.59)
    cam.rotation_euler=(Vector((0,0,1.59))-cam.location).to_track_quat('-Z','Y').to_euler()
    scene.render.filepath=str((args.output_dir/(label+'.png')).resolve())
    bpy.ops.render.render(write_still=True)
for key in face.data.shape_keys.key_blocks:
    if key.name!='Basis':key.value=0
tongue['Tongue extend']=0
tongue.update_tag()
bpy.context.view_layer.update()
arm.data.pose_position='POSE'
bpy.data.objects.remove(cam,do_unlink=True)
bpy.ops.wm.save_as_mainfile(filepath=str((args.output_dir/'maria_facekey_v6.blend').resolve()))
