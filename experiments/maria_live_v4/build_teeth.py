"""Build Maria's experimental facial morphs; run with Blender:
blender -b --python build.py -- --source /path/to/maria.gltf --output-dir /path/to/output
"""
import argparse
import copy
import json
import math
import struct
import sys
from pathlib import Path
from urllib.parse import unquote

import bpy
from mathutils import Vector

parser = argparse.ArgumentParser()
parser.add_argument('--source', required=True, type=Path)
parser.add_argument('--output-dir', required=True, type=Path)
parser.add_argument('--mouth-placeholder', action='store_true',
                    help='Add an experimental jawOpen control and stylized, toothless mouth insert')
args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
source, output = args.source.resolve(), args.output_dir.resolve()
output.mkdir(parents=True, exist_ok=True)
blend_path = output/'maria_facekey_experimental.blend'
glb_path = output/'maria_facekey_experimental.glb'
if blend_path.exists() or glb_path.exists():
    raise FileExistsError('Choose a new output directory; existing rig assets are not overwritten')
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=str(source))
obj = bpy.data.objects['Maria_J_J_Ong']
arm = bpy.data.objects['Armature']

# Restrict deformations to the connected face surface; hair, eyes, and clothing
# are separate components of the imported mesh. This topology is Maria-specific.
neighbors = [set() for _ in obj.data.vertices]
for poly in obj.data.polygons:
    ids = list(poly.vertices)
    for a, b in zip(ids, ids[1:] + ids[:1]):
        neighbors[a].add(b)
        neighbors[b].add(a)
def component(seed):
    result = {seed}
    pending = [seed]
    while pending:
        for b in neighbors[pending.pop()]:
            if b not in result:
                result.add(b)
                pending.append(b)
    return result

face = component(5553)
if len(face) != 824:
    raise ValueError('Unexpected face topology: this script expects the supplied Maria mesh')
eyes = {1: component(85), -1: component(69)}
for side, eye in eyes.items():
    if len(eye) != 16 or any((obj.matrix_world @ obj.data.vertices[i].co).x * side < 0 for i in eye):
        raise ValueError('Unexpected eye topology: this script expects the supplied Maria mesh')

obj.shape_key_add(name='Basis', from_mix=False)
inverse = obj.matrix_world.to_3x3().inverted()
def smooth(a, b, x):
    t = max(0.0, min(1.0, (x-a)/(b-a)))
    return t*t*(3-2*t)

for name, side, kind in [('mouthSmileLeft',1,'smile'),('mouthSmileRight',-1,'smile'),('mouthFrownLeft',1,'frown'),('mouthFrownRight',-1,'frown')]:
    # Blender 5.3 initializes new keys at 1. Copy the basis and zero each key
    # explicitly so a new shape never includes another control's deformation.
    key = obj.shape_key_add(name=name, from_mix=False)
    key.value = 0
    for i in face:
        v = obj.data.vertices[i]
        x, y, z = obj.matrix_world @ v.co
        front = 1-smooth(-.055, -.03, y)
        weight = front*math.exp(-((x-side*.020)/.016)**2 - ((z-1.565)/.012)**2)
        delta = Vector((side*(.0030 if kind=='smile' else .0017)*weight, 0,
                        (.0060 if kind=='smile' else -.0025)*weight))
        key.data[i].co = v.co + inverse @ delta

# These controls are visually tuned for the supplied low-poly character, not
# anatomical eyelid rotation. The upper lid descends and the lower lid rises;
# each separate flat eye component collapses into the seam at full closure.
# Small eye translations provide approximate gaze and are intentionally modest.
for side, label in [(1, 'Left'), (-1, 'Right')]:
    key = obj.shape_key_add(name='eyeBlink'+label, from_mix=False)
    key.value = 0
    for i in face:
        v = obj.data.vertices[i]
        p = obj.matrix_world @ v.co
        x = side*p.x
        horizontal = smooth(.011,.019,x)*(1-smooth(.044,.054,x))
        front = 1-smooth(-.074,-.064,p.y)
        upper = smooth(1.625,1.63,p.z)*(1-smooth(1.632,1.645,p.z))
        lower = smooth(1.617,1.623,p.z)*(1-smooth(1.625,1.628,p.z))
        weight = horizontal*front
        delta = Vector((0, -.0015*weight*upper, weight*(-.0064*upper+.0018*lower)))
        key.data[i].co = v.co + inverse @ delta
    for i in eyes[side]:
        v = obj.data.vertices[i]
        p = obj.matrix_world @ v.co
        key.data[i].co = v.co + inverse @ Vector((0,0,(1.6268-p.z)*.96))
    for direction, delta in [('In',(-side*.0022,0,0)), ('Out',(side*.0022,0,0)),
                             ('Up',(0,0,.0018)), ('Down',(0,0,-.0018))]:
        key = obj.shape_key_add(name='eyeLook'+direction+label, from_mix=False)
        key.value = 0
        for i in eyes[side]:
            v = obj.data.vertices[i]
            key.data[i].co = v.co + inverse @ Vector(delta)

