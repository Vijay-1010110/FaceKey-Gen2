"""Optional offline face-crop retry for visual inspection of still photos.

This does not select a result for animation or modify the live tracker. It
records the original, rotated, and crop-retry estimates independently. The
retry is experimental and can fail or produce different, unreliable values.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import PIL
from PIL import Image, ImageDraw, ImageOps

from facekey.geometry.measurements import (DEFAULT_LIP_GAP_FULL_SCALE,
                                           lip_separation_control, measure_landmarks)
from facekey.live_capture import make_packet
from facekey.photo_evaluation import RIG_CONTROLS, analyze_photo
from facekey.tracking.detector import DetectionResult, FaceDetector
from facekey.tracking.topology import LOWER_INNER_LIP, UPPER_INNER_LIP

DEFAULT_CROP_SCALE = 1.9
DEFAULT_OUTPUT_SIZE = 1024


def _estimate(image: Image.Image, detector: FaceDetector, full_scale: float) -> dict[str, Any]:
    """Return estimates in this image's coordinates, including raw pixels."""
    rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
    height, width = rgb.shape[:2]
    result: dict[str, Any] = {
        "width_pixels": width, "height_pixels": height, "status": "no_face",
        "landmarks_normalized": None, "blendshape_scores": None, "controls": None,
        "raw_image_measurements": None, "normalized_image_measurements": None,
        "roll_degrees": None, "review_flags": None, "lip_gap_mapping": None,
    }
    try:
        found: DetectionResult | None = detector.detect(rgb)
    except (RuntimeError, ValueError) as error:
        result.update(status="detection_error", error=str(error))
        return result
    if found is None:
        return result
    measurements = measure_landmarks(found.landmarks, width, height)
    packet = make_packet(found, 0, 0.0, width=width, height=height,
                         lip_gap_full_scale=full_scale)
    result.update(
        status="detected" if measurements.tracking_valid else "invalid_geometry",
        landmarks_normalized=[[float(v) if np.isfinite(v) else None for v in p]
                              for p in found.landmarks],
        blendshape_scores={str(k): float(v) for k, v in found.blendshapes.items()
                           if np.isfinite(v)},
        controls={name: packet["controls"][name] for name in RIG_CONTROLS},
        raw_image_measurements=measurements.raw if measurements.tracking_valid else None,
        normalized_image_measurements=measurements.normalized if measurements.tracking_valid else None,
        roll_degrees=packet["image_measurements"]["roll_degrees"],
        review_flags=packet["image_measurements"]["review_flags"],
        lip_gap_mapping=packet["image_measurements"],
    )
    return result


def _square_bounds(landmarks: Any, width: int, height: int,
                   scale: float) -> tuple[tuple[int, int, int, int], list[float]]:
    """Find an expanded square in rotated-image pixels; it may exceed the image."""
    points = np.asarray(landmarks, dtype=float)
    if points.ndim != 2 or points.shape[1] < 2 or len(points) == 0:
        raise ValueError("Rotated pass did not supply 2D landmarks")
    xy = points[:, :2] * [width, height]
    xy = xy[np.isfinite(xy).all(axis=1)]
    if len(xy) < 2:
        raise ValueError("Not enough finite rotated landmarks for crop")
    low, high = xy.min(axis=0), xy.max(axis=0)
    span = float(np.max(high-low))
    if not math.isfinite(span) or span < 1:
        raise ValueError("Degenerate rotated landmark bounds")
    # Reject implausibly distant model points rather than constructing an
    # unbounded crop. The EXTENT transform below allocates only output_size.
    if span > 4 * max(width, height):
        raise ValueError("Rotated landmark bounds are implausibly large")
    side = max(1, math.ceil(span * scale))
    center = (low + high) / 2
    left, top = math.floor(float(center[0]) - side/2), math.floor(float(center[1]) - side/2)
    return (left, top, left + side, top + side), [float(low[0]), float(low[1]), float(high[0]), float(high[1])]


