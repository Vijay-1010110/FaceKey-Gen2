"""Render an existing OBJ for offline inspection without modifying it."""
from pathlib import Path
import sys
import bpy
from mathutils import Vector

args = sys.argv[sys.argv.index('--') + 1:]
source, destination = Path(args[0]), Path(args[1])
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=False)
bpy.ops.wm.obj_import(filepath=str(source))
meshes = [obj for obj in bpy.context.scene.objects if obj.type == 'MESH']
for obj in meshes:
    obj.data.materials.clear()
    for face in obj.data.polygons:
        face.use_smooth = True
    print('OBJECT', obj.name, 'vertices', len(obj.data.vertices), 'faces', len(obj.data.polygons))
scene = bpy.context.scene
scene.render.engine = 'BLENDER_WORKBENCH'
scene.display.shading.light = 'STUDIO'
scene.display.shading.color_type = 'SINGLE'
scene.render.resolution_x = scene.render.resolution_y = 600
scene.render.resolution_percentage = 100
bpy.ops.object.camera_add(location=(0, -35, 18.7))
camera = bpy.context.object
camera.rotation_euler = (Vector((0, 0, 18.7)) - camera.location).to_track_quat('-Z','Y').to_euler()
camera.data.type = 'ORTHO'
camera.data.ortho_scale = 6
scene.camera = camera
scene.render.filepath = str(destination)
bpy.ops.render.render(write_still=True)
