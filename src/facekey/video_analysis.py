"""Stream a local video's estimated facial controls to timestamped JSONL.

The source video and model stay local. This is an exploratory measurement
export, not ground truth or a trained animation model. Decoded video frames are
processed one at a time; no frame collection is kept in memory.
"""
from __future__ import annotations

import argparse
from fractions import Fraction
import json
import math
from pathlib import Path
import sys
from typing import Mapping

from facekey.geometry.measurements import DEFAULT_LIP_GAP_FULL_SCALE
from facekey.live_capture import make_packet
from facekey.tracking.detector import FaceDetector
from facekey.tracking.topology import EXPRESSION_POINTS
from facekey.video_preview import frames_from_offset


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    converted = float(value)
    return converted if math.isfinite(converted) else None


def apply_visual_adjustments(
    controls: Mapping[str, object],
    gains: Mapping[str, object] | None = None,
    overrides: Mapping[str, object] | None = None,
) -> dict[str, float | None]:
    """Return display weights without changing measurements or filling gaps.

    Manual overrides are explicit [0, 1] weights. Gains multiply valid input
    scores, then clip the visual result; neither operation changes raw data.
    """
    gains = gains or {}
    overrides = overrides or {}
    result: dict[str, float | None] = {}
    for name in set(controls) | set(overrides):
        if name in overrides:
            val = _number(overrides[name])
            if val is None or not 0 <= val <= 1:
                raise ValueError(f"Invalid manual override: {name}")
            result[name] = val
            continue
        value = _number(controls.get(name))
        gain = _number(gains.get(name, 1.0))
        if gain is None or gain < 0:
            raise ValueError(f"Invalid gain: {name}")
        result[name] = min(1.0, max(0.0, value * gain)) if value is not None and 0 <= value <= 1 else None
    return result


class PresentationClock:
    """Retain source PTS exactly for duplicate/out-of-order classification."""

    def __init__(self) -> None:
        self.previous: Fraction | None = None

    def observe(self, pts: int | None, time_base: Fraction | None) -> tuple[float | None, str]:
        if pts is None or time_base is None:
            return None, "missing"
        try:
            if time_base <= 0:
                return None, "invalid"
            stamp = pts * time_base
            seconds = float(stamp)
        except (OverflowError, TypeError, ValueError, ZeroDivisionError):
            return None, "invalid"
        if not math.isfinite(seconds):
            return None, "invalid"
        if self.previous is not None and stamp <= self.previous:
            return seconds, "duplicate" if stamp == self.previous else "non_monotonic"
        self.previous = stamp
        return seconds, "valid"


def _source_origin(path: Path) -> tuple[float | None, int | None, dict[str, int] | None]:
    """Read the first usable presentation time; never infer one from FPS."""
    import av

    with av.open(str(path)) as container:
        stream = next(iter(container.streams.video), None)
        if stream is None:
            raise ValueError("The input has no video stream")
        clock = PresentationClock()
        for frame in container.decode(stream):
            base = frame.time_base or stream.time_base
            timestamp, state = clock.observe(frame.pts, base)
            if state == "valid":
                return timestamp, frame.pts, {"numerator": base.numerator, "denominator": base.denominator}
    return None, None, None


