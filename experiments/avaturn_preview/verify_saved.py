"""Verify a saved preview scene without changing it."""
import bpy

meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH' and o.data.shape_keys]
all_keys = [k for o in meshes for k in o.data.shape_keys.key_blocks if k.name != 'Basis']
assert all(abs(key.value) < 1e-7 for key in all_keys), 'Saved facial controls must be neutral'
assert all(key.name != 'lipSeparation' for key in all_keys), 'Unvalidated lip alias is present'
assert sum(key.name == 'jawOpen' for key in all_keys) >= 3, 'Expected jaw morphs missing'
images = [im for im in bpy.data.images if im.source == 'FILE']
assert images and all(im.packed_file for im in images), 'Expected textures to be packed'
armatures = [o for o in bpy.context.scene.objects if o.type == 'ARMATURE']
assert any('Head' in arm.data.bones for arm in armatures), 'Head bone missing'
print(f'PASS: {len(all_keys)} non-Basis shape keys zeroed; {len(images)} textures packed; head bone present; no lip alias')
