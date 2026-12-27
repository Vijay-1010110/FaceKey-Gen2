"""Offline visual review of expression presets on the test avatar."""
from pathlib import Path
import sys
import bpy
from mathutils import Vector

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / 'src'))
from facekey.expression_presets import BUILTIN_PRESETS

out = Path(__file__).resolve().parent / 'renders'
out.mkdir(parents=True, exist_ok=True)
scene = bpy.context.scene
scene.render.engine = 'BLENDER_EEVEE'
scene.eevee.taa_render_samples = 8
scene.render.resolution_percentage = 50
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
for name in ('Neutral', 'Gentle smile', 'Happy', 'Laugh', 'Angry', 'Sad', 'Surprised', 'Disgusted', 'Worried', 'Afraid', 'Sleepy', 'Kiss', 'Blink', 'Wink left', 'Wink right'):
    values = BUILTIN_PRESETS[name]
    for obj in scene.objects:
        if obj.type == 'MESH' and obj.data.shape_keys:
            for key in obj.data.shape_keys.key_blocks:
                if key.name != 'Basis':
                    key.value = values.get(key.name, 0)
    scene.render.filepath = str(out / (name.replace(' ', '_').lower() + '.png'))
    bpy.ops.render.render(write_still=True)