# Brow motion is an approximate movement of the existing textured surface.
# Hair masks parts of the brows; these are artistic controls, not anatomy.
brow_specs = [('browInnerUp', 0, .014, .0035),
              ('browDownLeft', 1, .025, -.0030),
              ('browDownRight', -1, .025, -.0030),
              ('browOuterUpLeft', 1, .036, .0035),
              ('browOuterUpRight', -1, .036, .0035)]
for name, side, center, displacement in brow_specs:
    key = obj.shape_key_add(name=name, from_mix=False)
    key.value = 0
    for i in face:
        v = obj.data.vertices[i]
        x, y, z = obj.matrix_world @ v.co
        horizontal = abs(x) if side == 0 else x*side
        front = 1-smooth(-.055, -.03, y)
        weight = front*math.exp(-((horizontal-center)/.014)**2-((z-1.649)/.011)**2)
        key.data[i].co = v.co + inverse @ Vector((0, 0, displacement*weight))

if args.mouth_placeholder:
    # Maria's original mouth surface is sealed. This is a visually motivated
    # screen-space opening and generic tooth-colored surface, not an anatomical
    # reconstruction or a claim about the reference person's hidden anatomy.
    key = obj.shape_key_add(name='jawOpen', from_mix=False)
    key.value = 0
    for i in face:
        v = obj.data.vertices[i]
        x, y, z = obj.matrix_world @ v.co
        lower = 1-smooth(1.56435,1.5651,z)
        front = 1-smooth(-.048,.015,y)
        lip_side = 1-smooth(.014,.021,abs(x))
        jaw_side = 1-smooth(.045,.07,abs(x))
        transition = smooth(1.553,1.56,z)
        side = lip_side*transition+jaw_side*(1-transition)
        key.data[i].co = v.co + inverse @ Vector((0,0,-.0125*lower*front*side))

    # The insert starts nearly collapsed at the seam, then opens in front of
    # the sealed face surface. A tiny base height keeps normals well-defined
    # across glTF export. Its head weight matches source mouth vertices.
    mesh = bpy.data.meshes.new('FaceKey mouth opening')
    segments = 40
    vertices, polygons = [], []
    for i in range(segments+1):
        t = i/segments*2-1
        x = .019*t
        y = -.0997+.015*t*t
        z = 1.56425+.00125*smooth(0,.006,abs(x))
        falloff = math.sqrt(max(0,1-t*t))
        for offset in (.00001*falloff, -.00001*falloff):
            vertices.append(obj.matrix_world.inverted() @ Vector((x,y,z+offset)))
    for i in range(segments):
        polygons.append((i*2,i*2+1,i*2+3,i*2+2))
    # Generic, upper-tooth-colored surface. It is nearly collapsed at rest and
    # expands with the mouth; it is deliberately not a detailed dental model.
    tooth_start = len(vertices)
    tooth_segments = 28
    for i in range(tooth_segments+1):
        t = i/tooth_segments*2-1
        x = .014*t
        y = -.1000+.015*(x/.019)**2
        z = 1.56390+.00125*smooth(0,.006,abs(x))
        falloff = math.sqrt(max(0,1-t*t))
        for offset in (.00001*falloff, -.00001*falloff):
            vertices.append(obj.matrix_world.inverted() @ Vector((x,y,z+offset)))
    for i in range(tooth_segments):
        start = tooth_start+i*2
        polygons.append((start,start+1,start+3,start+2))
    mesh.from_pydata(vertices, [], polygons)
    mesh.update()
    for polygon in mesh.polygons:
        polygon.use_smooth = True
    patch = bpy.data.objects.new('FaceKey mouth opening', mesh)
    bpy.context.collection.objects.link(patch)
    patch.parent = arm
    patch.matrix_world = obj.matrix_world.copy()
    group = patch.vertex_groups.new(name='mixamorig:Head')
    group.add(list(range(len(mesh.vertices))), 1, 'REPLACE')
    modifier = patch.modifiers.new('Armature','ARMATURE')
    modifier.object = arm
    material = bpy.data.materials.new('FaceKey stylized mouth opening')
    material.diffuse_color = (.035,.003,.006,1)
    material.use_nodes = True
    material.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = material.diffuse_color
    material.node_tree.nodes['Principled BSDF'].inputs['Roughness'].default_value = 1
    mesh.materials.append(material)
    teeth_material = bpy.data.materials.new('FaceKey stylized upper tooth surface')
    teeth_material.diffuse_color = (.75,.70,.65,1)
    teeth_material.use_nodes = True
    teeth_material.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = teeth_material.diffuse_color
    teeth_material.node_tree.nodes['Principled BSDF'].inputs['Roughness'].default_value = 1
    mesh.materials.append(teeth_material)
    for polygon in list(mesh.polygons)[segments:]:
        polygon.material_index = 1
    patch.shape_key_add(name='Basis', from_mix=False)
    # glTF primitives in one mesh must share the target names and ordering.
    for control in obj.data.shape_keys.key_blocks:
        name = control.name
        if name == 'Basis':
            continue
        target = patch.shape_key_add(name=name, from_mix=False)
        target.value = 0
        if name == 'jawOpen':
            for i in range(segments+1):
                t = i/segments*2-1
                falloff = math.sqrt(max(0,1-t*t))
                for j, dz in [(0,.0006*falloff),(1,-.0123*falloff)]:
                    v = mesh.vertices[i*2+j]
                    target.data[i*2+j].co = v.co + inverse @ Vector((0,0,dz))
            for i in range(tooth_segments+1):
                t = i/tooth_segments*2-1
                falloff = math.sqrt(max(0,1-t*t))
                for j, dz in [(0,.00030*falloff),(1,-.0050*falloff)]:
                    index = tooth_start+i*2+j
                    v = mesh.vertices[index]
                    target.data[index].co = v.co + inverse @ Vector((0,0,dz))
        elif name in ('mouthSmileLeft','mouthSmileRight','mouthFrownLeft','mouthFrownRight'):
            side = 1 if name.endswith('Left') else -1
            dz = .0060 if 'Smile' in name else -.0025
            for i,v in enumerate(mesh.vertices):
                x, _, z = patch.matrix_world @ v.co
                weight = math.exp(-((x-side*.020)/.016)**2-((z-1.565)/.012)**2)
                dx = .0030 if 'Smile' in name else .0017
                # The stylized upper tooth surface moves less than lip corners;
                # otherwise it folds into an implausible, sharply pointed V.
                follow = .25 if i >= tooth_start else 1.0
                target.data[i].co = v.co + inverse @ Vector((side*dx*weight*follow,0,dz*weight*follow))

