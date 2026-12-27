"""Portable analysis metadata; source videos stay in their original location."""
from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

ANNOTATIONS = ("upper_teeth_visible", "lower_teeth_visible", "tongue_visible",
               "lips_touching", "lips_partially_touching", "lips_completely_closed",
               "tracking_failure", "occlusion", "invalid_frame")
STATES = ("unlabeled", "yes", "no", "uncertain")


@dataclass
class Session:
    video_path: str
    # Values use decoded frame indices, not rounded timestamps.
    frames: dict[int, dict[str, Any]] = field(default_factory=dict)
    annotations: dict[int, dict[str, str]] = field(default_factory=dict)
    calibration: dict[str, Any] | None = None
    analysis: dict[str, Any] = field(default_factory=dict)

    def save(self, path: str | Path) -> None:
        data = {"schema_version": 1, "video_path": self.video_path,
                "frames": self.frames, "annotations": self.annotations,
                "calibration": self.calibration, "analysis": self.analysis}
        Path(path).write_text(json.dumps(data, indent=2, allow_nan=False), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> Session:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if data.get("schema_version") != 1:
            raise ValueError("Unsupported session version")
        return cls(data["video_path"], {int(k): v for k, v in data.get("frames", {}).items()},
                   {int(k): v for k, v in data.get("annotations", {}).items()}, data.get("calibration"), data.get("analysis", {}))

    def annotate(self, start: int, end: int, name: str, state: str) -> None:
        if name not in ANNOTATIONS or state not in STATES or start < 0 or end < start:
            raise ValueError("Invalid annotation or range")
        for i in range(start, end + 1):
            self.annotations.setdefault(i, {})[name] = state

    def export(self, directory: str | Path) -> None:
        target = Path(directory)
        target.mkdir(parents=True, exist_ok=True)
        indices = sorted(self.frames)
        keys = sorted({k for f in self.frames.values() for kind in ("raw", "normalized")
                       for k in f.get(kind, {})})
        columns = ["frame_index", "timestamp_seconds", "pts", "time_base_numerator", "time_base_denominator", "tracking_valid", "roll_degrees"] + [
            f"{kind}.{k}" for kind in ("raw", "normalized") for k in keys]
        with (target / "measurements.csv").open("w", newline="", encoding="utf-8") as out:
            writer = csv.DictWriter(out, fieldnames=columns)
            writer.writeheader()
            for index in indices:
                frame = self.frames[index]
                row = {"frame_index": index, "timestamp_seconds": frame.get("timestamp_seconds"),
                       "pts": frame.get("pts"), "time_base_numerator": frame.get("time_base_numerator"),
                       "time_base_denominator": frame.get("time_base_denominator"),
                       "roll_degrees": frame.get("roll_degrees"), "tracking_valid": frame.get("tracking_valid", False)}
                for kind in ("raw", "normalized"):
                    row.update({f"{kind}.{k}": v for k, v in frame.get(kind, {}).items()})
                writer.writerow(row)
        # NaNs represent absent values, never zero-filled observations.
        arrays: dict[str, Any] = {"frame_index": np.array(indices, dtype=np.int64),
                                  "timestamp_seconds": np.array([self.frames[i].get("timestamp_seconds") if self.frames[i].get("timestamp_seconds") is not None else np.nan for i in indices], dtype=float),
                                  "tracking_valid": np.array([self.frames[i].get("tracking_valid", False) for i in indices], dtype=bool)}
        for key in ("pts", "time_base_numerator", "time_base_denominator"):
            arrays[key] = np.array([self.frames[i].get(key) if self.frames[i].get(key) is not None else 0 for i in indices], dtype=np.int64)
            arrays[key + "_present"] = np.array([self.frames[i].get(key) is not None for i in indices], dtype=bool)
        arrays["roll_degrees"] = np.array([self.frames[i].get("roll_degrees") if self.frames[i].get("roll_degrees") is not None else np.nan for i in indices], dtype=float)
        for kind in ("raw", "normalized"):
            for key in keys:
                arrays[f"{kind}.{key}"] = np.array([self.frames[i].get(kind, {}).get(key, np.nan) for i in indices])
        # Landmarks remain normalized MediaPipe coordinates; invalid frames are NaN.
        present = [self.frames[i].get("landmarks") for i in indices if self.frames[i].get("landmarks") is not None]
        if present and all(np.shape(x) == np.shape(present[0]) for x in present):
            shape = np.shape(present[0])
            arrays["landmarks"] = np.array([self.frames[i].get("landmarks") if self.frames[i].get("landmarks") is not None else np.full(shape, np.nan) for i in indices])
        shape_keys = sorted({k for f in self.frames.values() for k in f.get("blendshapes", {})})
        if shape_keys:
            arrays["blendshape_names"] = np.array(shape_keys, dtype=str)
            arrays["blendshapes"] = np.array([[self.frames[i].get("blendshapes", {}).get(k, np.nan) for k in shape_keys] for i in indices])
        np.savez_compressed(target / "measurements.npz", **arrays)
        (target / "metadata.json").write_text(json.dumps({"schema_version": 1, "video_path": self.video_path,
            "timestamp_unit": "seconds", "raw_units": "pixels or pixels squared", "normalized_reference": "interocular distance", "analysis": self.analysis}, indent=2), encoding="utf-8")
        (target / "annotations.json").write_text(json.dumps(self.annotations, indent=2), encoding="utf-8")
        (target / "calibration.json").write_text(json.dumps(self.calibration, indent=2), encoding="utf-8")
