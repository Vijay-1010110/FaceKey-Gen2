"""Map front-facing ray hits near the posed mouth of the v5 face."""
import bpy
from mathutils import Vector

face = bpy.data.objects['Maria_J_J_Ong']
arm = next(o for o in bpy.context.scene.objects if o.type == 'ARMATURE')
arm.data.pose_position = 'REST'
patch = bpy.data.objects.get('FaceKey mouth opening')
if patch:
    patch.hide_set(True)
    patch.hide_viewport = True
    patch.hide_render = True
for key in face.data.shape_keys.key_blocks:
    key.value = {'jawOpen': .565, 'lipSeparation': .435, 'mouthSmileLeft': 1,
                 'mouthSmileRight': 1}.get(key.name, 0)
bpy.context.view_layer.update()
dg = bpy.context.evaluated_depsgraph_get()
evaluated = face.evaluated_get(dg)
mesh = evaluated.to_mesh()
try:
    for z in (1.565, 1.562, 1.559, 1.556, 1.553, 1.550):
        for x in (-.012, -.006, 0, .006, .012):
            hit, location, normal, face_id, obj, _ = bpy.context.scene.ray_cast(
                dg, Vector((x,-2,z)), Vector((0,1,0)))
            if hit and obj == face and face_id >= 0 and face_id < len(mesh.polygons):
                ids = list(mesh.polygons[face_id].vertices)
                print(f'RAY x={x:+.3f} z={z:.3f} y={location.y:.5f} face={face_id} vertices={ids}')
            elif hit:
                print(f'RAY x={x:+.3f} z={z:.3f} OTHER {obj.name if obj else None} y={location.y:.5f}')
            else:
                print(f'RAY x={x:+.3f} z={z:.3f} MISS')
finally:
    evaluated.to_mesh_clear()