# The importer supplies a hidden helper mesh for bone visualization; leave its
# visibility unchanged. Preserve the imported actions and packed texture images.
arm.data.pose_position = 'POSE'
bpy.ops.file.pack_all()
bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
bpy.ops.export_scene.gltf(filepath=str(glb_path), export_format='GLB', export_animations=True, export_animation_mode='ACTIONS')

# Transfer the generated morph accessors into the original glTF document.
# This retains the original mesh, tangent data, skin, materials and every
# animation byte and timestamp rather than using Blender's resampled actions.
original = json.loads(source.read_text(encoding='utf-8'))
if len(original['buffers']) != 1 or original['buffers'][0]['uri'].startswith('data:'):
    raise ValueError('Expected Maria glTF with one external binary buffer')
binary = bytearray((source.parent / unquote(original['buffers'][0]['uri'])).read_bytes())
raw = glb_path.read_bytes()
magic, version, _ = struct.unpack_from('<4sII', raw, 0)
json_len, json_tag = struct.unpack_from('<I4s', raw, 12)
if (magic, version, json_tag) != (b'glTF', 2, b'JSON'):
    raise ValueError('Unexpected exported GLB format')
generated = json.loads(raw[20:20+json_len])
bin_start = 20 + json_len
bin_len, bin_tag = struct.unpack_from('<I4s', raw, bin_start)
if bin_tag != b'BIN\0':
    raise ValueError('Expected a binary GLB chunk')
