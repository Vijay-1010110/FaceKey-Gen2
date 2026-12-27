"""Create a small original stylized face with portable FaceKey morph targets.

The geometry is an artistic procedural construction, not an anatomical model.
All animated parts use mesh shape keys and are weighted to a single head bone.
Run in Blender in background mode; no camera, downloads, or external assets.
"""
from __future__ import annotations

import math
from pathlib import Path
import bpy
from mathutils import Vector

OUT = Path(__file__).resolve().parent
OUT.mkdir(parents=True, exist_ok=True)
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=False)


def material(name, color, roughness=0.66):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get('Principled BSDF')
    bsdf.inputs['Base Color'].default_value = (*color, 1)
    bsdf.inputs['Roughness'].default_value = roughness
    return mat


skin = material('Warm porcelain', (0.64, .34, .24))
skin_light = material('Cheek blush', (.71, .28, .26))
lip = material('Lip', (.45, .12, .14))
mouth_mat = material('Inside mouth', (.035, .006, .012))
tooth_mat = material('Teeth', (.89, .84, .75))
tongue_mat = material('Tongue', (.64, .16, .22))
hair_mat = material('Hair and eyebrows', (.075, .035, .024))
white = material('Eye white', (.94, .90, .84))
outline = material('Eye outline', (.09, .036, .034))
iris_mat = material('Iris', (.075, .23, .27))
pupil_mat = material('Pupil', (.015, .023, .024))
glint_mat = material('Eye glint', (.98, .99, .97))

# The bone's head is also the center used by the live preview framing.
bpy.ops.object.armature_add(enter_editmode=True, location=(0, 0, 0))
rig = bpy.context.object
rig.name = 'FaceKey Head Rig'
bone = rig.data.edit_bones[0]
bone.name = 'Head'
bone.head = (0, 0, 1.5)
bone.tail = (0, 0, 2.0)
bpy.ops.object.mode_set(mode='OBJECT')


def bind(obj):
    group = obj.vertex_groups.new(name='Head')
    group.add(list(range(len(obj.data.vertices))), 1.0, 'REPLACE')
    mod = obj.modifiers.new('Head skin', 'ARMATURE')
    mod.object = rig
    obj.parent = rig


def mesh(name, verts, faces, mat, shape_funcs=None):
    data = bpy.data.meshes.new(name + ' mesh')
    data.from_pydata(verts, [], faces)
    data.update()
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(mat)
    for p in data.polygons:
        p.use_smooth = True
    if shape_funcs:
        obj.shape_key_add(name='Basis')
        for key_name, func in shape_funcs.items():
            key = obj.shape_key_add(name=key_name)
            for i, co in enumerate(verts):
                key.data[i].co = func(i, co)
    bind(obj)
    return obj


def sphere(name, loc, scale, mat, shape_funcs=None):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=40, ring_count=24, location=loc)
    obj = bpy.context.object
    obj.name = name
    obj.scale = scale
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    obj.data.materials.append(mat)
    for p in obj.data.polygons:
        p.use_smooth = True
    if shape_funcs:
        obj.shape_key_add(name='Basis')
        for name_, fn in shape_funcs.items():
            k = obj.shape_key_add(name=name_)
            for i, vert in enumerate(obj.data.vertices):
                k.data[i].co = fn(i, vert.co)
    bind(obj)
    return obj


def disk(name, cx, cy, cz, rx, rz, mat, funcs=None, segments=48):
    verts = [(cx, cy, cz)] + [(cx + rx * math.cos(2*math.pi*i/segments), cy,
                               cz + rz * math.sin(2*math.pi*i/segments)) for i in range(segments)]
    faces = [(0, i+1, (i+1)%segments+1) for i in range(segments)]
    return mesh(name, verts, faces, mat, funcs)


# Head, ears, nose and a simple swept cap. All are independent sculptable parts.
def lower_jaw(i, co):
    # This is an artistic chin movement, not a measurement of jaw rotation.
    weight = max(0., min(1., (1.30-co[2])/.45))
    return (co[0], co[1], co[2]-.10*weight)
sphere('Head', (0, 0, 1.5), (.70, .36, .91), skin, {'jawOpen':lower_jaw})
for side in (-1, 1):
    sphere('Ear ' + str(side), (side*.69, -.01, 1.51), (.15, .18, .24), skin)
sphere('Nose', (0, -.37, 1.40), (.085, .105, .12), skin)
sphere('Hair cap', (0, .035, 2.30), (.65, .36, .24), hair_mat)

