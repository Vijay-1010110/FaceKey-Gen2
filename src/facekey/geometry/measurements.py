"""Deterministic, projected 2D measurements of detected face landmarks.

Distances are in pixels and normalized by eye-corner distance; area is in
pixels squared and normalized by its square. The eye line defines an in-plane
coordinate frame. These are projected geometry proxies, not anatomical truth.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np

from facekey.tracking import topology as t


@dataclass
class MeasurementFrame:
    raw: dict[str, float]
    normalized: dict[str, float]
    tracking_valid: bool
    roll_degrees: float | None


# Artistic full-scale value for the experimental lip-separation control. The
# source is a projected 2D gap divided by eye-corner distance; this parameter
# is not an anatomical measurement, jaw angle, or calibrated population norm.
DEFAULT_LIP_GAP_FULL_SCALE = 0.30
# Review prompt only: this threshold does not determine validity or detect
# occlusion, head yaw/pitch, landmark accuracy, or confidence.
LARGE_IN_PLANE_ROLL_REVIEW_DEGREES = 30.0


def in_plane_roll_review_flags(frame: MeasurementFrame | None) -> list[str] | None:
    """Return heuristic review flags, or None when roll is unavailable.

    The roll is the 2D image eye-line angle in degrees, not a full 3D head
    pose. Absence of flags does not certify a measurement as reliable.
    """
    if frame is None or not frame.tracking_valid:
        return None
    roll = frame.roll_degrees
    if isinstance(roll, bool) or not isinstance(roll, (int, float)) or not math.isfinite(roll):
        return None
    return ["large_in_plane_roll"] if abs(roll) > LARGE_IN_PLANE_ROLL_REVIEW_DEGREES else []


def lip_separation_control(frame: MeasurementFrame | None,
                           full_scale: float = DEFAULT_LIP_GAP_FULL_SCALE) -> float | None:
    """Map a valid normalized center lip gap to an experimental 0–1 control.

    ``full_scale`` is the normalized gap corresponding to control value 1.
    Missing, invalid, negative, and nonfinite measurements return ``None``.
    No neutral baseline is inferred and no claim is made about jaw movement.
    Roll alignment and eye-corner normalization do not remove perspective or
    identity effects. The caller must retain raw and normalized measurements.
    """
    if isinstance(full_scale, bool) or not isinstance(full_scale, (int, float)) or not math.isfinite(full_scale) or full_scale <= 0:
        raise ValueError("Lip gap full scale must be finite and positive")
    if frame is None or not frame.tracking_valid:
        return None
    value = frame.normalized.get("mouth_opening_center")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        return None
    return min(1.0, float(value) / float(full_scale))


def measure_landmarks(landmarks: np.ndarray, width: int, height: int) -> MeasurementFrame:
    """Measure MediaPipe normalized landmarks in an unmirrored input image.

    Invalid or degenerate input produces an empty, invalid result. ``tracking_valid``
    means only that the required landmarks are finite and the eye baseline is
    usable; it does not certify detection accuracy or lack of occlusion.
    """
    invalid = MeasurementFrame({}, {}, False, None)
    try:
        points = np.asarray(landmarks, dtype=float)
        if width <= 0 or height <= 0 or points.ndim != 2 or points.shape[1] < 2:
            return invalid
        required = set(t.UPPER_OUTER_LIP + t.UPPER_INNER_LIP + t.LOWER_INNER_LIP + t.LOWER_OUTER_LIP + t.REFERENCE_POINTS)
        if points.shape[0] <= max(required) or not np.isfinite(points[list(required), :2]).all():
            return invalid
        xy = points[:, :2] * np.array([width, height], dtype=float)
        right, left = xy[t.RIGHT_EYE], xy[t.LEFT_EYE]
        eye_vector = left - right
        scale = float(np.linalg.norm(eye_vector))
        if scale < 1.0:
            return invalid
        x_axis = eye_vector / scale
        y_axis = np.array([-x_axis[1], x_axis[0]])
        origin = (right + left) / 2
        local = np.column_stack(((xy - origin) @ x_axis, (xy - origin) @ y_axis))
        upper = local[list(t.UPPER_INNER_LIP)]
        lower = local[list(t.LOWER_INNER_LIP)]
        gaps = np.maximum(0.0, lower[:, 1] - upper[:, 1])
        polygon = np.concatenate((upper, lower[::-1]))
        # Shoelace projected area; it assumes a non-self-intersecting contour.
        area = abs(float(np.dot(polygon[:, 0], np.roll(polygon[:, 1], -1)) -
                         np.dot(polygon[:, 1], np.roll(polygon[:, 0], -1)))) / 2
        def curvature(indices: tuple[int, ...]) -> float:
            contour = local[list(indices)]
            # Central contour point minus the midpoint of the corner chord.
            return float(contour[len(contour) // 2, 1] - (contour[0, 1] + contour[-1, 1]) / 2)

        raw = {
            "mouth_width": float(np.linalg.norm(local[t.LEFT_MOUTH_CORNER] - local[t.RIGHT_MOUTH_CORNER])),
            "mouth_opening_center": float(gaps[5]),
            "mouth_opening_max": float(np.max(gaps)),
            "mouth_opening_area": area,
            "upper_lip_height": max(0.0, float(local[13, 1] - local[0, 1])),
            "lower_lip_height": max(0.0, float(local[17, 1] - local[14, 1])),
            # Point pairs near the subject's left/right side, not the corners.
            "lip_separation_left": float(gaps[8]),
            "lip_separation_right": float(gaps[2]),
            "lip_asymmetry": float(gaps[8] - gaps[2]),
            "upper_lip_curvature": curvature(t.UPPER_OUTER_LIP),
            "lower_lip_curvature": curvature(t.LOWER_OUTER_LIP),
            "chin_x": float(local[t.CHIN, 0]),
            "chin_y": float(local[t.CHIN, 1]),
            "mouth_corner_left_x": float(local[t.LEFT_MOUTH_CORNER, 0]),
            "mouth_corner_left_y": float(local[t.LEFT_MOUTH_CORNER, 1]),
            "mouth_corner_right_x": float(local[t.RIGHT_MOUTH_CORNER, 0]),
            "mouth_corner_right_y": float(local[t.RIGHT_MOUTH_CORNER, 1]),
        }
        normalized = {key: value / (scale * scale if key == "mouth_opening_area" else scale)
                      for key, value in raw.items()}
        return MeasurementFrame(raw, normalized, True, math.degrees(math.atan2(eye_vector[1], eye_vector[0])))
    except (TypeError, ValueError, IndexError):
        return invalid