generated_bin = raw[bin_start+8:bin_start+8+bin_len]
if len(original['meshes']) != 1 or len(generated['meshes']) != (2 if args.mouth_placeholder else 1):
    raise ValueError('Unexpected source or generated mesh count')
source_primitive = original['meshes'][0]['primitives'][0]
generated_mesh = next((m for m in generated['meshes'] if m.get('name') == obj.data.name), None)
if generated_mesh is None:
    raise ValueError('Could not locate generated Maria mesh')
generated_primitive = generated_mesh['primitives'][0]
if original['accessors'][source_primitive['attributes']['POSITION']]['count'] != generated['accessors'][generated_primitive['attributes']['POSITION']]['count']:
    raise ValueError('Morph vertex count does not match source')

# Check that Blender kept the source vertex order before transferring deltas.
# Exact UVs and triangle indices plus near-identical positions are required.
def accessor_bytes(doc, blob, index):
    a = doc['accessors'][index]
    if 'sparse' in a or 'bufferView' not in a:
        raise ValueError('Unexpected sparse/interleaved base accessor')
    view = doc['bufferViews'][a['bufferView']]
    component_sizes = {5121:1, 5123:2, 5125:4, 5126:4}
    widths = {'SCALAR':1, 'VEC2':2, 'VEC3':3, 'VEC4':4}
    size = component_sizes[a['componentType']]*widths[a['type']]
    if view.get('byteStride',size) != size:
        raise ValueError('Unexpected interleaved base accessor')
    start = view.get('byteOffset',0)+a.get('byteOffset',0)
    return a, bytes(blob[start:start+a['count']*size])

for attribute in ('TEXCOORD_0','indices'):
    i = source_primitive['indices'] if attribute == 'indices' else source_primitive['attributes'][attribute]
    j = generated_primitive['indices'] if attribute == 'indices' else generated_primitive['attributes'][attribute]
    a, left = accessor_bytes(original,binary,i)
    b, right = accessor_bytes(generated,generated_bin,j)
    if any(a[k] != b[k] for k in ('componentType','count','type')) or left != right:
        raise ValueError('Source/export topology mismatch for '+attribute)
a, left = accessor_bytes(original,binary,source_primitive['attributes']['POSITION'])
b, right = accessor_bytes(generated,generated_bin,generated_primitive['attributes']['POSITION'])
if any(a[k] != b[k] for k in ('componentType','count','type')) or a['componentType'] != 5126 or a['type'] != 'VEC3':
    raise ValueError('Unexpected source/export positions')
if any(abs(x[0]-y[0]) > 1e-5 for x,y in zip(struct.iter_unpack('<f',left),struct.iter_unpack('<f',right))):
    raise ValueError('Source/export vertex positions differ')

def append_bytes(data):
    while len(binary) % 4:
        binary.append(0)
    start = len(binary)
    binary.extend(data)
    return start

# Preserve source textures exactly while embedding them in the portable GLB.
for image in original['images']:
    uri = image.pop('uri')
    path = source.parent / unquote(uri)
    if path.suffix.lower() != '.png':
        raise ValueError('Expected PNG textures in the supplied Maria asset')
    blob = path.read_bytes()
    view = len(original['bufferViews'])
    original['bufferViews'].append({'buffer':0,'byteOffset':append_bytes(blob),'byteLength':len(blob)})
    image.update({'bufferView':view,'mimeType':'image/png'})

view_map = {}
def transfer_view(index):
    if index not in view_map:
        old = generated['bufferViews'][index]
        data = generated_bin[old.get('byteOffset',0):old.get('byteOffset',0)+old['byteLength']]
        new = copy.deepcopy(old)
        new['buffer'] = 0
        new['byteOffset'] = append_bytes(data)
        view_map[index] = len(original['bufferViews'])
        original['bufferViews'].append(new)
    return view_map[index]

