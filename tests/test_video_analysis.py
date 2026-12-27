from fractions import Fraction
from types import SimpleNamespace
import json
import sys

import numpy as np
import pytest

from facekey.live_capture import CONTROL_NAMES
from facekey.tracking.detector import DetectionResult
from facekey.video_analysis import PresentationClock, analyze_video, apply_visual_adjustments


def test_visual_adjustments_leave_raw_controls_alone_and_keep_missing():
    raw = {"jawOpen": 0.2, "lipSeparation": None, "mouthPucker": 0.8}
    result = apply_visual_adjustments(raw, {"jawOpen": 2, "mouthPucker": 2}, {"lipSeparation": 0.6})
    assert result == {"jawOpen": 0.4, "lipSeparation": 0.6, "mouthPucker": 1.0}
    assert raw == {"jawOpen": 0.2, "lipSeparation": None, "mouthPucker": 0.8}
    assert apply_visual_adjustments({"eyeBlinkLeft": None})["eyeBlinkLeft"] is None
    with pytest.raises(ValueError, match="override"):
        apply_visual_adjustments({}, overrides={"jawOpen": 2})


def test_presentation_clock_uses_source_time_and_marks_bad_timing():
    clock = PresentationClock()
    assert clock.observe(5, Fraction(1, 10)) == (0.5, "valid")
    assert clock.observe(6, Fraction(1, 10)) == (0.6, "valid")
    assert clock.observe(6, Fraction(1, 10)) == (0.6, "duplicate")
    assert clock.observe(4, Fraction(1, 10)) == (0.4, "non_monotonic")
    assert clock.observe(None, Fraction(1, 10)) == (None, "missing")
    assert clock.observe(7, Fraction(1, 10)) == (0.7, "valid")


def test_export_streams_raw_scores_and_explicit_invalid_frames(tmp_path, monkeypatch):
    class Frame:
        width = 8
        height = 8
        time_base = Fraction(1, 10)

        def __init__(self, pts):
            self.pts = pts

        def to_ndarray(self, format):
            assert format == "rgb24"
            return np.zeros((8, 8, 3), dtype=np.uint8)

    class Container:
        streams = SimpleNamespace(video=[SimpleNamespace(time_base=Fraction(1, 10))])

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def decode(self, stream):
            return iter([Frame(10), Frame(11), Frame(11), Frame(None)])

    class Detector:
        def __init__(self, model, *, output_transform):
            assert output_transform
            self.calls = 0

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def detect(self, rgb):
            self.calls += 1
            if self.calls == 2:
                return None
            return DetectionResult(np.zeros((478, 3)),
                                   {**dict.fromkeys(CONTROL_NAMES, 0.2), "mouthPucker": 0.73}, np.eye(4))

    monkeypatch.setitem(sys.modules, "av", SimpleNamespace(open=lambda path: Container()))
    monkeypatch.setattr("facekey.video_analysis.FaceDetector", Detector)
    video = tmp_path / "source.mp4"
    model = tmp_path / "model.task"
    output = tmp_path / "measurements.jsonl"
    video.touch()
    model.touch()
    summary = analyze_video(video, model, output)
    rows = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert rows[0]["timestamp_origin_seconds"] == 1.0
    frames = rows[1:-1]
    assert [r["timestamp_seconds"] for r in frames] == [1.0, 1.1, 1.1, None]
    assert [r["timing_status"] for r in frames] == ["valid", "valid", "duplicate", "missing"]
    assert [r["valid"] for r in frames] == [True, False, False, False]
    assert frames[0]["source_pts"] == 10
    assert frames[0]["source_time_base"] == {"numerator": 1, "denominator": 10}
    assert frames[0]["raw_blendshapes"]["mouthPucker"] == 0.73
    assert frames[0]["controls"]["mouthPucker"] == 0.73
    assert frames[0]["controls"]["lipSeparation"] is None
    assert frames[0]["face_transform"] == np.eye(4).tolist()
    assert all(row["face_transform"] is None for row in frames[1:])
    assert frames[1]["reason"] == "tracking_or_scores_missing"
    assert frames[2]["reason"] == "invalid_source_timing"
    assert summary == {"type": "summary", "complete": True, "frames": 4, "valid": 1,
                       "invalid_timing": 2, "no_face": 1}
    with pytest.raises(FileExistsError):
        analyze_video(video, model, output)
