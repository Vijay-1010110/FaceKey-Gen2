"""Merge v6 inserts into the source-preserving v5 GLB.

The existing v5 binary, skin, attributes, clips, timestamps and embedded
textures remain untouched. Generated insert accessors are copied into the
same skinned mesh, and their head joint index is remapped to the source skin.
"""
import argparse
import copy
import json
import struct
from pathlib import Path


def read_glb(path):
    raw = path.read_bytes()
    magic,version,length=struct.unpack_from('<4sII',raw,0)
    n,tag=struct.unpack_from('<I4s',raw,12)
    if (magic,version,length,tag)!=(b'glTF',2,len(raw),b'JSON'):
        raise ValueError(f'Invalid GLB header: {path}')
    doc=json.loads(raw[20:20+n]); start=20+n
    size,tag=struct.unpack_from('<I4s',raw,start)
    if tag!=b'BIN\0':raise ValueError('Missing binary chunk')
    return doc,bytearray(raw[start+8:start+8+size])


parser=argparse.ArgumentParser()
parser.add_argument('--base',type=Path,required=True)
parser.add_argument('--generated',type=Path,required=True)
parser.add_argument('--output',type=Path,required=True)
args=parser.parse_args()
base,binary=read_glb(args.base)
generated,source_binary=read_glb(args.generated)
if len(base['meshes'])!=1 or len(base['buffers'])!=1:
    raise ValueError('Unexpected v5 document structure')
mesh=base['meshes'][0]
names=mesh['extras']['targetNames']
if 'tongueExtend' in names:raise ValueError('Base already contains tongueExtend')

def append(data):
    while len(binary)%4:binary.append(0)
    offset=len(binary);binary.extend(data);return offset

viewmap={}
def transfer_view(index):
    if index not in viewmap:
        old=generated['bufferViews'][index]
        if old.get('buffer',0)!=0:raise ValueError('Unexpected external buffer')
        begin=old.get('byteOffset',0);end=begin+old['byteLength']
        new=copy.deepcopy(old);new['buffer']=0;new['byteOffset']=append(source_binary[begin:end])
        viewmap[index]=len(base['bufferViews']);base['bufferViews'].append(new)
    return viewmap[index]

def transfer_accessor(index):
    a=copy.deepcopy(generated['accessors'][index])
    if 'bufferView' in a:a['bufferView']=transfer_view(a['bufferView'])
    if 'sparse' in a:
        for field in ('indices','values'):
            a['sparse'][field]['bufferView']=transfer_view(a['sparse'][field]['bufferView'])
    result=len(base['accessors']);base['accessors'].append(a);return result

def zero_morph(count):
    # An accessor without a bufferView is initialized to zero by glTF 2.0.
    result=len(base['accessors'])
    base['accessors'].append({'componentType':5126,'count':count,'type':'VEC3',
                              'min':[0,0,0],'max':[0,0,0]})
    return {'POSITION':result}

for primitive in mesh['primitives']:
    count=base['accessors'][primitive['attributes']['POSITION']]['count']
    if len(primitive['targets'])!=len(names):raise ValueError('Unexpected base targets')
    primitive['targets'].append(zero_morph(count))
base['meshes'][0]['weights'].append(0.0)
mesh['extras']['targetNames']=names+['tongueExtend']
nodes=[n for n in base['nodes'] if n.get('mesh')==0 and 'skin' in n]
if len(nodes)!=1:raise ValueError('Expected one skinned source mesh')
skin=base['skins'][nodes[0]['skin']]
head=[i for i,n in enumerate(skin['joints']) if base['nodes'][n].get('name')=='mixamorig:Head']
if len(head)!=1 or head[0]>255:raise ValueError('Could not find source head joint')

for object_name in ('FaceKey upper teeth','FaceKey lower teeth','FaceKey tongue'):
    candidates=[m for m in generated['meshes'] if m.get('name')==object_name]
    if len(candidates)!=1:raise ValueError(f'Missing generated {object_name}')
    item=candidates[0];target_names=item['extras']['targetNames']
    expected=names+(['tongueExtend'] if object_name=='FaceKey tongue' else [])
    if target_names!=expected:raise ValueError(f'Morph order mismatch: {object_name}')
    p=item['primitives'][0]
    weight=generated['accessors'][p['attributes']['WEIGHTS_0']]
    view=generated['bufferViews'][weight['bufferView']]
    if weight['type']!='VEC4' or weight['componentType']!=5126 or view.get('byteStride',16)!=16:
        raise ValueError('Unexpected head weights')
    offset=view.get('byteOffset',0)+weight.get('byteOffset',0)
    data=source_binary[offset:offset+weight['count']*16]
    if any(abs(a-1)>1e-6 or max(abs(b),abs(c),abs(d))>1e-6 for a,b,c,d in struct.iter_unpack('<4f',data)):
        raise ValueError('Unexpected insert skin weights')
    count=generated['accessors'][p['attributes']['POSITION']]['count']
    if count!=weight['count']:raise ValueError('Unexpected insert vertex count')
    joint_bytes=bytes([head[0],0,0,0])*count
    view_index=len(base['bufferViews'])
    base['bufferViews'].append({'buffer':0,'byteOffset':append(joint_bytes),'byteLength':len(joint_bytes),'target':34962})
    joint_index=len(base['accessors'])
    base['accessors'].append({'bufferView':view_index,'componentType':5121,'count':count,'type':'VEC4'})
    material=copy.deepcopy(generated['materials'][p['material']]);material['doubleSided']=True
    if 'texture' in json.dumps(material).lower():raise ValueError('Insert material unexpectedly has textures')
    material_index=len(base['materials']);base['materials'].append(material)
    result={k:copy.deepcopy(v) for k,v in p.items() if k not in ('attributes','indices','targets','material')}
    result['attributes']={key:(joint_index if key=='JOINTS_0' else transfer_accessor(value)) for key,value in p['attributes'].items()}
    result['indices']=transfer_accessor(p['indices'])
    result['targets']=[{key:transfer_accessor(value) for key,value in t.items()} for t in p['targets']]
    if object_name!='FaceKey tongue':result['targets'].append(zero_morph(count))
    result['material']=material_index
    mesh['primitives'].append(result)

base['buffers'][0]['byteLength']=len(binary)
while len(binary)%4:binary.append(0)
encoded=json.dumps(base,separators=(',',':'),ensure_ascii=False).encode('utf-8')
encoded+=b' '*(-len(encoded)%4)
size=12+8+len(encoded)+8+len(binary)
args.output.parent.mkdir(parents=True,exist_ok=True)
args.output.write_bytes(struct.pack('<4sII',b'glTF',2,size)+struct.pack('<I4s',len(encoded),b'JSON')+encoded+struct.pack('<I4s',len(binary),b'BIN\0')+binary)
print('Saved',args.output)
