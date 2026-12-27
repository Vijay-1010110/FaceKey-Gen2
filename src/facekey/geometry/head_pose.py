"""Display rotation from MediaPipe canonical face transforms.

Right-handed camera axes are right, up and toward the viewer. The face points
along +Z in the avatar's bind pose. Euler order is Rz(roll) Ry(yaw) Rx(pitch).
All estimates are image-derived. Camera-relative translation is not tracked.
"""
from __future__ import annotations

import math
from statistics import median
from typing import Any

import numpy as np

Angles = tuple[float, float, float]


def head_angles(matrix: Any) -> Angles | None:
    """Return pitch, yaw and roll in degrees, rejecting malformed transforms."""
    if matrix is None:
        return None
    try:
        m = np.asarray(matrix)
        if m.shape != (4, 4) or m.dtype.kind not in "iuf" or not np.isfinite(m).all():
            return None
        if not np.allclose(m[3], [0, 0, 0, 1], atol=1e-5):
            return None
        rotation = m[:3, :3].astype(float)
        lengths = np.linalg.norm(rotation, axis=0)
        if np.any(lengths < 1e-6) or not np.isfinite(lengths).all():
            return None
        rotation /= lengths
        if np.linalg.det(rotation) < .999:
            return None
    except (TypeError, ValueError, OverflowError):
        return None
    r = rotation
    pitch = math.atan2(r[2, 1], r[2, 2])
    yaw = math.atan2(-r[2, 0], math.hypot(r[2, 1], r[2, 2]))
    roll = math.atan2(r[1, 0], r[0, 0])
    angles = math.degrees(pitch), math.degrees(yaw), math.degrees(roll)
    # Reject near-profile singularities and upside-down poses for this rig.
    if any(abs(angle) > 80 for angle in angles):
        return None
    return angles


def display_rotations(times: list[float], estimates: list[Angles | None]) -> list[Angles | None]:
    """Reduce pitch bias and landmark jitter without adding causal playback lag.

    The inspector loads a timeline, so it can use adjacent PTS on both sides.
    Never bridge a missing detection or smooth across a long gap.
    """
    if len(times) != len(estimates):
        raise ValueError("One pose observation is required per timestamp")
    pitches = [a[0] for a in estimates if a is not None]
    center = median(pitches) if len(pitches) >= 12 else 0.
    result: list[Angles | None] = []
    for i, angles in enumerate(estimates):
        if angles is None:
            result.append(None)
            continue
        sums = list(angles)
        weight = 1.
        for j in (i - 1, i + 1):
            if not 0 <= j < len(times) or estimates[j] is None:
                continue
            dt = abs(times[i] - times[j])
            other = estimates[j]
            if dt >= .09 or max(abs(x - y) for x, y in zip(angles, other)) > 12:
                continue
            w = 1. - dt / .09
            weight += w
            for axis in range(3):
                sums[axis] += w * other[axis]
        result.append((sums[0] / weight - center, sums[1] / weight, sums[2] / weight))
    return result