# Eyes and irises face -Y. Character left is positive X.
eye_z = 1.73
for sign, side in [(-1, 'Right'), (1, 'Left')]:
    x = sign*.31
    def close_eye(i, co):
        return (co[0], co[1], eye_z + (co[2]-eye_z)*.02)
    disk('Eye outline ' + side, x, -.402, eye_z, .212, .145, outline,
         {'eyeBlink' + side: close_eye})
    disk('Eye white ' + side, x, -.414, eye_z, .195, .127, white,
         {'eyeBlink' + side: close_eye})
    def move(dx=0, dz=0):
        return lambda i, co: (co[0]+dx, co[1], co[2]+dz)
    look = {
        'eyeLookIn' + side: move(-sign*.075, 0),
        'eyeLookOut' + side: move(sign*.075, 0),
        'eyeLookUp' + side: move(0, .045),
        'eyeLookDown' + side: move(0, -.045),
    }
    disk('Iris ' + side, x, -.432, eye_z, .080, .099, iris_mat, look)
    disk('Pupil ' + side, x, -.443, eye_z, .040, .057, pupil_mat, look)
    disk('Eye highlight ' + side, x-.018, -.452, eye_z+.030, .014, .018, glint_mat, look, 24)

    # Elliptical surface grows from the upper eyelid to cover the eye. The
    # patch is tessellated in latitude so a full blink covers its rounded ends.
    rows, cols = 16, 24
    def lid_verts(blink):
        result = []
        for r in range(rows+1):
            t = .99 - (1.98*blink + .04) * r / rows
            t = max(-.99, min(.99, t))
            width = .203 * math.sqrt(max(0., 1-t*t))
            for c in range(cols+1):
                xx = x + width * (2*c/cols - 1)
                result.append((xx, -.475, eye_z + .145*t))
        return result
    lv = lid_verts(0)
    closed = lid_verts(1)
    faces = []
    for r in range(rows):
        for c in range(cols):
            a = r*(cols+1)+c
            faces.append((a+cols+1, a+cols+2, a+1, a))
    mesh('Upper eyelid ' + side, lv, faces, skin,
         {'eyeBlink' + side: lambda i, co, target=closed: target[i]})

    # A thin visible crease is moved down as the lid closes.
    def lash_verts(z):
        return [(x-.17, -.480, z), (x+.17, -.480, z),
                (x+.17, -.480, z+.012), (x-.17, -.480, z+.012)]
    lash = lash_verts(eye_z+.116)
    lash_closed = lash_verts(eye_z-.125)
    mesh('Eyelash ' + side, lash, [(0, 1, 2, 3)], outline,
         {'eyeBlink' + side: lambda i, co, target=lash_closed: target[i]})

    # Softly arched brow with separate down/outer-up and shared inner-up.
    brow_verts = []
    for i in range(17):
        u = i/16
        bx = x + (u-.5)*.38
        arc = .035*math.sin(math.pi*u)
        for dz in (-.018, .018):
            brow_verts.append((bx, -.35, 1.99+arc+dz))
    brow_faces = [(2*i+2,2*i+3,2*i+1,2*i) for i in range(16)]
    def brow(delta, weight='all'):
        def fn(i, co):
            u = (i//2)/16
            is_outer = u if sign > 0 else 1-u
            weight_ = (1-is_outer) if weight == 'inner' else is_outer if weight == 'outer' else 1
            return (co[0], co[1], co[2]+delta*weight_)
        return fn
    mesh('Eyebrow ' + side, brow_verts, brow_faces, hair_mat,
         {'browInnerUp':brow(.10,'inner'), 'browDown'+side:brow(-.10),
          'browOuterUp'+side:brow(.10,'outer')})

# Flat front mouth surfaces with independent vertical gap and expressive corners.
MOUTH_Z = 1.07
def mouth_point(theta, radius, jaw=0, gap=0, smile_l=0, smile_r=0, frown_l=0, frown_r=0):
    u = math.cos(theta)
    v = math.sin(theta)
    x = .36 * radius * u
    half_h = .016 + .15*jaw + .15*gap
    side = max(0., u) if u >= 0 else max(0., -u)
    corner = ((smile_l-frown_l)*max(0., u)**2 + (smile_r-frown_r)*max(0., -u)**2)*.095
    z = MOUTH_Z + radius*v*half_h + corner*radius
    return x, z

mouth_keys = ('jawOpen','lipSeparation','mouthSmileLeft','mouthSmileRight',
              'mouthFrownLeft','mouthFrownRight')
def mouth_mod(name):
    return {'jawOpen':{'jaw':1}, 'lipSeparation':{'gap':1},
            'mouthSmileLeft':{'smile_l':1}, 'mouthSmileRight':{'smile_r':1},
            'mouthFrownLeft':{'frown_l':1}, 'mouthFrownRight':{'frown_r':1}}[name]

N = 64
def mouth_verts(inner, outer, y, **kw):
    result = []
    for i in range(N):
        theta = 2*math.pi*i/N
        for rad in (inner, outer):
            x,z=mouth_point(theta, rad, **kw)
            result.append((x, y, z))
    return result
ring_faces = [(2*i+1,2*((i+1)%N)+1,2*((i+1)%N),2*i) for i in range(N)]
for name, inner, outer, y, mat in [('Lip border', .93, 1.18, -.425, lip),
                                    ('Mouth cavity', 0, .94, -.437, mouth_mat)]:
    base=mouth_verts(inner,outer,y)
    keys={k:(lambda i, co, target=mouth_verts(inner,outer,y,**mouth_mod(k)): target[i]) for k in mouth_keys}
    mesh(name, base, ring_faces, mat, keys)

# Thin bands grow with the mouth aperture, so they do not show as floating
# geometry when closed. Their surfaces are intentionally shallow and stylized.
def band_verts(top, jaw=0, gap=0, smile_l=0, smile_r=0, frown_l=0, frown_r=0):
    half_h=.016+.15*jaw+.15*gap
    result=[]
    for i in range(8):
        for u in (-.96+i*.24+.012, -.96+(i+1)*.24-.012):
            corner=((smile_l-frown_l)*max(0.,u)**2+(smile_r-frown_r)*max(0.,-u)**2)*.048
            center=MOUTH_Z + (0.61 if top else -0.64)*half_h + corner
            thickness=.14*(.15*jaw+.15*gap)
            for s in (-1,1):
                result.append((.245*u, -.451, center+s*thickness))
    return result
band_faces=[(4*i+2,4*i+3,4*i+1,4*i) for i in range(8)]
for top,label in [(True,'Upper teeth'), (False,'Lower teeth')]:
    base=band_verts(top)
    keys={k:(lambda i, co, target=band_verts(top,**mouth_mod(k)): target[i]) for k in mouth_keys}
    mesh(label,base,band_faces,tooth_mat,keys)

# A small tongue follows the aperture and sits behind the lower tooth row.
def tongue_verts(jaw=0, gap=0, smile_l=0, smile_r=0, frown_l=0, frown_r=0):
    half_h=.016+.15*jaw+.15*gap
    z = MOUTH_Z-.24*half_h
    height = .0004+.23*(.15*jaw+.15*gap)
    return [(0., -.446, z)] + [(.16*math.cos(2*math.pi*i/48), -.446,
             z+height*math.sin(2*math.pi*i/48)) for i in range(48)]
tv=tongue_verts()
keys={k:(lambda i,co,target=tongue_verts(**mouth_mod(k)):target[i]) for k in mouth_keys}
mesh('Tongue', tv, [(0,i+1,(i+1)%48+1) for i in range(48)], tongue_mat, keys)

scene=bpy.context.scene
scene['facekey_view_distance']=2.3
scene.render.engine='BLENDER_WORKBENCH'
scene.display.shading.light='STUDIO'
scene.display.shading.color_type='MATERIAL'
scene.render.resolution_x=800
scene.render.resolution_y=800
scene.render.resolution_percentage=100
scene.world.color=(.18,.18,.18)

# Preview camera and lights are excluded from glTF to keep the asset portable.
def look_at(obj, target):
    obj.rotation_euler=(Vector(target)-obj.location).to_track_quat('-Z','Y').to_euler()
bpy.ops.object.camera_add(location=(0,-5.5,1.5))
camera=bpy.context.object
camera.name='Preview Camera'
camera.data.type='ORTHO'
camera.data.ortho_scale=2.5
look_at(camera,(0,0,1.5))
scene.camera=camera
for name,loc,power,size in [('Key',(-2,-4,4),550,4), ('Fill',(2,-3,2),260,3)]:
    bpy.ops.object.light_add(type='AREA',location=loc)
    light=bpy.context.object
    light.name=name
    light.data.energy=power
    light.data.shape='DISK'
    light.data.size=size
    look_at(light,(0,0,1.5))

bpy.ops.wm.save_as_mainfile(filepath=str(OUT/'facekey_original.blend'))
bpy.ops.object.select_all(action='DESELECT')
rig.select_set(True)
for obj in bpy.data.objects:
    if obj.type=='MESH':obj.select_set(True)
bpy.context.view_layer.objects.active=rig
bpy.ops.export_scene.gltf(filepath=str(OUT/'facekey_original.glb'), export_format='GLB',
                          use_selection=True, export_morph=True, export_skins=True)

# Offline expression previews, resetting all shape weights between poses.
def pose(values):
    for obj in bpy.data.objects:
        if obj.type=='MESH' and obj.data.shape_keys:
            for k in obj.data.shape_keys.key_blocks:
                if k.name!='Basis':k.value=values.get(k.name,0)
    bpy.context.view_layer.update()

for name,values in [('neutral',{}), ('open',{'jawOpen':.8,'lipSeparation':.15}),
                    ('smile',{'mouthSmileLeft':1,'mouthSmileRight':1,'lipSeparation':.3}),
                    ('blink',{'eyeBlinkLeft':1,'eyeBlinkRight':1}),
                    ('frown',{'mouthFrownLeft':1,'mouthFrownRight':1,'browDownLeft':.7,'browDownRight':.7})]:
    pose(values)
    scene.render.filepath=str(OUT/(name+'.png'))
    bpy.ops.render.render(write_still=True)
print('Original face written to',OUT)
