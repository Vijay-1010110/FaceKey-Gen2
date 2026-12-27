"""Reimport an original-face GLB and render synthetic and offline photo poses.

Run inside the matching Blender scene so its existing camera can be reused.
Outputs are visual inspection aids, not accuracy measurements.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import runpy
import sys

import bpy


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--glb", type=Path, required=True)
    parser.add_argument("--scores", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    if args.output.exists():
        raise ValueError("Choose a new output directory")
    camera = bpy.context.scene.camera
    if camera is None:
        raise ValueError("The source scene needs a review camera")
    matrix = camera.matrix_world.copy()
    lens_type = camera.data.type
    ortho_scale = camera.data.ortho_scale
    lens = camera.data.lens
    args.output.mkdir(parents=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(args.glb.resolve()))
    scene = bpy.context.scene
    camera_data = bpy.data.cameras.new("GLB review camera")
    camera = bpy.data.objects.new("GLB review camera", camera_data)
    scene.collection.objects.link(camera)
    camera.matrix_world = matrix
    camera_data.type = lens_type
    camera_data.ortho_scale = ortho_scale
    camera_data.lens = lens
    scene.camera = camera
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.display.shading.light = "STUDIO"
    scene.display.shading.color_type = "MATERIAL"
    scene.render.resolution_x = scene.render.resolution_y = 720
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    keys = [key for obj in scene.objects if obj.type == "MESH" and obj.data.shape_keys
            for key in obj.data.shape_keys.key_blocks if key.name != "Basis"]
    names = {key.name for key in keys}
    manifest = {"source": args.glb.name, "morph_names": sorted(names), "poses": []}

    def render(label: str, controls: dict[str, float]) -> None:
        for key in keys:
            key.value = controls.get(key.name, 0.0)
        bpy.context.view_layer.update()
        scene.render.filepath = str((args.output / (label + ".png")).resolve())
        bpy.ops.render.render(write_still=True)
        manifest["poses"].append({"image": label + ".png", "controls": controls})

    for label, values in [
        ("neutral", {}),
        ("jaw", {"jawOpen": .7}),
        ("lip_gap", {"lipSeparation": .6}),
        ("both_open", {"jawOpen": .6, "lipSeparation": .32}),
        ("smile", {"mouthSmileLeft": 1, "mouthSmileRight": 1}),
        ("frown", {"mouthFrownLeft": 1, "mouthFrownRight": 1}),
        ("blink", {"eyeBlinkLeft": 1, "eyeBlinkRight": 1}),
        ("wink", {"eyeBlinkLeft": 1}),
        ("gaze", {"eyeLookInLeft": .7, "eyeLookOutRight": .7}),
        ("brow", {"browInnerUp": 1, "browOuterUpLeft": 1, "browOuterUpRight": 1}),
    ]:
        render(label, values)

    # Apply exactly the currently shipped receiver mapping. Reset between
    # independent photos; missing measurements remain missing.
    root = Path(__file__).resolve().parents[2]
    receiver = runpy.run_path(str(root / "tools" / "blender_live_facekey.py"), run_name="offline_face_review")
    apply = receiver["apply_controls"]
    supported = set(receiver["NAMES"] + receiver["EYE_NAMES"] + receiver["JAW_NAMES"] + receiver["LIP_NAMES"] + receiver["BROW_NAMES"])
    apply.__globals__["_targets"] = [key for key in keys if key.name in supported]
    gains = {"facekey_expression_gain": 3.0, "facekey_eye_gain": 1.0,
             "facekey_blink_gain": 1.5, "facekey_brow_gain": 1.0,
             "facekey_jaw_gain": 1.0, "facekey_lip_gain": 1.0}
    for name, value in gains.items():
        if not hasattr(bpy.types.Scene, name):
            setattr(bpy.types.Scene, name, bpy.props.FloatProperty(default=value))
        setattr(scene, name, value)
    data = json.loads(args.scores.read_text(encoding="utf-8"))
    for index, sample in enumerate(data["samples"]):
        if sample.get("status") != "detected":
            continue
        controls = {k: float(v) for k, v in (sample.get("controls") or {}).items()
                    if k in supported and isinstance(v, (int, float)) and not isinstance(v, bool)
                    and math.isfinite(v) and 0 <= v <= 1}
        apply(None)
        apply(controls)
        bpy.context.view_layer.update()
        label = f"photo_{index:02d}"
        scene.render.filepath = str((args.output / (label + ".png")).resolve())
        bpy.ops.render.render(write_still=True)
        manifest["poses"].append({"image": label + ".png", "source_photo": Path(sample["image"]).name,
                                  "source_controls": controls})
    manifest["notes"] = "Visual check only; source estimates are not ground truth or accuracy measurements."
    (args.output / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print("Rendered", len(manifest["poses"]), "GLB review poses")


if __name__ == "__main__":
    main()
