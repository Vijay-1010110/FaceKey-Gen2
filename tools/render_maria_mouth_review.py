"""Render fixed, offline inspection poses of a Maria GLB in Blender.

This intentionally renders a small fixed set of representative combinations;
it does not certify facial accuracy or inspect every collision. Source and rig
files are read-only, and the output directory must be new.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    model, output = args.model.resolve(), args.output_dir.resolve()
    if not model.is_file() or model.suffix.lower() != ".glb":
        raise ValueError("An existing GLB is required")
    if output.exists():
        raise ValueError("Choose a new output directory")
    output.mkdir(parents=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(model))
    scene = bpy.context.scene
    for obj in scene.objects:
        if obj.type == "ARMATURE":
            obj.data.pose_position = "REST"
    controls = {key.name for obj in scene.objects if obj.type == "MESH" and obj.data.shape_keys
                for key in obj.data.shape_keys.key_blocks}
    if not {"jawOpen", "lipSeparation"} <= controls:
        raise ValueError("The imported model is missing jawOpen or lipSeparation")
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.display.shading.light = "STUDIO"
    scene.display.shading.color_type = "TEXTURE"
    scene.render.resolution_x = 900
    scene.render.resolution_y = 900
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    data = bpy.data.cameras.new("FaceKey mouth review camera")
    camera = bpy.data.objects.new("FaceKey mouth review camera", data)
    scene.collection.objects.link(camera)
    scene.camera = camera
    data.type = "ORTHO"
    data.ortho_scale = 0.16
    target = Vector((0, -0.08, 1.58))
    poses = [
        ("closed", {}, 0),
        ("partial", {"jawOpen": 0.2, "lipSeparation": 0.24}, 0),
        ("wide", {"jawOpen": 0.7, "lipSeparation": 0.24}, 0),
        ("smile_open", {"jawOpen": 0.35, "lipSeparation": 0.42, "mouthSmileLeft": 0.8, "mouthSmileRight": 0.8}, 0),
        ("tongue_extended", {"jawOpen": 0.7, "lipSeparation": 0.24, "tongueExtend": 1.0, "tongueOut": 1.0}, 0),
        ("oblique_left", {"jawOpen": 0.5, "lipSeparation": 0.25}, -25),
        ("oblique_right", {"jawOpen": 0.5, "lipSeparation": 0.25}, 25),
    ]
    manifest = []
    for label, values, angle in poses:
        for obj in scene.objects:
            if obj.type == "MESH" and obj.data.shape_keys:
                for key in obj.data.shape_keys.key_blocks:
                    if key.name != "Basis":
                        key.value = values.get(key.name, 0.0)
        rad = math.radians(angle)
        camera.location = target + Vector((3 * math.sin(rad), -3 * math.cos(rad), 0.01))
        camera.rotation_euler = (target - camera.location).to_track_quat("-Z", "Y").to_euler()
        scene.render.filepath = str(output / f"{label}.png")
        bpy.ops.render.render(write_still=True)
        manifest.append({"image": f"{label}.png", "camera_orbit_degrees": angle,
                         "shape_weights": {name: value for name, value in values.items() if name in controls},
                         "unavailable_controls": sorted(name for name in values if name not in controls)})
    (output / "manifest.json").write_text(json.dumps({"source": str(model), "poses": manifest,
        "note": "Offline workbench renders with camera orbit; visual inspection only, not accuracy or collision validation."},
        indent=2), encoding="utf-8")
    print(f"Rendered {len(poses)} offline mouth checks to {output}")


if __name__ == "__main__":
    main()
