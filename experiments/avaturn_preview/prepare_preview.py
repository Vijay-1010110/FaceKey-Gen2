"""Import an existing local Avaturn GLB into an offline Blender preview.

The source stays untouched. An optional masked morph is experimental; it must
pass visual inspection and hold the lower chin fixed before it is used.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

import bpy
from mathutils import Vector

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--source', required=True, type=Path)
parser.add_argument('--output-dir', required=True, type=Path)
parser.add_argument('--lip-variant', choices=('none', 'masked'), default='none')
args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
args.output_dir.mkdir(parents=True, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=str(args.source.resolve()))

objects = [obj for obj in bpy.context.scene.objects if obj.type == 'MESH']
added = []
if args.lip_variant == 'masked':
    for obj in objects:
        keys = obj.data.shape_keys
        if keys and 'mouthOpen' in keys.key_blocks and 'lipSeparation' not in keys.key_blocks:
            source = keys.key_blocks['mouthOpen']
            basis = keys.key_blocks['Basis']
            new = obj.shape_key_add(name='lipSeparation', from_mix=False)
            for dest, base, src in zip(new.data, basis.data, source.data):
                # Head coordinates are meters, z up, and this mask was
                # inspected on this particular avatar. Chin and lower jaw
                # vertices below 1.650 m get zero displacement.
                if obj.name == 'Head_Mesh':
                    weight = min(1.0, max(0.0, (base.co.z - 1.650) / .018))
                    weight = weight * weight * (3 - 2 * weight)
                else:
                    weight = 1.0
                dest.co = base.co + weight * (src.co - base.co)
            added.append(obj.name)
    if not added:
        raise RuntimeError('No mouthOpen targets found to derive lip separation')
print('Added experimental masked lip targets:', added)

for obj in objects:
    if obj.data.shape_keys:
        for key in obj.data.shape_keys.key_blocks:
            if key.name != 'Basis':
                key.value = 0.0

scene = bpy.context.scene
scene['facekey_view_distance'] = .55
scene.render.engine = 'BLENDER_WORKBENCH'
scene.display.shading.light = 'STUDIO'
scene.display.shading.color_type = 'TEXTURE'
scene.render.resolution_x = scene.render.resolution_y = 800
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = 'PNG'
camera_data = bpy.data.cameras.new('FaceKey offline review camera')
camera = bpy.data.objects.new('FaceKey offline review camera', camera_data)
scene.collection.objects.link(camera)
target = Vector((0, 0, 1.76))
camera.location = (0, -3, 1.76)
camera.rotation_euler = (target - camera.location).to_track_quat('-Z', 'Y').to_euler()
camera_data.type = 'ORTHO'
camera_data.ortho_scale = .36
scene.camera = camera

for img in bpy.data.images:
    if img.source == 'FILE' and img.packed_file is None:
        img.pack()
blend = args.output_dir / 'avaturn_facekey_preview.blend'
bpy.ops.wm.save_as_mainfile(filepath=str(blend.resolve()))

poses = {
    'neutral': {},
    'jaw': {'jawOpen': .7},
    'smile': {'mouthSmileLeft': .8, 'mouthSmileRight': .8},
    'blink': {'eyeBlinkLeft': 1, 'eyeBlinkRight': 1},
}
if args.lip_variant == 'masked':
    poses.update(lip_mid={'lipSeparation': .5}, lip_full={'lipSeparation': 1},
                 both={'jawOpen': .7, 'lipSeparation': .2})
for name, pose in poses.items():
    for obj in objects:
        if obj.data.shape_keys:
            for key in obj.data.shape_keys.key_blocks:
                if key.name != 'Basis':
                    key.value = pose.get(key.name, 0.0)
    scene.render.filepath = str((args.output_dir / f'{name}.png').resolve())
    bpy.ops.render.render(write_still=True)
print('Saved preview:', blend)
