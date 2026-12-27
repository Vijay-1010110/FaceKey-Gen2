"""Dump local mouth topology from an already-loaded Maria .blend."""
import argparse
import json
import sys
from pathlib import Path

import bpy

parser = argparse.ArgumentParser()
parser.add_argument('--output', required=True, type=Path)
args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
obj = bpy.data.objects['Maria_J_J_Ong']
selected = set()
vertices = {}
for v in obj.data.vertices:
    p = obj.matrix_world @ v.co
    if abs(p.x) < .034 and 1.548 < p.z < 1.583 and p.y < -.03:
        selected.add(v.index)
        vertices[v.index] = [round(float(c), 7) for c in p]
polys = []
for face in obj.data.polygons:
    ids = list(face.vertices)
    if all(i in selected for i in ids):
        polys.append(ids)
args.output.parent.mkdir(parents=True, exist_ok=True)
args.output.write_text(json.dumps({'vertices': vertices, 'polygons': polys}, indent=2), encoding='utf-8')
print('selected', len(vertices), 'polygons', len(polys))