def diagnose_photo(path: Path, detector: FaceDetector, *, full_scale: float = DEFAULT_LIP_GAP_FULL_SCALE,
                   crop_scale: float = DEFAULT_CROP_SCALE,
                   output_size: int = DEFAULT_OUTPUT_SIZE) -> tuple[dict[str, Any], Image.Image | None]:
    """Return three independent passes and the retry image; do not select one."""
    if not math.isfinite(crop_scale) or not 1 <= crop_scale <= 4:
        raise ValueError("Crop scale must be finite and between 1 and 4")
    if isinstance(output_size, bool) or not isinstance(output_size, int) or not 128 <= output_size <= 2048:
        raise ValueError("Output size must be an integer between 128 and 2048")
    # Configuration must be rejected consistently, even if the image cannot
    # be read or a face is not detected.
    lip_separation_control(None, full_scale)
    original = analyze_photo(path, detector, full_scale)
    record: dict[str, Any] = {
        "source_image": str(path.resolve()), "status": "retry_skipped", "original": original,
        "rotated_pass": None, "retry": None, "transform": None,
        "selection": "none; diagnostic estimates require human review",
    }
    roll = original.get("roll_degrees")
    if original.get("status") != "detected" or not isinstance(roll, (int, float)) or not math.isfinite(roll):
        record["reason"] = "original detection or finite 2D eye-line roll unavailable"
        return record, None
    try:
        with Image.open(path) as im:
            image = ImageOps.exif_transpose(im).convert("RGB")
        # PIL positive angles are counter-clockwise; the eye-line angle is
        # measured in image coordinates with y increasing downwards, so the
        # same numeric angle makes the eye line approximately horizontal.
        rotated = image.rotate(float(roll), resample=Image.Resampling.NEAREST,
                               expand=True, fillcolor=(255, 255, 255))
        rotated_pass = _estimate(rotated, detector, full_scale)
        record["rotated_pass"] = rotated_pass
        transform = {"exif_orientation": "applied before detection and rotation",
                     "source_size_after_exif_pixels": list(image.size),
                     "rotation_ccw_degrees": float(roll), "rotation_expand": True,
                     "rotation_resampling": "Pillow NEAREST", "fill_rgb": [255, 255, 255],
                     "rotated_size_pixels": list(rotated.size), "crop_scale": crop_scale,
                     "bbox_rotated_xyxy_pixels": None, "crop_box_rotated_xyxy_pixels": None,
                     "output_size_pixels": [output_size, output_size],
                     "crop_resize": "Pillow EXTENT / BICUBIC; outside image filled white",
                     "pillow_version": PIL.__version__}
        record["transform"] = transform
        if rotated_pass["status"] != "detected":
            record.update(status="retry_skipped", reason="rotated pass has no usable projected geometry")
            return record, None
        box, bbox = _square_bounds(rotated_pass["landmarks_normalized"], rotated.width, rotated.height, crop_scale)
        transform["bbox_rotated_xyxy_pixels"] = bbox
        transform["crop_box_rotated_xyxy_pixels"] = list(box)
        retry_image = rotated.transform((output_size, output_size), Image.Transform.EXTENT,
                                        box, resample=Image.Resampling.BICUBIC,
                                        fillcolor=(255, 255, 255))
        retry = _estimate(retry_image, detector, full_scale)
        record["retry"] = retry
        record["status"] = "retry_completed" if retry["status"] == "detected" else "retry_failed"
        if retry["status"] != "detected":
            record["reason"] = "crop retry has no usable projected geometry"
        return record, retry_image
    except (OSError, ValueError, IndexError) as error:
        record.update(status="retry_error", reason=str(error))
        return record, None


def _annotated(image: Image.Image, sample: dict[str, Any] | None) -> Image.Image:
    """Draw model-estimated lip points on a copy; no labels are corrected."""
    out = image.copy()
    points = (sample or {}).get("landmarks_normalized")
    if not points:
        return out
    draw = ImageDraw.Draw(out)
    def xy(index: int) -> tuple[float, float] | None:
        try:
            x, y = points[index][:2]
            if x is None or y is None or not math.isfinite(x) or not math.isfinite(y):
                return None
            return x*out.width, y*out.height
        except (IndexError, TypeError, ValueError):
            return None
    for indices, color in ((UPPER_INNER_LIP, "yellow"), (LOWER_INNER_LIP, "magenta")):
        line = [xy(index) for index in indices]
        if all(point is not None for point in line):
            draw.line(line, fill=color, width=3)
    for index, color in ((13, "red"), (14, "blue")):
        point = xy(index)
        if point is not None:
            x, y = point
            draw.ellipse((x-5, y-5, x+5, y+5), fill=color)
            draw.text((x+7, y-8), str(index), fill=color)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("images", nargs="+", type=Path, help="Local still images")
    parser.add_argument("--model", type=Path, required=True, help="Existing local Face Landmarker .task")
    parser.add_argument("--output", type=Path, required=True, help="New JSON result path")
    parser.add_argument("--image-dir", type=Path, help="Optional NEW directory for retry crops and overlays")
    parser.add_argument("--crop-scale", type=float, default=DEFAULT_CROP_SCALE)
    parser.add_argument("--output-size", type=int, default=DEFAULT_OUTPUT_SIZE)
    parser.add_argument("--lip-gap-full-scale", type=float, default=DEFAULT_LIP_GAP_FULL_SCALE)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Output exists; choose a new JSON path")
    if args.image_dir and args.image_dir.exists():
        parser.error("Image output directory exists; choose a new directory")
    if not math.isfinite(args.crop_scale) or not 1 <= args.crop_scale <= 4:
        parser.error("--crop-scale must be between 1 and 4")
    if not 128 <= args.output_size <= 2048:
        parser.error("--output-size must be between 128 and 2048")
    if not math.isfinite(args.lip_gap_full_scale) or args.lip_gap_full_scale <= 0:
        parser.error("--lip-gap-full-scale must be finite and positive")
    if args.image_dir:
        args.image_dir.mkdir(parents=True)
    samples = []
    with FaceDetector(args.model) as detector:
        for index, path in enumerate(args.images):
            sample, retry_image = diagnose_photo(path, detector, full_scale=args.lip_gap_full_scale,
                                                crop_scale=args.crop_scale, output_size=args.output_size)
            if args.image_dir and retry_image is not None:
                crop = args.image_dir / f"retry_{index:02d}.png"
                overlay = args.image_dir / f"retry_{index:02d}_landmarks.png"
                retry_image.save(crop)
                _annotated(retry_image, sample.get("retry")).save(overlay)
                sample["derived_images"] = {"crop": str(crop.resolve()), "landmark_overlay": str(overlay.resolve()),
                                            "changes": "EXIF orientation, rotation, square crop, resizing, and optional landmark overlay"}
            samples.append(sample)
    payload = {
        "schema_version": 1,
        "purpose": "Optional offline diagnostic only; no pass is automatically selected or sent to a rig.",
        "limitations": "All landmarks, scores, and projected measurements are estimates. The original and retry use different pixel coordinate frames; compare normalized proxies cautiously. Rotation, padding and crop can introduce errors. No occlusion/confidence validation or jaw-angle inference is performed.",
        "samples": samples,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2, allow_nan=False), encoding="utf-8")
    print(f"Completed {sum(s['status'] == 'retry_completed' for s in samples)} of {len(samples)} optional retries; no automatic result selection.")


if __name__ == "__main__":
    main()
