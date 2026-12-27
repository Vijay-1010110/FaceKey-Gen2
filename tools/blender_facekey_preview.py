"""Make a local Blender preview from a rigged glTF and FaceKey controls.

Run with Blender's --background --python ... -- arguments. This is a visual
inspection aid, not a validated retargeter or a replacement for the original.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import struct
import sys

import bpy
from mathutils import Euler


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, help="Facially rigged glTF/GLB")
    parser.add_argument("--controls", required=True, help="FaceKey control JSON")
    parser.add_argument("--output", required=True, help="New .blend file")
    parser.add_argument("--fps", type=int, default=30, help="Blender timeline fps (default 30)")
    return parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])


def parse_samples(document):
    if (document.get("schema_version") != 1 or
            document.get("time_origin") != "source_presentation_timestamps" or
            document.get("timestamp_unit") != "seconds"):
        raise ValueError("Unsupported controls schema or timestamp convention")
    samples = document.get("samples")
    if not isinstance(samples, list) or not samples:
        raise ValueError("Controls contain no samples")
    previous_time = None
    previous_index = None
    for sample in samples:
        index, timestamp = sample.get("frame_index"), sample.get("timestamp_seconds")
        if isinstance(index, bool) or not isinstance(index, int) or index < 0:
            raise ValueError("Every sample needs a non-negative integer frame_index")
        if previous_index is not None and index != previous_index + 1:
            raise ValueError("Missing or unordered frame indices; cannot place the gap in time")
        if (isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)) or
                not math.isfinite(timestamp)):
            raise ValueError(f"Frame {index} has a missing or invalid timestamp")
        if previous_time is not None and timestamp <= previous_time:
            raise ValueError(f"Frame {index} has a duplicate or non-monotonic timestamp")
        previous_time, previous_index = timestamp, index
    return samples


def set_constant_curves(data, paths):
    """Set only preview curves to discrete samples; preserve other animation."""
    animation = data.animation_data
    if not animation or not animation.action:
        return
    action = animation.action
    # Blender 4.4+ stores curves in action slots/channel bags.
    if hasattr(action, "layers") and action.layers:
        for layer in action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for curve in bag.fcurves:
                        if curve.data_path in paths:
                            for key in curve.keyframe_points:
                                key.interpolation = "CONSTANT"
    elif hasattr(action, "fcurves"):
        for curve in action.fcurves:
            if curve.data_path in paths:
                for key in curve.keyframe_points:
                    key.interpolation = "CONSTANT"


def prepare_view(scene):
    """Center the opening view on a conventionally named head bone, if any."""
    heads = [(obj, bone) for obj in scene.objects if obj.type == "ARMATURE"
             for bone in obj.data.bones if bone.name.lower().split(":")[-1] == "head"]
    if not heads:
        return
    armature, head = heads[0]
    location = armature.matrix_world @ head.head_local
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                view = area.spaces.active
                view.region_3d.view_location = location
                # glTF characters conventionally face -Y after Blender import.
                view.region_3d.view_rotation = Euler((math.pi / 2, 0, 0), "XYZ").to_quaternion()
                view.region_3d.view_distance = 0.55
                view.region_3d.view_perspective = "ORTHO"
                view.shading.type = "MATERIAL"


def main():
    args = arguments()
    source = Path(args.model).resolve()
    controls_path = Path(args.controls).resolve()
    output = Path(args.output).resolve()
    if output.suffix.lower() != ".blend" or output.exists():
        raise ValueError("Output must be a new .blend file; existing files are not overwritten")
    if not source.is_file() or not controls_path.is_file():
        raise ValueError("Model and controls files must exist")
    if not 1 <= args.fps <= 120:
        raise ValueError("FPS must be between 1 and 120")
    document = json.loads(controls_path.read_text(encoding="utf-8"))
    samples = parse_samples(document)
    origin = samples[0]["timestamp_seconds"]
    # Blender stores keyframe positions in float32; reject collisions even if
    # distinct source timestamps round to the same timeline position.
    positions = [struct.unpack("f", struct.pack("f", 1 +
                 (sample["timestamp_seconds"] - origin) * args.fps))[0]
                 for sample in samples]
    if any(not math.isfinite(value) for value in positions) or any(
            second <= first for first, second in zip(positions, positions[1:])):
        raise ValueError("Timestamps collide at Blender timeline precision; shorten the interval or change FPS")
    names = document.get("controls")
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        raise ValueError("Controls must be a list of names")

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(source))
    # The glTF importer may create hidden meshes as armature bone widgets.
    # They are editor helpers, not character geometry or preview targets.
    widgets = {bone.custom_shape for obj in bpy.context.scene.objects if obj.type == "ARMATURE"
               for bone in obj.pose.bones if bone.custom_shape is not None}
    meshes = [obj for obj in bpy.context.scene.objects if obj.type == "MESH" and obj not in widgets]
    targets = [(obj.data.shape_keys, key) for obj in meshes if obj.data.shape_keys
               for key in obj.data.shape_keys.key_blocks if key.name in names]
    matched = {key.name for _, key in targets}
    if not matched:
        raise ValueError("No control names match model shape keys")
    unmatched = sorted(set(names) - matched)
    scene = bpy.context.scene
    scene.render.fps = args.fps
    scene.render.fps_base = 1
    original_visibility = {obj.name: (obj.hide_viewport, obj.hide_render) for obj in meshes}
    visible = 0
    for sample, frame in zip(samples, positions):
        values = sample.get("controls") or {}
        complete = sample.get("valid") is True and all(
            not isinstance(values.get(name), bool) and isinstance(values.get(name), (int, float))
            and math.isfinite(values[name]) and 0 <= values[name] <= 1 for name in matched)
        for obj in meshes:
            original_view, original_render = original_visibility[obj.name]
            obj.hide_viewport = original_view or not complete
            obj.hide_render = original_render or not complete
            obj.keyframe_insert(data_path="hide_viewport", frame=frame)
            obj.keyframe_insert(data_path="hide_render", frame=frame)
        if complete:
            visible += 1
            for shape_keys, key in targets:
                key.value = values[key.name]
                key.keyframe_insert(data_path="value", frame=frame)
    if not visible:
        raise ValueError("No valid samples contain all matched controls")
    for obj in meshes:
        set_constant_curves(obj, {"hide_viewport", "hide_render"})
    for shape_keys, key in targets:
        set_constant_curves(shape_keys, {key.path_from_id("value")})
    scene.frame_start = 1
    scene.frame_end = max(1, math.ceil(positions[-1]))
    scene.frame_set(1)
    scene["facekey_source_time_origin_seconds"] = origin
    scene["facekey_source_end_seconds"] = samples[-1]["timestamp_seconds"]
    scene["facekey_preview_note"] = ("Direct estimated scores, held to next sample; all meshes hidden for invalid/incomplete samples. "
                                      "Timeline end rounds up to a whole Blender frame. No anatomical or rig accuracy validation.")
    prepare_view(scene)
    bpy.ops.file.pack_all()
    output.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(output))
    print(f"FaceKey preview: {visible}/{len(samples)} visible samples; matched {sorted(matched)}; "
          f"unmatched controls {unmatched}; source time origin {origin} s")


if __name__ == "__main__":
    main()
