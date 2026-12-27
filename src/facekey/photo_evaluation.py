"""Analyze still photographs locally for exploratory rig comparisons.

The results are model estimates and projected image-space proxies, not labels
or accuracy scores. Photographs are not timestamped video frames.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from facekey.geometry.measurements import DEFAULT_LIP_GAP_FULL_SCALE, measure_landmarks
from facekey.live_capture import BROW_CONTROL_NAMES, CONTROL_NAMES, EYE_CONTROL_NAMES, make_packet
from facekey.tracking.detector import FaceDetector
from facekey.tracking.topology import LEFT_EYE, RIGHT_EYE

RIG_CONTROLS = (*CONTROL_NAMES, "jawOpen", "lipSeparation", *EYE_CONTROL_NAMES, *BROW_CONTROL_NAMES)


def eye_apertures(points, width: int, height: int) -> dict[str, float] | None:
    """Approximate 2D eyelid gaps, normalized by interocular corner distance.

    MediaPipe indices 159/145 and 386/374 are eyelid points; the denominator
    uses the same 33/263 reference as the laboratory. This is not an anatomical
    measurement, and occlusion or a stylized rendered face can invalidate it.
    """
    try:
        xy = np.asarray(points, dtype=float)[:, :2] * [width, height]
        indices = [RIGHT_EYE, LEFT_EYE, 159, 145, 386, 374]
        if width <= 0 or height <= 0 or xy.shape[0] <= max(indices) or not np.isfinite(xy[indices]).all():
            return None
        scale = float(np.linalg.norm(xy[LEFT_EYE] - xy[RIGHT_EYE]))
        if scale < 1.0:
            return None
        return {"right_eye_gap": float(np.linalg.norm(xy[159] - xy[145]) / scale),
                "left_eye_gap": float(np.linalg.norm(xy[386] - xy[374]) / scale)}
    except (TypeError, ValueError, IndexError):
        return None


def analyze_photo(path: Path, detector: FaceDetector,
                  lip_gap_full_scale: float = DEFAULT_LIP_GAP_FULL_SCALE) -> dict:
    """Return a face estimate or explicit absence, without inventing labels."""
    result = {"image": str(path.resolve()), "width_pixels": None, "height_pixels": None,
              "status": "image_error", "landmarks_normalized": None, "blendshape_scores": None,
              "controls": None, "raw_image_measurements": None, "normalized_image_measurements": None,
              "lip_gap_mapping": None, "roll_degrees": None, "review_flags": None}
    try:
        with Image.open(path) as image:
            rgb = np.asarray(ImageOps.exif_transpose(image).convert("RGB"), dtype=np.uint8)
    except (OSError, ValueError) as error:
        result["error"] = str(error)
        return result
    height, width = rgb.shape[:2]
    result.update(width_pixels=width, height_pixels=height, status="no_face")
    try:
        found = detector.detect(rgb)
    except (RuntimeError, ValueError) as error:
        result.update(status="detection_error", error=str(error))
        return result
    if found is None:
        return result
    measurements = measure_landmarks(found.landmarks, width, height)
    packet = make_packet(found, 0, 0.0, width=width, height=height,
                         lip_gap_full_scale=lip_gap_full_scale)
    scores = {str(k): float(v) for k, v in found.blendshapes.items() if np.isfinite(v)}
    controls = {name: packet["controls"][name] for name in RIG_CONTROLS}
    landmarks = [[float(value) if np.isfinite(value) else None for value in point]
                 for point in found.landmarks]
    result.update(status="detected" if measurements.tracking_valid else "invalid_geometry",
                  landmarks_normalized=landmarks, blendshape_scores=scores,
                  controls=controls,
                  lip_gap_mapping=packet["image_measurements"],
                  roll_degrees=packet["image_measurements"]["roll_degrees"],
                  review_flags=packet["image_measurements"]["review_flags"],
                  raw_image_measurements=measurements.raw if measurements.tracking_valid else None,
                  normalized_image_measurements=measurements.normalized if measurements.tracking_valid else None)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("images", nargs="+", type=Path, help="Local image paths")
    parser.add_argument("--model", required=True, type=Path, help="Existing Face Landmarker task file")
    parser.add_argument("--output", required=True, type=Path, help="New JSON result file")
    parser.add_argument("--lip-gap-full-scale", type=float, default=DEFAULT_LIP_GAP_FULL_SCALE,
                        help="2D lip gap / eye-corner distance mapped to control 1 (default: 0.30; not calibrated)")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Output exists; choose a new result file")
    if not math.isfinite(args.lip_gap_full_scale) or args.lip_gap_full_scale <= 0:
        parser.error("--lip-gap-full-scale must be finite and positive")
    with FaceDetector(args.model) as detector:
        samples = [analyze_photo(path, detector, args.lip_gap_full_scale) for path in args.images]
    payload = {"schema_version": 1,
               "assumptions": "Single detected face; EXIF orientation applied before MediaPipe IMAGE mode; estimates only. lipSeparation is an uncalibrated image-space proxy, not jaw rotation. Absolute in-plane eye-line roll above 30 degrees is a heuristic review prompt, not an occlusion/confidence label or validity gate. No timestamps or cross-identity accuracy values.",
               "samples": samples}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2, allow_nan=False), encoding="utf-8")
    print(f"Analyzed {len(samples)} photos; {sum(s['status'] == 'detected' for s in samples)} had valid projected geometry.")


if __name__ == "__main__":
    main()
