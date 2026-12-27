"""Render an imported avatar with Eevee material alpha for offline inspection."""
import bpy
from mathutils import Vector
from pathlib import Path
import sys

out = Path(sys.argv[sys.argv.index('--') + 1]).resolve()
out.mkdir(parents=True, exist_ok=True)
scene = bpy.context.scene
scene.render.engine = 'BLENDER_EEVEE'
scene.eevee.taa_render_samples = 16
scene.render.resolution_percentage = 75
if scene.world is None:
    scene.world = bpy.data.worlds.new('Review World')
scene.world.use_nodes = True
scene.world.node_tree.nodes['Background'].inputs['Strength'].default_value = .7
for name, loc, energy, size in [('Key', (-2, -3, 4), 350, 4), ('Fill', (2, -2, 2), 120, 3)]:
    data = bpy.data.lights.new(name, 'AREA')
    data.energy = energy
    data.shape = 'DISK'
    data.size = size
    light = bpy.data.objects.new(name, data)
    scene.collection.objects.link(light)
    light.location = loc
    light.rotation_euler = (Vector((0, 0, 1.7)) - light.location).to_track_quat('-Z', 'Y').to_euler()
poses = {
    'neutral': {},
    'jaw_open': {'jawOpen': .7},
    'smile': {'mouthSmileLeft': .8, 'mouthSmileRight': .8},
    'blink': {'eyeBlinkLeft': 1.0, 'eyeBlinkRight': 1.0},
}
for pose_name, pose in poses.items():
    for obj in scene.objects:
        if obj.type == 'MESH' and obj.data.shape_keys:
            for key in obj.data.shape_keys.key_blocks:
                if key.name != 'Basis':
                    key.value = pose.get(key.name, 0)
    scene.render.filepath = str(out / f'{pose_name}.png')
    bpy.ops.render.render(write_still=True)
