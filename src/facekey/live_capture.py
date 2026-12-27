"""Local webcam-to-Blender test bridge for experimental facial controls.

Run explicitly with ``python -m facekey.live_capture --model assets/face_landmarker.task``.
Mouth, brow and optional eye scores, an image-space lip-gap proxy, and status
metadata are sent over localhost UDP; images and landmarks stay in this
process. The displayed image is mirrored, while inference is unmirrored.
"""
from __future__ import annotations

import argparse
import json
import math
import socket
import sys
import time
from pathlib import Path
from typing import Mapping

from facekey.geometry.measurements import (DEFAULT_LIP_GAP_FULL_SCALE,
                                           in_plane_roll_review_flags,
                                           lip_separation_control, measure_landmarks)
from facekey.tracking.detector import DetectionResult, FaceDetector

CONTROL_NAMES = ("mouthSmileLeft", "mouthSmileRight", "mouthFrownLeft", "mouthFrownRight")
EYE_CONTROL_NAMES = (
    "eyeBlinkLeft", "eyeBlinkRight",
    "eyeLookInLeft", "eyeLookOutLeft", "eyeLookUpLeft", "eyeLookDownLeft",
    "eyeLookInRight", "eyeLookOutRight", "eyeLookUpRight", "eyeLookDownRight",
)
BROW_CONTROL_NAMES = ("browInnerUp", "browDownLeft", "browDownRight",
                      "browOuterUpLeft", "browOuterUpRight")
HOST = "127.0.0.1"
DEFAULT_PORT = 8765
WINDOW = "FaceKey live camera - Q to quit"


def make_packet(result: DetectionResult | None, sequence: int, elapsed_seconds: float,
                reason: str | None = None, *, width: int | None = None,
                height: int | None = None,
                lip_gap_full_scale: float = DEFAULT_LIP_GAP_FULL_SCALE) -> dict:
    """Prepare a small packet; absent, non-finite and out-of-range scores stay null.

    ``valid`` requires a detected face and all four smile/frown scores. Jaw and
    eye scores are optional; missing values do not invalidate those controls.
    The receiver holds the last pose when invalid; null is not measured neutral.
    Elapsed time is monotonic process time, not a video presentation timestamp.

    ``lipSeparation`` is a separate artistic control derived from the 2D center
    inner-lip gap, not the blendshape ``jawOpen`` or a jaw-rotation estimate.
    Raw pixels and the interocular-normalized source remain in the packet.
    A large in-plane roll is only a review cue; it does not determine validity,
    detect occlusion, or certify unflagged estimates as reliable.
    """
    scores: Mapping[str, object] = result.blendshapes if result is not None else {}
    controls: dict[str, float | None] = {}
    for name in (*CONTROL_NAMES, "jawOpen", *EYE_CONTROL_NAMES, *BROW_CONTROL_NAMES):
        value = scores.get(name)
        if (isinstance(value, (int, float)) and not isinstance(value, bool)
                and math.isfinite(value) and 0 <= value <= 1):
            controls[name] = float(value)
        else:
            controls[name] = None
    # A geometrically usable measurement is optional: no face, missing image
    # dimensions, degenerate eye baseline, or invalid landmarks remain null.
    # Validate the user's scaling configuration even when no face is present.
    lip_separation_control(None, lip_gap_full_scale)
    size_ok = (isinstance(width, int) and not isinstance(width, bool) and width > 0
               and isinstance(height, int) and not isinstance(height, bool) and height > 0)
    measurements = None
    if result is None:
        geometry_status = "no_face"
    elif not size_ok:
        geometry_status = "missing_or_invalid_image_size"
    else:
        measurements = measure_landmarks(result.landmarks, width, height)
        geometry_status = "valid" if measurements.tracking_valid else "invalid_geometry"
    controls["lipSeparation"] = lip_separation_control(measurements, lip_gap_full_scale)
    valid = result is not None and all(controls[name] is not None for name in CONTROL_NAMES)
    return {"version": 1, "sequence": sequence, "elapsed_seconds": elapsed_seconds,
            "valid": valid, "reason": reason or ("ok" if valid else "tracking_or_scores_missing"),
            "controls": controls,
            "image_measurements": {
                "status": geometry_status,
                "image_width_pixels": width if size_ok else None,
                "image_height_pixels": height if size_ok else None,
                "mouth_opening_center_pixels": measurements.raw.get("mouth_opening_center") if measurements and measurements.tracking_valid else None,
                "mouth_opening_center_interocular": measurements.normalized.get("mouth_opening_center") if measurements and measurements.tracking_valid else None,
                "lip_gap_full_scale_interocular": float(lip_gap_full_scale),
                "roll_degrees": measurements.roll_degrees if measurements and measurements.tracking_valid else None,
                "review_flags": in_plane_roll_review_flags(measurements),
            }}


def _send(sock: socket.socket, port: int, packet: dict) -> None:
    sock.sendto(json.dumps(packet, allow_nan=False, separators=(",", ":")).encode("utf-8"),
                (HOST, port))


