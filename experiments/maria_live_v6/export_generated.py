"""Export temporary geometry for the source-preserving GLB packer."""
import argparse
import sys
from pathlib import Path
import bpy

parser=argparse.ArgumentParser()
parser.add_argument('--output',type=Path,required=True)
args=parser.parse_args(sys.argv[sys.argv.index('--')+1:])
args.output.parent.mkdir(parents=True,exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(args.output.resolve()),export_format='GLB',
                          export_animations=False,export_morph=True)