def transfer_accessor(index):
    accessor = copy.deepcopy(generated['accessors'][index])
    if 'bufferView' in accessor:
        accessor['bufferView'] = transfer_view(accessor['bufferView'])
    if 'sparse' in accessor:
        accessor['sparse']['indices']['bufferView'] = transfer_view(accessor['sparse']['indices']['bufferView'])
        accessor['sparse']['values']['bufferView'] = transfer_view(accessor['sparse']['values']['bufferView'])
    index = len(original['accessors'])
    original['accessors'].append(accessor)
    return index

source_primitive['targets'] = [{name: transfer_accessor(index) for name,index in target.items()} for target in generated_primitive['targets']]
original['meshes'][0]['weights'] = [0.0]*len(source_primitive['targets'])
original['meshes'][0].setdefault('extras',{})['targetNames'] = generated_mesh['extras']['targetNames']
if args.mouth_placeholder:
    patch_mesh = next((m for m in generated['meshes'] if m.get('name') == mesh.name), None)
    if patch_mesh is None or patch_mesh.get('extras',{}).get('targetNames') != generated_mesh['extras']['targetNames']:
        raise ValueError('Generated mouth insert targets do not match Maria')
    # The insert's head weights are all (1,0,0,0). Generated skin joint indices
    # are relative to Blender's joint order; remap to the source skin order.
    candidates = [n for n in original['nodes'] if n.get('mesh') == 0 and 'skin' in n]
    if len(candidates) != 1:
        raise ValueError('Expected one skinned Maria node')
    skin = original['skins'][candidates[0]['skin']]
    head = [i for i,node in enumerate(skin['joints']) if original['nodes'][node].get('name') == 'mixamorig:Head']
    if len(head) != 1 or head[0] > 255:
        raise ValueError('Expected the source Head bone in the first 256 joints')
    for patch_source in patch_mesh['primitives']:
        if len(patch_source['targets']) != len(source_primitive['targets']):
            raise ValueError('Generated mouth insert target count does not match Maria')
        weight_info, weight_data = accessor_bytes(generated, generated_bin, patch_source['attributes']['WEIGHTS_0'])
        if weight_info['type'] != 'VEC4' or weight_info['componentType'] != 5126 or any(
                abs(a-1)>1e-6 or any(abs(x)>1e-6 for x in (b,c,d))
                for a,b,c,d in struct.iter_unpack('<4f',weight_data)):
            raise ValueError('Unexpected mouth insert skin weights')
        count = generated['accessors'][patch_source['attributes']['POSITION']]['count']
        if count != weight_info['count']:
            raise ValueError('Unexpected mouth insert vertex count')
        joint_data = bytes([head[0],0,0,0])*count
        view = len(original['bufferViews'])
        original['bufferViews'].append({'buffer':0,'byteOffset':append_bytes(joint_data),
                                        'byteLength':len(joint_data),'target':34962})
        joints = len(original['accessors'])
        original['accessors'].append({'bufferView':view,'componentType':5121,'count':count,'type':'VEC4'})
        material = copy.deepcopy(generated['materials'][patch_source['material']])
        material['doubleSided'] = True
        if 'Texture' in json.dumps(material):
            raise ValueError('The mouth insert material must not reference generated textures')
        material_index = len(original['materials'])
        original['materials'].append(material)
        new_primitive = {k: copy.deepcopy(v) for k,v in patch_source.items()
                         if k not in ('attributes','indices','targets','material')}
        new_primitive['attributes'] = {name: (joints if name == 'JOINTS_0' else transfer_accessor(index))
                                       for name,index in patch_source['attributes'].items()}
        new_primitive['indices'] = transfer_accessor(patch_source['indices'])
        new_primitive['targets'] = [{name:transfer_accessor(index) for name,index in target.items()}
                                    for target in patch_source['targets']]
        new_primitive['material'] = material_index
        original['meshes'][0]['primitives'].append(new_primitive)
original['buffers'] = [{'byteLength':len(binary)}]
while len(binary) % 4:
    binary.append(0)
encoded = json.dumps(original, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
encoded += b' ' * (-len(encoded) % 4)
length = 12 + 8 + len(encoded) + 8 + len(binary)
glb_path.write_bytes(struct.pack('<4sII', b'glTF', 2, length) + struct.pack('<I4s', len(encoded), b'JSON') + encoded + struct.pack('<I4s', len(binary), b'BIN\0') + binary)
print('Saved', blend_path, 'and', glb_path)
