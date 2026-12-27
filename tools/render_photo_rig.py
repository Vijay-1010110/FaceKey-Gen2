"""Render still-photo scores on a Maria Blender scene, without opening a camera.

Example: blender -b maria.blend --python tools/render_photo_rig.py --
    --scores reference_scores.json --output-dir baseline
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import runpy
import sys

import bpy
from mathutils import Vector


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scores", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--mouth-gain", type=float, default=3.0)
    parser.add_argument("--eye-gain", type=float, default=1.0)
    parser.add_argument("--blink-gain", type=float, default=1.5)
    parser.add_argument("--brow-gain", type=float, default=1.0)
    parser.add_argument("--jaw-gain", type=float, default=1.0)
    parser.add_argument("--lip-gain", type=float, default=1.0)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    if args.output_dir.exists():
        raise ValueError("Choose a new output directory; existing results are not overwritten")
    if any(not math.isfinite(gain) or not 0 <= gain <= 10 for gain in (args.mouth_gain, args.eye_gain, args.blink_gain, args.brow_gain, args.jaw_gain, args.lip_gain)):
        raise ValueError("Gains must be finite values from 0 to 10")
    data = json.loads(args.scores.read_text(encoding="utf-8"))
    if data.get("schema_version") != 1 or not isinstance(data.get("samples"), list):
        raise ValueError("Invalid still-photo score file")
    args.output_dir.mkdir(parents=True)

    # Reuse exactly the production live receiver's transformation, including
    # gain/clamping and the visual suppression of gaze when blinking. No UDP
    # socket or camera is opened, and all keys are reset between photographs.
    live = runpy.run_path(str(Path(__file__).with_name("blender_live_facekey.py")), run_name="facekey_photo_render")
    apply = live["apply_controls"]
    state = apply.__globals__
    names = set(live["NAMES"] + live["EYE_NAMES"] + live["JAW_NAMES"] + live["LIP_NAMES"] + live["BROW_NAMES"])
    state["_targets"] = [key for obj in bpy.context.scene.objects
                         if obj.type == "MESH" and obj.data.shape_keys
                         for key in obj.data.shape_keys.key_blocks if key.name in names]
    matched = {key.name for key in state["_targets"]}
    if not matched:
        raise ValueError("Scene has no supported facial shape keys")
    for name in ("facekey_expression_gain", "facekey_eye_gain", "facekey_blink_gain", "facekey_brow_gain", "facekey_jaw_gain", "facekey_lip_gain"):
        if not hasattr(bpy.types.Scene, name):
            setattr(bpy.types.Scene, name, bpy.props.FloatProperty(default=1.0))
    scene = bpy.context.scene
    scene.facekey_expression_gain = args.mouth_gain
    scene.facekey_eye_gain = args.eye_gain
    scene.facekey_blink_gain = args.blink_gain
    scene.facekey_brow_gain = args.brow_gain
    scene.facekey_jaw_gain = args.jaw_gain
    scene.facekey_lip_gain = args.lip_gain
    for obj in scene.objects:
        if obj.type == "ARMATURE":
            obj.data.pose_position = "REST"
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.display.shading.light = "STUDIO"
    scene.display.shading.color_type = "TEXTURE"
    scene.render.resolution_x = 800
    scene.render.resolution_y = 800
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    cam_data = bpy.data.cameras.new("FaceKey photo evaluation camera")
    camera = bpy.data.objects.new("FaceKey photo evaluation camera", cam_data)
    scene.collection.objects.link(camera)
    camera.location = (0, -3, 1.59)
    camera.rotation_euler = (Vector((0, 0, 1.59)) - camera.location).to_track_quat("-Z", "Y").to_euler()
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = .26
    scene.camera = camera
    apply(None)
    scene.render.filepath = str(args.output_dir.resolve() / "rig_neutral.png")
    bpy.ops.render.render(write_still=True)
    outcomes = []
    for index, sample in enumerate(data["samples"]):
        record = {"image": sample.get("image"), "render": None, "status": sample.get("status"),
                  "missing_controls": []}
        controls = sample.get("controls") or {}
        missing = sorted(name for name in matched
                         if isinstance(controls.get(name), bool)
                         or not isinstance(controls.get(name), (int, float))
                         or not math.isfinite(controls[name]) or not 0 <= controls[name] <= 1)
        record["missing_controls"] = missing
        if sample.get("status") == "detected" and not missing:
            apply(None)
            apply(controls)
            filename = f"rig_{index:02d}.png"
            scene.render.filepath = str(args.output_dir.resolve() / filename)
            bpy.ops.render.render(write_still=True)
            record.update(render=filename, status="rendered")
        elif missing and sample.get("status") == "detected":
            record["status"] = "incomplete_controls"
        outcomes.append(record)
    info = {"schema_version": 1, "gains": {"mouth": args.mouth_gain, "gaze": args.eye_gain, "blink": args.blink_gain, "brow": args.brow_gain, "jaw": args.jaw_gain, "lip": args.lip_gain},
            "matched_controls": sorted(matched),
            "notes": "Visual comparisons only; source photos and model have different identity and proportions."
                     " Not an anatomical accuracy metric. Neutral pose and visual gains are not calibrated.",
            "samples": outcomes}
    (args.output_dir / "renders.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    print(f"Rendered {sum(x['status'] == 'rendered' for x in outcomes)} / {len(outcomes)} detected photo poses.")


if __name__ == "__main__":
    main()
