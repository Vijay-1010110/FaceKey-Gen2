import runpy, sys
from pathlib import Path
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

script = Path(__file__).with_name('prototype.py').read_text(encoding='utf8')
script = script.replace('bpy.ops.render.render(write_still=True)', 'pass')
sys.argv = [__file__, '--', '--output-dir', str(Path(__file__).parent / 'diagnose_output'), '--no-cut', '--correct-lips', '--component', 'face']
exec(compile(script, 'prototype.py', 'exec'), globals())
for ob in bpy.context.scene.objects:
    if ob.type == 'MESH' and ob.data.shape_keys:
        for key in ob.data.shape_keys.key_blocks:
            if key.name != 'Basis':
                key.value = {'jawOpen':.565,'lipSeparation':.435,'mouthSmileLeft':1,'mouthSmileRight':1}.get(key.name,0)
bpy.context.view_layer.update()
depsgraph = bpy.context.evaluated_depsgraph_get()
evaluated = face.evaluated_get(depsgraph)
mesh = evaluated.to_mesh()
bvh = BVHTree.FromObject(face, depsgraph)
inv=face.matrix_world.inverted()
print('FACE MATRIX', face.matrix_world)
for z in [1.570,1.567,1.564,1.561,1.558,1.555,1.552]:
    for x in [0.0, .005, .010]:
        origin=inv @ Vector((x,-3,z))
        direction=(inv.to_3x3() @ Vector((0,1,0))).normalized()
        print('RAY', x,z)
        for n in range(4):
            loc,normal,index,distance=bvh.ray_cast(origin,direction)
            if loc is None: break
            poly=mesh.polygons[index]
            print(' HIT',tuple(round(v,6) for v in face.matrix_world @ loc),'poly', index,'vertices',list(poly.vertices),'normal',tuple(round(v,3) for v in normal))
            origin=loc+direction*.00001
for index in [5267,5553,5738,5282,5569,5755,5829]:
    print('EDGE',index,tuple(round(v,6) for v in face.matrix_world @ mesh.vertices[index].co))
    basis=face.data.shape_keys.key_blocks['Basis'].data[index].co
    print(' BASIS',tuple(round(v,6) for v in face.matrix_world @ basis))
    for name in ('jawOpen','lipSeparation','mouthSmileLeft','mouthSmileRight'):
        delta=face.matrix_world.to_3x3() @ (face.data.shape_keys.key_blocks[name].data[index].co-basis)
        print(' DELTA',name,tuple(round(v,6) for v in delta))
evaluated.to_mesh_clear()
for label, ids in [('UPPER',[5274,5273,5271,5270,5269,5268,5267,5553,5738,5737,5741,5744,5743,5749,5748]),('LOWER',[5274,5275,5277,5279,5282,5569,5755,5829,5883,5753,5748])]:
    print('CHAIN',label)
    for index in ids:
        basis=face.data.shape_keys.key_blocks['Basis'].data[index].co
        pos=face.matrix_world @ basis
        deltas=[]
        for name in ('jawOpen','lipSeparation','mouthSmileLeft','mouthSmileRight'):
            delta=face.matrix_world.to_3x3() @ (face.data.shape_keys.key_blocks[name].data[index].co-basis)
            deltas.append(round(delta.z,6))
        print(' CHAINPT',index,'xz',round(pos.x,6),round(pos.z,6),'dz',deltas)