def _json_line(stream, record: dict) -> None:
    stream.write(json.dumps(record, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n")


def analyze_video(video: str | Path, model: str | Path, output: str | Path, *,
                  start_seconds: float = 0.0, duration_seconds: float | None = None,
                  lip_gap_full_scale: float = DEFAULT_LIP_GAP_FULL_SCALE) -> dict:
    """Analyze video sequentially to JSONL, refusing to overwrite an export.

    Timestamps are video stream presentation times, not elapsed processing
    time. Invalid timing is recorded, and detection is skipped for that frame.
    A final summary distinguishes complete and interrupted/error exports.
    """
    import av

    source = Path(video).expanduser().resolve()
    model_path = Path(model).expanduser().resolve()
    destination = Path(output).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"Video not found: {source}")
    if not model_path.is_file():
        raise FileNotFoundError(f"Model not found: {model_path}")
    if not math.isfinite(start_seconds) or start_seconds < 0:
        raise ValueError("Start seconds must be finite and non-negative")
    if duration_seconds is not None and (not math.isfinite(duration_seconds) or duration_seconds <= 0):
        raise ValueError("Duration must be finite and positive")
    if not math.isfinite(lip_gap_full_scale) or lip_gap_full_scale <= 0:
        raise ValueError("Lip gap full scale must be finite and positive")
    origin, origin_pts, origin_base = _source_origin(source)
    if origin is None and (start_seconds > 0 or duration_seconds is not None):
        raise ValueError("Cannot select a timed range without a usable source timestamp")
    destination.parent.mkdir(parents=True, exist_ok=True)
    counts = {"frames": 0, "valid": 0, "invalid_timing": 0, "no_face": 0}
    metadata = {"type": "metadata", "schema": "facekey.video_analysis.v1", "source": str(source),
                "timestamp_origin_seconds": origin, "origin_pts": origin_pts, "origin_time_base": origin_base,
                "start_offset_seconds": start_seconds, "duration_seconds": duration_seconds,
                "lip_gap_full_scale_interocular": lip_gap_full_scale,
                "coordinates": "MediaPipe normalized image x/y and model-relative z; lip gap is 2D pixels and eye-corner normalized",
                "face_transform": "MediaPipe canonical face to camera estimate, 4x4 rows, null if unavailable. Rotation only for playback.",
                "landmark_indices": EXPRESSION_POINTS,
                "note": "Model blendshapes are estimates; lipSeparation is an image-space proxy, not jaw rotation or anatomy."}
    clock = PresentationClock()
    with destination.open("x", encoding="utf-8", newline="\n") as out:
        _json_line(out, metadata)
        try:
            with FaceDetector(model_path, output_transform=True) as detector, av.open(str(source)) as container:
                stream = next(iter(container.streams.video), None)
                if stream is None:
                    raise ValueError("The input has no video stream")
                for frame in frames_from_offset(container, stream, start_seconds):
                    base = frame.time_base or stream.time_base
                    timestamp, timing = clock.observe(frame.pts, base)
                    if (timing == "valid" and duration_seconds is not None and origin is not None
                            and timestamp >= origin + start_seconds + duration_seconds):
                        break
                    result = None
                    width, height = int(frame.width), int(frame.height)
                    if timing == "valid":
                        rgb = frame.to_ndarray(format="rgb24")
                        result = detector.detect(rgb)
                    packet = make_packet(result, counts["frames"], 0.0, width=width, height=height,
                                         lip_gap_full_scale=lip_gap_full_scale)
                    raw = {name: _number(value) for name, value in result.blendshapes.items()} if result else {}
                    controls = dict(raw)
                    controls["lipSeparation"] = packet["controls"]["lipSeparation"]
                    valid = timing == "valid" and packet["valid"]
                    reason = "invalid_source_timing" if timing != "valid" else packet["reason"]
                    transform = result.face_transform if result is not None else None
                    available = (transform is not None and transform.shape == (4, 4)
                                 and all(math.isfinite(x) for x in transform.flat))
                    record = {"type": "frame", "index": counts["frames"], "timestamp_seconds": timestamp,
                              "source_pts": frame.pts,
                              "source_time_base": ({"numerator": base.numerator, "denominator": base.denominator}
                                                   if base is not None else None),
                              "timing_status": timing, "valid": valid, "reason": reason,
                              "controls": controls, "raw_blendshapes": raw,
                              "face_transform": transform.tolist() if available else None,
                              "landmarks_xyz": [
                                  [_number(float(v)) for v in result.landmarks[k, :3]]
                                  if k < len(result.landmarks) else None for k in EXPRESSION_POINTS
                              ] if result is not None else None,
                              "image_measurements": packet["image_measurements"]}
                    _json_line(out, record)
                    counts["frames"] += 1
                    counts["valid"] += int(valid)
                    counts["invalid_timing"] += int(timing != "valid")
                    counts["no_face"] += int(timing == "valid" and result is None)
            summary = {"type": "summary", "complete": True, **counts}
            _json_line(out, summary)
            return summary
        except BaseException as error:
            _json_line(out, {"type": "summary", "complete": False, "error": str(error) or type(error).__name__, **counts})
            raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", required=True, help="Path to a local input video")
    parser.add_argument("--model", required=True, help="Path to a local Face Landmarker model")
    parser.add_argument("--output", required=True, help="New JSONL output path")
    parser.add_argument("--start-seconds", type=float, default=0.0, help="Offset from first valid source PTS")
    parser.add_argument("--duration-seconds", type=float, help="Optional duration from the selected offset")
    parser.add_argument("--lip-gap-full-scale", type=float, default=DEFAULT_LIP_GAP_FULL_SCALE)
    args = parser.parse_args()
    try:
        summary = analyze_video(args.video, args.model, args.output, start_seconds=args.start_seconds,
                                duration_seconds=args.duration_seconds, lip_gap_full_scale=args.lip_gap_full_scale)
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"FaceKey video analysis: {error}\n")
    except KeyboardInterrupt:
        parser.exit(130, "FaceKey video analysis cancelled; output is marked incomplete.\n")
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
