"""Manual Blender smoke test: run with -b Maria.blend --python this_file."""
import json
from pathlib import Path
import runpy
import socket
import bpy

# Add temporary in-memory test keys. These are never written to the asset and
# let this test exercise optional eye handling even on a mouth-only model.
mesh = next(obj for obj in bpy.context.scene.objects if obj.type == "MESH" and obj.data.shape_keys)
for name in ("eyeBlinkLeft", "eyeBlinkRight", "eyeLookInLeft", "jawOpen", "browInnerUp", "lipSeparation"):
    if name not in mesh.data.shape_keys.key_blocks:
        mesh.shape_key_add(name=name)
# The v3 rig may put identically named keys on the face and a separate mouth
# interior. Add a throwaway second mesh to test every matching key is driven.
extra_data = bpy.data.meshes.new("FaceKey temporary second mesh")
extra_data.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
extra = bpy.data.objects.new("FaceKey temporary second mesh", extra_data)
bpy.context.scene.collection.objects.link(extra)
extra.shape_key_add(name="Basis")
extra.shape_key_add(name="jawOpen")
extra.shape_key_add(name="mouthSmileLeft")
bridge = runpy.run_path(str(Path(__file__).resolve().parents[1] / "tools" / "blender_live_facekey.py"), run_name="__main__")
names = bridge["NAMES"]
tick = bridge["receive_tick"]
globals_ = tick.__globals__
sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
try:
    bpy.context.scene.facekey_expression_gain = 1.0
    bpy.context.scene.facekey_blink_gain = 1.0
    sender.sendto(json.dumps({"valid": True, "controls": {name: (i + 1) / 10 for i, name in enumerate(names)}}).encode(), ("127.0.0.1", bridge["PORT"]))
    tick()
    for key in globals_["_targets"]:
        if key.name in names:
            assert abs(key.value - (names.index(key.name) + 1) / 10) < 1e-6
    sender.sendto(b'{"valid":false}', ("127.0.0.1", bridge["PORT"]))
    tick()
    assert globals_["_status"] == "Tracking lost: pose frozen"
    for key in globals_["_targets"]:
        if key.name in names:
            assert abs(key.value - (names.index(key.name) + 1) / 10) < 1e-6
    sender.sendto(json.dumps({"valid": True, "controls": dict.fromkeys(names, 0.5)}).encode(), ("127.0.0.1", bridge["PORT"]))
    tick()
    globals_["_last_packet"] -= 2
    tick()
    assert globals_["_status"] == "Camera data stale: pose frozen"
    assert all(abs(key.value - 0.5) < 1e-6 for key in globals_["_targets"] if key.name in names)
    bpy.context.scene.facekey_expression_gain = 3.0
    sender.sendto(json.dumps({"valid": True, "controls": dict.fromkeys(names, 0.5)}).encode(), ("127.0.0.1", bridge["PORT"]))
    tick()
    assert all(key.value == 1.0 for key in globals_["_targets"] if key.name in names)
    controls = dict.fromkeys(names, 0.2)
    controls.update(eyeBlinkLeft=0.8, eyeBlinkRight=0.4, eyeLookInLeft=0.7, jawOpen=0.8)
    bpy.context.scene.facekey_jaw_gain = 2.0
    sender.sendto(json.dumps({"valid": True, "controls": controls}).encode(), ("127.0.0.1", bridge["PORT"]))
    tick()
    eyes = {key.name: key.value for key in globals_["_targets"] if key.name.startswith("eye")}
    assert abs(eyes["eyeLookInLeft"] - 0.14) < 1e-6
    controls["eyeBlinkRight"] = None
    controls["eyeBlinkLeft"] = 0.1
    controls["jawOpen"] = None
    sender.sendto(json.dumps({"valid": True, "controls": controls}).encode(), ("127.0.0.1", bridge["PORT"]))
    tick()
    eyes = {key.name: key.value for key in globals_["_targets"] if key.name.startswith("eye")}
    assert abs(eyes["eyeBlinkLeft"] - 0.1) < 1e-6
    assert abs(eyes["eyeBlinkRight"] - 0.4) < 1e-6
    assert abs(eyes["eyeLookInLeft"] - 0.63) < 1e-6
    jaws = [key.value for key in globals_["_targets"] if key.name == "jawOpen"]
    assert len(jaws) >= 2 and all(value == 1.0 for value in jaws)
    # Gain is clamped, and missing data held every matching key's prior value.
    assert globals_["_status"] == "Tracking: optional scores missing (held)"
    # Blink gain is independent of gaze gain; closing the eyelid still
    # attenuates gaze, rather than multiplying the gaze response itself.
    bpy.context.scene.facekey_blink_gain = 1.5
    controls["eyeBlinkLeft"] = 0.4
    controls["eyeBlinkRight"] = 0.0
    controls["eyeLookInLeft"] = 0.6
    controls["jawOpen"] = 0.0
    sender.sendto(json.dumps({"valid": True, "controls": controls}).encode(), ("127.0.0.1", bridge["PORT"]))
    tick()
    eyes = {key.name: key.value for key in globals_["_targets"] if key.name.startswith("eye")}
    assert abs(eyes["eyeBlinkLeft"] - 0.6) < 1e-6
    assert abs(eyes["eyeLookInLeft"] - 0.24) < 1e-6
    bpy.context.scene.facekey_brow_gain = 2.0
    controls["browInnerUp"] = 0.35
    sender.sendto(json.dumps({"valid": True, "controls": controls}).encode(), ("127.0.0.1", bridge["PORT"]))
    tick()
    brows = [key.value for key in globals_["_targets"] if key.name == "browInnerUp"]
    assert brows and all(abs(value - 0.7) < 1e-6 for value in brows)
    controls["browInnerUp"] = None
    sender.sendto(json.dumps({"valid": True, "controls": controls}).encode(), ("127.0.0.1", bridge["PORT"]))
    tick()
    assert all(abs(key.value - 0.7) < 1e-6 for key in globals_["_targets"] if key.name == "browInnerUp")
    # Lip-gap and jaw signals remain distinct; a held jaw weight is used if
    # that estimate goes missing while the independently measured gap changes.
    bpy.context.scene.facekey_jaw_gain = 1.0
    controls.update(jawOpen=0.1, lipSeparation=0.55)
    sender.sendto(json.dumps({"valid": True, "controls": controls}).encode(), ("127.0.0.1", bridge["PORT"]))
    tick()
    lip_keys = [key for key in globals_["_targets"] if key.name == "lipSeparation"]
    assert lip_keys and all(abs(key.value - 0.495) < 1e-6 for key in lip_keys)
    controls.update(jawOpen=None, lipSeparation=0.8)
    sender.sendto(json.dumps({"valid": True, "controls": controls}).encode(), ("127.0.0.1", bridge["PORT"]))
    tick()
    assert all(abs(key.value - 0.72) < 1e-6 for key in lip_keys)
    controls.update(jawOpen=0.6, lipSeparation=None)
    sender.sendto(json.dumps({"valid": True, "controls": controls}).encode(), ("127.0.0.1", bridge["PORT"]))
    tick()
    assert all(abs(key.value - 0.32) < 1e-6 for key in lip_keys)
    sender.sendto(json.dumps({"valid": True, "controls": controls, "image_measurements":
                              {"review_flags": ["large_in_plane_roll"]}}).encode(), ("127.0.0.1", bridge["PORT"]))
    tick()
    assert "large roll (review)" in globals_["_status"]
    # The v6 Blender asset uses drivers to follow face keys and gates the
    # manually selected tongue pose by mouth opening. Exercise the evaluated
    # dependency graph as well as the immediate receiver target values.
    tongue = bpy.data.objects.get("FaceKey tongue")
    if tongue is not None and "Tongue extend" in tongue:
        controls.update(jawOpen=0.6, lipSeparation=0.8)
        sender.sendto(json.dumps({"valid": True, "controls": controls}).encode(), ("127.0.0.1", bridge["PORT"]))
        tick()
        tongue["Tongue extend"] = 1.0
        tongue.update_tag(refresh={"OBJECT"})
        bpy.context.view_layer.update()
        keys = tongue.data.shape_keys.key_blocks
        assert abs(keys["jawOpen"].value - 0.6) < 1e-6
        assert abs(keys["lipSeparation"].value - 0.32) < 1e-6
        assert abs(keys["tongueExtend"].value - 1.0) < 1e-6
        controls.update(jawOpen=0.0, lipSeparation=0.0)
        sender.sendto(json.dumps({"valid": True, "controls": controls}).encode(), ("127.0.0.1", bridge["PORT"]))
        tick()
        bpy.context.view_layer.update()
        assert abs(keys["tongueExtend"].value) < 1e-6
    print("FaceKey Blender UDP smoke test passed")
finally:
    sender.close()
    bridge["stop_receiver"]()
