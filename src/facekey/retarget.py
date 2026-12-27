"""Export experimental, timestamped facial controls from a lab session.

The names correspond to MediaPipe's approximate blendshape scores. They are
passed through directly, without calibration or claims of rig equivalence.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

from facekey.dataset.session import Session


CONTROL_NAMES = (
    "jawOpen", "mouthSmileLeft", "mouthSmileRight", "mouthFrownLeft",
    "mouthFrownRight", "mouthPucker", "mouthFunnel", "eyeBlinkLeft",
    "eyeBlinkRight", "browInnerUp", "browDownLeft", "browDownRight",
)
INVALIDATING_ANNOTATIONS = ("tracking_failure", "occlusion", "invalid_frame")


def _score(value: Any) -> float | None:
    """Return a finite score in its documented range, or explicit absence."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) and 0 <= number <= 1 else None


def _timing_value(value: Any, *, integer: bool = False) -> tuple[int | float | None, str]:
    """Represent malformed timing explicitly instead of inventing a time."""
    if value is None:
        return None, "missing"
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None, "invalid"
    if integer:
        return (value, "present") if isinstance(value, int) else (None, "invalid")
    if not math.isfinite(value):
        return None, "invalid"
    return value, "present"


def build_control_samples(session: Session) -> dict[str, Any]:
    """Convert analyzed frames to named controls without filling missing data.

    Times are the source's presentation timestamps, in seconds, and are not
    shifted to zero. Duplicate, missing and non-monotonic times are retained.
    A 'yes' manual invalidity annotation invalidates all controls for that
    frame. Uncertain annotations remain available in the exported sample for
    the consumer to review.
    """
    samples = []
    for index in sorted(session.frames):
        frame = session.frames[index]
        annotations = session.annotations.get(index, {})
        flags = {name: annotations.get(name, "unlabeled")
                 for name in INVALIDATING_ANNOTATIONS}
        valid = frame.get("tracking_valid") is True and not any(
            value == "yes" for value in flags.values())
        shapes = frame.get("blendshapes") or {}
        timing = {name: _timing_value(frame.get(name), integer=name != "timestamp_seconds")
                  for name in ("timestamp_seconds", "pts", "time_base_numerator", "time_base_denominator")}
        for name in ("time_base_numerator", "time_base_denominator"):
            value, status = timing[name]
            if status == "present" and value is not None and value <= 0:
                timing[name] = (None, "invalid")
        samples.append({
            "frame_index": index,
            **{name: value for name, (value, _) in timing.items()},
            "timing_status": {name: status for name, (_, status) in timing.items()},
            "valid": valid,
            "invalidity_annotations": flags,
            "controls": {name: _score(shapes.get(name)) if valid else None
                         for name in CONTROL_NAMES},
        })
    return {
        "schema_version": 1,
        "time_origin": "source_presentation_timestamps",
        "timestamp_unit": "seconds",
        "description": "Experimental direct MediaPipe blendshape scores; not calibrated or validated rig controls.",
        "controls": list(CONTROL_NAMES),
        "samples": samples,
    }


def export_controls(session: Session, path: str | Path) -> None:
    """Write a JSON bridge file; missing controls and times remain null."""
    Path(path).write_text(json.dumps(build_control_samples(session), indent=2,
                                    allow_nan=False), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", help="Saved .facekey.json lab session")
    parser.add_argument("output", help="Output control JSON path")
    args = parser.parse_args()
    export_controls(Session.load(args.session), args.output)


if __name__ == "__main__":
    main()
