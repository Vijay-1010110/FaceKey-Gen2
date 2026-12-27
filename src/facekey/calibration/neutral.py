"""Average valid frames and compare normalized coordinates against neutral."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable
import math

from facekey.geometry.measurements import MeasurementFrame


@dataclass
class NeutralCalibration:
    normalized: dict[str, float]
    frame_count: int

    @classmethod
    def from_frames(cls, frames: Iterable[MeasurementFrame]) -> NeutralCalibration:
        valid = [f for f in frames if f.tracking_valid and f.normalized]
        if not valid:
            raise ValueError("Select at least one valid tracked frame for calibration.")
        keys = set.intersection(*(set(f.normalized) for f in valid))
        means = {key: sum(f.normalized[key] for f in valid) / len(valid) for key in keys}
        if not means or not all(math.isfinite(x) for x in means.values()):
            raise ValueError("Calibration measurements must be finite.")
        return cls(means, len(valid))

    def delta(self, frame: MeasurementFrame) -> dict[str, float]:
        if not frame.tracking_valid:
            return {}
        return {key: value - self.normalized[key] for key, value in frame.normalized.items()
                if key in self.normalized}

    def to_dict(self) -> dict:
        return {"normalized": dict(self.normalized), "frame_count": self.frame_count}

    @classmethod
    def from_dict(cls, data: dict) -> NeutralCalibration:
        normalized = {str(key): float(value) for key, value in data["normalized"].items()}
        count = int(data["frame_count"])
        if count < 1 or not normalized or not all(math.isfinite(x) for x in normalized.values()):
            raise ValueError("Invalid neutral calibration.")
        return cls(normalized, count)
