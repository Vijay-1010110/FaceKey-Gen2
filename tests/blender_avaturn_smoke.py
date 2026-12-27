"""Run in background Blender with the existing Avaturn preview loaded.

Exercises its real morphs using synthetic UDP; never opens a camera.
"""
import json
from pathlib import Path
import runpy
import socket

import bpy

bridge = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "tools" / "blender_live_facekey.py"),
    run_name="__main__",
)
tick = bridge["receive_tick"]
state = tick.__globals__
sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
try:
    targets = state["_targets"]
    names = {key.name for key in targets}
    assert {"jawOpen", "mouthSmileLeft", "mouthSmileRight", "eyeBlinkLeft", "eyeBlinkRight"} <= names
    assert "lipSeparation" not in names
    bpy.context.scene.facekey_expression_gain = 1
    bpy.context.scene.facekey_blink_gain = 1
    controls = dict.fromkeys(bridge["NAMES"], 0.2)
    controls.update(jawOpen=0.6, eyeBlinkLeft=0.7, eyeBlinkRight=0.4, lipSeparation=0.9)
    sender.sendto(json.dumps({"valid": True, "controls": controls}).encode(),
                  ("127.0.0.1", bridge["PORT"]))
    tick()
    bpy.context.view_layer.update()
    for key in targets:
        if key.name in controls:
            assert abs(key.value - controls[key.name]) < 1e-5, (key.name, key.value)
    print("Avaturn receiver smoke test passed; lipSeparation is unsupported")
finally:
    sender.close()
    bridge["stop_receiver"]()
