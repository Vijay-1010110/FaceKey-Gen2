"""Export the isolated lip candidate to a portable GLB for review."""
from pathlib import Path
import bpy

out=Path(__file__).resolve().parent / 'avaturn_lip_candidate_strict.glb'
if out.exists():
    raise FileExistsError(f'Refusing to overwrite {out}')
bpy.ops.export_scene.gltf(filepath=str(out), export_format='GLB',
                          export_cameras=False, export_lights=False,
                          export_morph=True, export_skins=True,
                          export_animations=False)
print('Exported', out)
