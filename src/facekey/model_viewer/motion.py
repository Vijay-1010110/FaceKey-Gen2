"""Presentation-time filtering for recorded clips. Never edit a source observation."""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from facekey.model_viewer.response import avatar_response


def _observed(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 1


def _cuts(frames: list[dict], times: np.ndarray) -> np.ndarray:
    """Separate timing discontinuities, large scale jumps and rapid viewpoint cuts."""
    cuts = np.r_[True, np.diff(times) > .150]
    previous = None
    for i, frame in enumerate(frames):
        if frame.get("timing_break"):
            cuts[i] = True
        if not frame["valid"]:
            continue
        if previous is not None:
            a, b = frames[previous], frame
            if a.get("head") is not None and b.get("head") is not None:
                if max(abs(x-y) for x, y in zip(a["head"], b["head"])) > 15:
                    cuts[i] = True
            sa, sb = a.get("eye_span"), b.get("eye_span")
            if sa and sb and not .75 < sa / sb < 1.33:
                cuts[i] = True
        previous = i
    return cuts.cumsum()


def _repair(data: np.ndarray, t: np.ndarray, section: np.ndarray, limit: float) -> np.ndarray:
    """Interpolate only internal dropouts bounded by real observations."""
    filled = np.zeros(data.shape, dtype=bool)
    if not limit:
        return filled
    for col in range(data.shape[1]):
        ids = np.flatnonzero(np.isfinite(data[:, col]))
        gaps = np.flatnonzero(np.diff(ids) > 1)
        for k in gaps:
            a, b = ids[k], ids[k+1]
            dt = t[b] - t[a]
            if dt > limit + 1e-9 or section[a] != section[b]:
                continue
            u = (t[a+1:b]-t[a]) / dt
            data[a+1:b, col] = data[a, col] + u * (data[b, col] - data[a, col])
            filled[a+1:b, col] = True
    return filled


def _filter(data: np.ndarray, times: np.ndarray, sections: np.ndarray,
            names: list[str], gap: np.ndarray) -> np.ndarray:
    """Two-sided, edge-aware kernel. All time widths are in seconds."""
    widths, ranges = [], []
    for name in names:
        if name.startswith("eyeBlink"):
            sigma, scale = .028, .16
        elif name.startswith(("jaw", "lip", "mouth")):
            sigma, scale = .042, .19
        else:
            sigma, scale = .060, .22
        widths.append(sigma)
        ranges.append(scale)
    sigma = np.array(widths + [.065]*3)
    scale = np.array(ranges + [4.]*3)
    mouth = [i for i, name in enumerate(names) if name.startswith(("mouth", "lip", "jaw"))]
    total = data.copy()
    weights = np.ones_like(data)
    # A missing channel that could not be filled breaks its own smoothing window.
    continuous = np.isfinite(data)
    for lag in range(1, min(5, len(times))):
        continuous = continuous[:-1] & np.isfinite(data[lag:])
        dt = (times[lag:] - times[:-lag])[:, None]
        delta = data[lag:] - data[:-lag]
        weight = np.exp(-.5 * ((dt / sigma)**2 + (delta / scale)**2))
        same = (sections[lag:] == sections[:-lag]) & (dt[:, 0] <= .16)
        weight[~(continuous & same[:, None])] = 0
        # Protect speech boundaries together so adjacent open vowels do not
        # wash out a brief lip seal. Gap is projected, not a jaw estimate.
        if mouth:
            change = gap[lag:] - gap[:-lag]
            gate = np.exp(-.5*(change/.060)**2)
            gate[(gap[lag:] <= .012) != (gap[:-lag] <= .012)] = 0
            weight[:, mouth] *= np.nan_to_num(gate, nan=1.)[:, None]
        total[lag:] += weight * np.nan_to_num(data[:-lag])
        total[:-lag] += weight * np.nan_to_num(data[lag:])
        weights[lag:] += weight
        weights[:-lag] += weight
    return total / weights


def _tangent(a: np.ndarray, b: np.ndarray, dt_a: float, dt_b: float) -> np.ndarray:
    """Limited harmonic mean of adjacent slopes. Flat at every local extremum."""
    left, right = a / dt_a, b / dt_b
    same = (left * right > 0) & np.isfinite(left) & np.isfinite(right)
    return np.divide(2*left*right, left+right, out=np.zeros_like(left), where=same)


class MotionTrack:
    """A seek-independent visual layer. Columns end in pitch, yaw, roll (degrees)."""

    def __init__(self, frames: list[dict[str, Any]], times: list[float], tuned: bool, gap_ms: int):
        self.times = t = np.asarray(times, dtype=float)
        if (not frames or len(frames) != len(t) or not np.isfinite(t).all()
                or np.any(np.diff(t) <= 0) or not 0 <= gap_ms <= 250):
            raise ValueError("Expected increasing presentation times and gap limit 0–250 ms")
        self.names = sorted({k for f in frames for k in f["held"]})
        cols = {name: j for j, name in enumerate(self.names)}
        self.sections = _cuts(frames, t)
        data = np.full((len(frames), len(cols)+3), np.nan)
        gap = np.full(len(frames), np.nan)
        self.fitted = np.zeros(len(t), bool)
        for i, frame in enumerate(frames):
            if not frame["valid"]:
                continue
            pose = frame["held"]
            if tuned:
                self.fitted[i] = "fitted" in frame
                pose = frame.get("fitted") or avatar_response(pose)
            for key, value in pose.items():
                if key in cols and _observed(frame["raw"].get(key)):
                    data[i, cols[key]] = value
            if frame.get("head") is not None:
                data[i, -3:] = frame["head"]
            measurements = frame.get("source", {}).get("image_measurements")
            if isinstance(measurements, dict):
                value = measurements.get("mouth_opening_center_interocular")
                if _observed(value):
                    gap[i] = value
        # A brief loss of landmark geometry can leave raw scores intact.
        # Avoid switching rigs for a frame and dropping the pitch correction.
        # Longer runs still use the ordinary score-based fallback.
        fitted_ids = np.flatnonzero(self.fitted)
        for k in np.flatnonzero(np.diff(fitted_ids) > 1):
            a, b = fitted_ids[k], fitted_ids[k+1]
            if t[b]-t[a] <= gap_ms/1000 + 1e-9 and self.sections[a] == self.sections[b]:
                common = np.isfinite(data[a, :-3]) & np.isfinite(data[b, :-3])
                data[a+1:b, :-3][:, common] = np.nan
                self.fitted[a+1:b] = True
        self.repaired = _repair(data, t, self.sections, gap_ms / 1000)
        self.bridged = self.repaired.any(axis=1)
        self.connected = np.isfinite(data[1:]) & np.isfinite(data[:-1])
        self.connected[self.sections[1:] != self.sections[:-1]] = False
        filtered = _filter(data, t, self.sections, self.names, gap)
        # Hold the last *displayed* pose over long gaps, including after a seek.
        # A leading missing value stays unavailable until a real observation.
        last = np.maximum.accumulate(np.where(np.isfinite(data), np.arange(len(t))[:, None], -1), axis=0)
        for values in (data, filtered):
            values[:] = np.take_along_axis(values, last, axis=0)
            values[last < 0] = np.nan
        self.base = data
        self.change = filtered - data
        self.fitted = self.fitted[last[:, -1].clip(min=0)]

    def values(self, i: int, strength: float) -> np.ndarray:
        return self.base[i] + strength * self.change[i]

    def pose(self, i: int, strength: float):
        row = self.values(i, strength).tolist()
        return ({k: v for k, v in zip(self.names, row) if math.isfinite(v)},
                tuple(row[-3:]) if math.isfinite(row[-1]) else None)

    def segment(self, i: int, strength: float):
        """Next endpoint and two normalized Hermite tangents. No extrapolation."""
        if not strength or i+1 >= len(self.times) or not self.connected[i].any():
            return None
        t = self.times
        dt = t[i+1]-t[i]
        a, b = self.values(i, strength), self.values(i+1, strength)
        delta = b-a
        m0, m1 = np.zeros_like(a), np.zeros_like(a)
        if i > 0:
            m0 = _tangent(a-self.values(i-1, strength), delta, t[i]-t[i-1], dt) * dt
            m0[~self.connected[i-1]] = 0
        if i+2 < len(t):
            m1 = _tangent(delta, self.values(i+2, strength)-b, dt, t[i+2]-t[i+1]) * dt
            m1[~self.connected[i+1]] = 0
        active = self.connected[i] & (np.abs(delta) > 1e-6)
        return dt, {int(j): (float(b[j]), float(m0[j]), float(m1[j])) for j in np.flatnonzero(active)}