def run(model: str | Path, camera: int = 0, port: int = DEFAULT_PORT,
        show_landmarks: bool = True, backend: str = "auto",
        lip_gap_full_scale: float = DEFAULT_LIP_GAP_FULL_SCALE) -> None:
    """Capture sequential frames until Q/window close; never save or upload frames."""
    lip_separation_control(None, lip_gap_full_scale)  # reject invalid settings before opening a device
    # Import here so packet conversion can be used without camera dependencies.
    import cv2

    start = time.monotonic()
    sequence = 0
    capture = None
    window_created = False
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        try:
            # Fail before opening the camera if the local model cannot be loaded.
            with FaceDetector(model) as detector:
                # DirectShow is the default on Windows; --backend any lets
                # OpenCV select a different system backend if needed.
                api = cv2.CAP_DSHOW if backend == "dshow" or (backend == "auto" and sys.platform == "win32") else cv2.CAP_ANY
                capture = cv2.VideoCapture(camera, api)
                if not capture.isOpened():
                    raise RuntimeError(f"Could not open camera {camera}. Check access and --camera.")
                cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
                window_created = True
                while True:
                    ok, bgr = capture.read()
                    if not ok or bgr is None:
                        raise RuntimeError("Camera stopped providing frames.")
                    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                    found = detector.detect(rgb)
                    h, w = bgr.shape[:2]
                    packet = make_packet(found, sequence, time.monotonic() - start,
                                         width=w, height=h, lip_gap_full_scale=lip_gap_full_scale)
                    sequence += 1
                    _send(sock, port, packet)

                    # Flip only for a familiar mirror view. Detector input and named
                    # scores remain unflipped, avoiding a hidden left/right swap.
                    preview = cv2.flip(bgr, 1)
                    h, w = preview.shape[:2]
                    if show_landmarks and found is not None:
                        for x, y, _ in found.landmarks:
                            if math.isfinite(x) and math.isfinite(y) and 0 <= x < 1 and 0 <= y < 1:
                                cv2.circle(preview, (w - 1 - int(x * w), int(y * h)), 1, (50, 220, 100), -1)
                    flags = packet["image_measurements"]["review_flags"]
                    label = ("Tracking - review large image roll" if flags
                             else "Tracking") if packet["valid"] else "No complete tracking - pose held"
                    label_color = (30, 190, 255) if packet["valid"] and flags else ((40, 230, 40) if packet["valid"] else (40, 80, 255))
                    cv2.putText(preview, label, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, .55, label_color, 2)
                    cv2.putText(preview, "Mirrored preview | Q: quit | L: landmarks", (10, 48), cv2.FONT_HERSHEY_SIMPLEX, .45, (255, 255, 255), 1)
                    for i, name in enumerate((*CONTROL_NAMES, "jawOpen", "lipSeparation", "eyeBlinkLeft", "eyeBlinkRight")):
                        value = packet["controls"][name]
                        text = f"{name}: {value:.2f}" if value is not None else f"{name}: missing"
                        cv2.putText(preview, text, (10, 70 + 20 * i), cv2.FONT_HERSHEY_SIMPLEX, .45, (255, 255, 255), 1)
                    eye_count = sum(packet["controls"][name] is not None for name in EYE_CONTROL_NAMES)
                    cv2.putText(preview, f"Optional eye scores: {eye_count}/{len(EYE_CONTROL_NAMES)}", (10, 230), cv2.FONT_HERSHEY_SIMPLEX, .45, (255, 255, 255), 1)
                    cv2.imshow(WINDOW, preview)
                    key = cv2.waitKey(1) & 0xFF
                    if key in (ord("q"), ord("Q"), 27):
                        break
                    if key in (ord("l"), ord("L")):
                        show_landmarks = not show_landmarks
                    if cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                        break
        finally:
            # The receiver also has a timeout for crashes and dropped packets.
            try:
                _send(sock, port, make_packet(None, sequence, time.monotonic() - start, "stopped",
                                               lip_gap_full_scale=lip_gap_full_scale))
            finally:
                if capture is not None:
                    capture.release()
                if window_created:
                    cv2.destroyAllWindows()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, help="Path to an existing MediaPipe Face Landmarker .task model")
    parser.add_argument("--camera", type=int, default=0, help="OpenCV camera index (default: 0)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="Local Blender UDP port (default: 8765)")
    parser.add_argument("--no-landmarks", action="store_true", help="Hide landmark dots initially")
    parser.add_argument("--backend", choices=("auto", "dshow", "any"), default="auto",
                        help="Camera backend: auto uses DirectShow on Windows; any lets OpenCV choose")
    parser.add_argument("--lip-gap-full-scale", type=float, default=DEFAULT_LIP_GAP_FULL_SCALE,
                        help="2D lip gap / eye-corner distance mapped to control 1 (default: 0.30; not calibrated)")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if args.camera < 0:
        parser.error("--camera must be non-negative")
    if not math.isfinite(args.lip_gap_full_scale) or args.lip_gap_full_scale <= 0:
        parser.error("--lip-gap-full-scale must be finite and positive")
    try:
        run(args.model, args.camera, args.port, not args.no_landmarks, args.backend, args.lip_gap_full_scale)
    except (OSError, RuntimeError, FileNotFoundError) as exc:
        parser.exit(1, f"FaceKey live capture: {exc}\n")


if __name__ == "__main__":
    main()
