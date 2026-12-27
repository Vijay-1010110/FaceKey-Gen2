"""Receive local FaceKey webcam scores in the experimental Maria Blender scene.

Run Blender with maria_facekey_experimental.blend and --python this script.
This preview changes the open scene in memory; it does not save the model.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import socket
import sys
import time

try:
    import bpy
except ModuleNotFoundError:  # Allows protocol tests outside Blender.
    bpy = None

NAMES = ("mouthSmileLeft", "mouthSmileRight", "mouthFrownLeft", "mouthFrownRight")
EYE_NAMES = ("eyeBlinkLeft", "eyeBlinkRight", "eyeLookInLeft", "eyeLookOutLeft",
             "eyeLookUpLeft", "eyeLookDownLeft", "eyeLookInRight", "eyeLookOutRight",
             "eyeLookUpRight", "eyeLookDownRight")
JAW_NAMES = ("jawOpen",)
LIP_NAMES = ("lipSeparation",)
BROW_NAMES = ("browInnerUp", "browDownLeft", "browDownRight",
              "browOuterUpLeft", "browOuterUpRight")
PORT = 8765
STALE_SECONDS = 1.0
MAX_PACKET_BYTES = 16384


def parse_packet(packet: bytes) -> dict[str, float] | None:
    """Return complete normalized controls, or None for any invalid packet."""
    try:
        document = json.loads(packet)
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(document, dict) or document.get("valid") is not True:
        return None
    controls = document.get("controls")
    if not isinstance(controls, dict):
        return None
    result = {}
    for name in NAMES:
        value = controls.get(name)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        if not math.isfinite(value) or not 0 <= value <= 1:
            return None
        result[name] = float(value)
    # Optional missing eye, brow, lip-gap and jaw values do not invalidate the required mouth
    # data or become zero; the receiver holds their previous values instead.
    for name in EYE_NAMES + JAW_NAMES + LIP_NAMES + BROW_NAMES:
        value = controls.get(name)
        if (not isinstance(value, bool) and isinstance(value, (int, float))
                and math.isfinite(value) and 0 <= value <= 1):
            result[name] = float(value)
    return result


def scaled_controls(values: dict[str, float], gain: float) -> dict[str, float]:
    """Apply a user-chosen artistic response gain and clamp shape-key values."""
    return {name: min(1.0, max(0.0, value * gain)) for name, value in values.items()}


def lip_overlap_weight(lip: float, applied_jaw: float) -> float:
    """Artistic overlap reduction for two deformers, not a jaw estimate.

    The values are already bounded visual weights. Both morphs open part of
    the mouth; this blend reduces double application while the raw source
    measurements and jaw score remain separate in the input packet.
    """
    return min(1.0, max(0.0, lip)) * (1.0 - min(1.0, max(0.0, applied_jaw)))


def has_large_roll_warning(packet: bytes) -> bool:
    """Read the upstream heuristic review flag, not an occlusion/confidence label."""
    try:
        data = json.loads(packet)
        measurements = data.get("image_measurements") if isinstance(data, dict) else None
        flags = measurements.get("review_flags") if isinstance(measurements, dict) else None
        return isinstance(flags, list) and "large_in_plane_roll" in flags
    except (ValueError, UnicodeDecodeError):
        return False


if bpy is not None:
    import blf
    from mathutils import Euler

    _socket = None
    _targets = []
    _eye_raw = {}
    _lip_raw = None
    _last_packet = None
    _status = "Waiting for camera"
    _running = False
    _overlay = None

    def set_status(text):
        global _status
        if _status != text:
            _status = text
            for screen in bpy.data.screens:
                for area in screen.areas:
                    if area.type == "VIEW_3D":
                        area.tag_redraw()

    def apply_controls(values):
        global _lip_raw
        # These scores and the model's morphs are experimental, so the gain
        # is a visual adjustment rather than a measurement or calibration.
        if values is not None:
            _eye_raw.update({key: value for key, value in values.items() if key in EYE_NAMES})
            mouth = scaled_controls({key: value for key, value in values.items() if key in NAMES},
                                    bpy.context.scene.facekey_expression_gain)
            eyes = scaled_controls({key: value for key, value in _eye_raw.items() if key.startswith("eyeLook")},
                                   bpy.context.scene.facekey_eye_gain)
            eyes.update(scaled_controls({key: value for key, value in _eye_raw.items() if key.startswith("eyeBlink")},
                                        bpy.context.scene.facekey_blink_gain))
            jaw = scaled_controls({key: value for key, value in values.items() if key in JAW_NAMES},
                                  bpy.context.scene.facekey_jaw_gain)
            if "lipSeparation" in values:
                _lip_raw = values["lipSeparation"]
            # Preserve a missing lip signal, but recompute the visual overlap
            # if a new jaw value arrives. Holding the already-weighted morph
            # would let the two deformers accidentally stack.
            lips = scaled_controls({"lipSeparation": _lip_raw} if _lip_raw is not None else {},
                                   bpy.context.scene.facekey_lip_gain)
            if "lipSeparation" in lips:
                # When jaw is absent, use the actual held rig weight. A rig
                # without a jaw morph contributes no jaw deformation.
                held_jaw = [key.value for key in _targets if key.name == "jawOpen"]
                applied_jaw = jaw.get("jawOpen", max(held_jaw, default=0.0))
                lips["lipSeparation"] = lip_overlap_weight(lips["lipSeparation"], applied_jaw)
            brows = scaled_controls({key: value for key, value in values.items() if key in BROW_NAMES},
                                    bpy.context.scene.facekey_brow_gain)
            # Rig-specific visual adjustment: reduce translated gaze morphs
            # as the eyelids close so a closed eye does not expose its iris.
            # An absent blink score uses the held blink value, not zero.
            held = {key.name: key.value for key in _targets if key.name in ("eyeBlinkLeft", "eyeBlinkRight")}
            for name in tuple(eyes):
                if name.startswith("eyeLook"):
                    side = "Left" if name.endswith("Left") else "Right"
                    blink = eyes.get("eyeBlink" + side, held.get("eyeBlink" + side, 0.0))
                    eyes[name] *= 1.0 - blink
            values = {**mouth, **eyes, **jaw, **lips, **brows}
        else:
            _eye_raw.clear()
            _lip_raw = None
        for key in _targets:
            if values is None:
                key.value = 0.0
            elif key.name in values:
                key.value = values[key.name]
        for screen in bpy.data.screens:
            for area in screen.areas:
                if area.type == "VIEW_3D":
                    area.tag_redraw()

    def stop_receiver():
        global _socket, _running, _last_packet
        _running = False
        if _socket is not None:
            _socket.close()
            _socket = None
        _last_packet = None
        apply_controls(None)
        set_status("Stopped")

    def receive_tick():
        global _last_packet
        if not _running or _socket is None:
            return None
        latest = None
        warning = False
        received = False
        try:
            # Drain queued frames; use only the latest to avoid a growing lag.
            for _ in range(128):
                try:
                    packet, _address = _socket.recvfrom(MAX_PACKET_BYTES + 1)
                except BlockingIOError:
                    break
                received = True
                latest = parse_packet(packet) if len(packet) <= MAX_PACKET_BYTES else None
                warning = has_large_roll_warning(packet) if latest is not None else False
        except OSError as error:
            stop_receiver()
            set_status("Receiver error: " + str(error))
            return None
        if received:
            _last_packet = time.monotonic()
            if latest is not None:
                apply_controls(latest)
                missing = any(key.name in EYE_NAMES + JAW_NAMES + LIP_NAMES + BROW_NAMES and key.name not in latest for key in _targets)
                if warning:
                    set_status("Tracking: large roll (review)" + ("; missing scores held" if missing else ""))
                else:
                    set_status("Tracking: optional scores missing (held)" if missing else "Live tracking")
            else:
                set_status("Tracking lost: pose frozen")
        elif _last_packet is None:
            set_status("Waiting for camera data")
        elif time.monotonic() - _last_packet > STALE_SECONDS:
            set_status("Camera data stale: pose frozen")
        return 0.05

    def start_receiver():
        global _socket, _running, _targets, _last_packet
        if _running:
            return
        # Each morph may appear on more than one mesh. Blender may also share
        # the same Key data block between objects; de-duplicate by identity.
        targets = {}
        for obj in bpy.context.scene.objects:
            if obj.type == "MESH" and obj.data.shape_keys:
                for key in obj.data.shape_keys.key_blocks:
                    if key.name in NAMES or key.name in EYE_NAMES or key.name in JAW_NAMES or key.name in LIP_NAMES or key.name in BROW_NAMES:
                        targets[key.as_pointer()] = key
        matched = {key.name for key in targets.values()}
        if not set(NAMES).issubset(matched):
            raise RuntimeError("Missing Maria shape keys: " + ", ".join(sorted(set(NAMES) - matched)))
        receiver = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            receiver.bind(("127.0.0.1", PORT))
            receiver.setblocking(False)
        except Exception:
            receiver.close()
            raise
        _socket, _targets, _last_packet, _running = receiver, list(targets.values()), None, True
        apply_controls(None)
        set_status("Waiting for camera data")
        if not bpy.app.timers.is_registered(receive_tick):
            bpy.app.timers.register(receive_tick, first_interval=0.05)

    class FACEKEY_OT_start(bpy.types.Operator):
        bl_idname = "facekey.live_start"
        bl_label = "Start FaceKey Receiver"
        def execute(self, context):
            try:
                start_receiver()
            except (OSError, RuntimeError) as error:
                set_status(str(error))
                self.report({"ERROR"}, str(error))
                return {"CANCELLED"}
            return {"FINISHED"}

    class FACEKEY_OT_stop(bpy.types.Operator):
        bl_idname = "facekey.live_stop"
        bl_label = "Stop FaceKey Receiver"
        def execute(self, context):
            stop_receiver()
            return {"FINISHED"}

    class FACEKEY_PT_live(bpy.types.Panel):
        bl_label = "FaceKey Live Preview"
        bl_idname = "FACEKEY_PT_live"
        bl_space_type = "VIEW_3D"
        bl_region_type = "UI"
        bl_category = "FaceKey"
        def draw(self, context):
            layout = self.layout
            layout.label(text=_status, icon="CHECKMARK" if _status == "Live tracking" else "ERROR")
            layout.label(text="Experimental facial response")
            layout.prop(context.scene, "facekey_expression_gain", text="Expression gain")
            layout.prop(context.scene, "facekey_blink_gain", text="Blink gain")
            layout.prop(context.scene, "facekey_eye_gain", text="Gaze gain")
            layout.prop(context.scene, "facekey_brow_gain", text="Brow gain")
            layout.prop(context.scene, "facekey_jaw_gain", text="Mouth opening gain")
            layout.prop(context.scene, "facekey_lip_gain", text="Lip gap gain")
            layout.label(text="Visual gain, not calibration")
            layout.operator("facekey.live_stop" if _running else "facekey.live_start")

    def draw_status():
        # Keep tracking loss visible even if the FaceKey sidebar tab is closed.
        region = bpy.context.region
        if region is None:
            return
        font = 0
        blf.position(font, 20, region.height - 45, 0)
        blf.size(font, 18)
        if _status == "Live tracking":
            blf.color(font, 0.25, 1.0, 0.35, 1.0)
        else:
            blf.color(font, 1.0, 0.35, 0.2, 1.0)
        blf.draw(font, "FaceKey: " + _status)
        blf.position(font, 20, region.height - 68, 0)
        blf.size(font, 14)
        blf.color(font, 1.0, 1.0, 1.0, 1.0)
        blf.draw(font, "Adjust response: N panel > FaceKey")

    def prepare_view():
        # The experimental scene is a full character; frame its head for a
        # useful first live test without changing mesh or animation data.
        # Background Blender has no viewport to configure and can expose a
        # smaller shading enum than the interactive application.
        if bpy.app.background:
            return
        # Workbench scenes do not offer material-preview shading. The avatar
        # needs material alpha for its eyes; change the in-memory preview only.
        if bpy.context.scene.render.engine == "BLENDER_WORKBENCH":
            try:
                bpy.context.scene.render.engine = "BLENDER_EEVEE_NEXT"
            except TypeError:
                bpy.context.scene.render.engine = "BLENDER_EEVEE"
        heads = [(obj, bone) for obj in bpy.context.scene.objects if obj.type == "ARMATURE"
                 for bone in obj.data.bones if bone.name.lower().split(":")[-1] == "head"]
        try:
            distance = float(bpy.context.scene.get("facekey_view_distance", 0.55))
            if not math.isfinite(distance) or not 0 < distance < 1000:
                distance = 0.55
        except (ValueError, TypeError):
            distance = 0.55
        for screen in bpy.data.screens:
            for area in screen.areas:
                if area.type != "VIEW_3D":
                    continue
                view = area.spaces.active
                view.show_region_ui = True
                # Remove selection outlines and rig helper shapes from the
                # face preview. The viewport overlay toggle can restore them.
                view.overlay.show_overlays = False
                if heads and view.region_3d is not None:
                    armature, head = heads[0]
                    view.region_3d.view_location = armature.matrix_world @ head.head_local
                    view.region_3d.view_rotation = Euler((math.pi / 2, 0, 0), "XYZ").to_quaternion()
                    view.region_3d.view_distance = distance
                    view.region_3d.view_perspective = "ORTHO"
                    view.shading.type = "MATERIAL"

    def main():
        global PORT, _overlay
        ready_file = None
        if "--" in sys.argv:
            args = sys.argv[sys.argv.index("--") + 1:]
            if args:
                PORT = int(args[0])
                if not 1 <= PORT <= 65535:
                    raise ValueError("Port must be between 1 and 65535")
            if len(args) > 1:
                ready_file = Path(args[1])
            if len(args) > 2:
                raise ValueError("Expected optional port and readiness file")
        for cls in (FACEKEY_OT_start, FACEKEY_OT_stop, FACEKEY_PT_live):
            bpy.utils.register_class(cls)
        bpy.types.Scene.facekey_expression_gain = bpy.props.FloatProperty(
            name="Expression gain", description="Visual multiplier for the experimental facial scores",
            default=3.0, min=0.0, max=10.0, soft_min=0.0, soft_max=6.0,
        )
        bpy.types.Scene.facekey_eye_gain = bpy.props.FloatProperty(
            name="Gaze gain", description="Visual multiplier for experimental gaze scores",
            default=1.0, min=0.0, max=5.0, soft_min=0.0, soft_max=3.0,
        )
        bpy.types.Scene.facekey_blink_gain = bpy.props.FloatProperty(
            name="Blink gain", description="Visual multiplier for experimental eyelid-closure scores",
            default=1.5, min=0.0, max=5.0, soft_min=0.0, soft_max=3.0,
        )
        bpy.types.Scene.facekey_brow_gain = bpy.props.FloatProperty(
            name="Brow gain", description="Visual multiplier for experimental eyebrow scores",
            default=1.0, min=0.0, max=5.0, soft_min=0.0, soft_max=3.0,
        )
        bpy.types.Scene.facekey_jaw_gain = bpy.props.FloatProperty(
            name="Mouth opening gain", description="Visual multiplier for an optional experimental mouth-opening score",
            default=1.0, min=0.0, max=5.0, soft_min=0.0, soft_max=3.0,
        )
        bpy.types.Scene.facekey_lip_gain = bpy.props.FloatProperty(
            name="Lip gap gain", description="Visual multiplier for the projected inner-lip gap proxy",
            default=1.0, min=0.0, max=5.0, soft_min=0.0, soft_max=3.0,
        )
        _overlay = bpy.types.SpaceView3D.draw_handler_add(draw_status, (), "WINDOW", "POST_PIXEL")
        try:
            start_receiver()
            result = {"ready": True, "port": PORT}
            print(f"FaceKey live preview listening on 127.0.0.1:{PORT}")
        except Exception as error:
            # Do not leave the launcher waiting indefinitely if setup fails
            # for an unexpected reason (for example, an unsupported rig).
            try:
                stop_receiver()
            except Exception as cleanup_error:
                print("FaceKey receiver cleanup failed:", cleanup_error)
            set_status(str(error))
            result = {"ready": False, "port": PORT, "error": str(error)}
            print("FaceKey live preview could not start:", error)
        if ready_file is not None:
            try:
                write_readiness(ready_file, result)
            except OSError as error:
                print("FaceKey could not write readiness file:", error)

        # Viewport configuration is optional and can be slow or unavailable
        # on some Blender builds/GPUs. Complete the receiver handshake first so
        # it cannot prevent the launcher from starting the camera.
        try:
            prepare_view()
        except Exception as error:
            print("FaceKey could not prepare the Blender viewport:", error)

    def write_readiness(path, document):
        # Publish atomically so the launcher never observes partial JSON.
        temporary = path.with_name(path.name + ".tmp")
        try:
            temporary.write_text(json.dumps(document), encoding="utf-8")
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)

    if __name__ == "__main__":
        main()
