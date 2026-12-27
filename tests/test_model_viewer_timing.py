"""Timing and provenance guards for the standalone face inspector."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from facekey.model_viewer.app import FaceKeyInspector, analysis_matches_video, read_analysis, tracked_section


def test_loop_uses_longest_detection_run_by_pts_and_respects_origin():
    times = [5., 5.05, 5.32, 6., 6.25, 7.00933, 9.63, 10., 15.]
    frames = [{"valid": i not in (4, 7)} for i in range(len(times))]
    assert tracked_section(times, frames, 5.) == (2009330, 4630000)
    assert tracked_section(times, frames, None) is None
    assert tracked_section(times[:3], frames[:3], 5.) is None
    assert tracked_section(times, [{"valid": False}] * len(times), 5.) is None


def write_analysis(path: Path, video: Path, *, summary=True, complete=True):
    records = [
        {"type": "metadata", "schema": "facekey.video_analysis.v1", "source": str(video),
         "timestamp_origin_seconds": 0.0},
        {"type": "frame", "timestamp_seconds": 1.0, "timing_status": "valid", "valid": True,
         "controls": {"jawOpen": .4}},
        {"type": "frame", "timestamp_seconds": 1.5, "timing_status": "duplicate", "valid": False,
         "controls": {}},
        {"type": "frame", "timestamp_seconds": 2.0, "timing_status": "valid", "valid": False,
         "controls": {}},
        {"type": "frame", "timestamp_seconds": 2.5, "valid": True, "controls": {"jawOpen": .9}},
    ]
    if summary:
        records.append({"type": "summary", "complete": complete, "frames": 4})
    path.write_text("".join(json.dumps(item) + "\n" for item in records), encoding="utf-8")


def test_analysis_preserves_missing_and_timing_validity(tmp_path):
    video = tmp_path / "video.mp4"
    path = tmp_path / "analysis.jsonl"
    write_analysis(path, video)
    metadata, frames, times, omitted, warning = read_analysis(path)
    assert analysis_matches_video(metadata, video)
    assert not analysis_matches_video(metadata, tmp_path / "another.mp4")
    assert not analysis_matches_video(metadata, None)
    assert times == [1.0, 2.0]
    assert omitted == 2  # duplicate timing and missing timing remain unplaced
    assert frames[1]["valid"] is False
    assert frames[1]["raw"] == {}
    assert frames[1]["held"]["jawOpen"] == .4
    assert warning == ""


@pytest.mark.parametrize("summary,complete,expected", [
    (False, True, "summary missing"),
    (True, False, "incomplete"),
])
def test_analysis_reports_missing_or_incomplete_summary(tmp_path, summary, complete, expected):
    path = tmp_path / "analysis.jsonl"
    write_analysis(path, tmp_path / "source.mp4", summary=summary, complete=complete)
    assert expected in read_analysis(path)[4].lower()


class Label:
    def __init__(self):
        self.value = ""

    def setText(self, value):
        self.value = value


class Slider:
    def isSliderDown(self):
        return False

    def setValue(self, value):
        self.value = value


def test_playback_boundaries_and_source_mismatch_hold_without_stale_input(tmp_path):
    video = tmp_path / "source.mp4"
    raw = {"jawOpen": .4}
    sample = {"valid": True, "raw": raw, "held": raw}
    fake = SimpleNamespace(
        position_slider=Slider(), time_label=Label(), sample_status=Label(),
        player=SimpleNamespace(duration=lambda: 4000), times=[1.0, 2.0],
        frames=[sample, sample], metadata={"source": str(video), "timestamp_origin_seconds": 0.0},
        video_path=video, current_sample=sample, _last_index=0, omitted=0, analysis_warning="",
        _time=FaceKeyInspector._time, _warning_suffix=lambda: "", updates=[],
    )
    fake._update_morphs = lambda: fake.updates.append(fake.current_sample)

    FaceKeyInspector._position_changed(fake, 500)
    assert fake.current_sample is None
    assert "outside analyzed range" in fake.sample_status.value.lower()
    assert fake.updates[-1] is None

    FaceKeyInspector._position_changed(fake, 1000)
    assert fake.current_sample is sample
    assert "detected" in fake.sample_status.value.lower()

    FaceKeyInspector._position_changed(fake, 2001)
    assert fake.current_sample is None
    assert "outside analyzed range" in fake.sample_status.value.lower()
    assert fake.updates[-1] is None

    fake.video_path = tmp_path / "different.mp4"
    fake.current_sample = sample
    FaceKeyInspector._position_changed(fake, 1000)
    assert fake.current_sample is None
    assert "different video" in fake.sample_status.value.lower()
    assert fake.updates[-1] is None


def test_decoded_frame_pts_precedes_coarse_position_and_handles_rounding(tmp_path):
    video = tmp_path / "source.mp4"
    fake = SimpleNamespace(
        position_slider=Slider(), time_label=Label(), sample_status=Label(),
        player=SimpleNamespace(duration=lambda: 4000), times=[10.0, 10.041708333, 10.123125],
        frames=[{"valid": True} for _ in range(3)],
        metadata={"source": str(video), "timestamp_origin_seconds": 10.0},
        video_path=video, current_sample=None, _last_index=None, omitted=0,
        _time=FaceKeyInspector._time, _warning_suffix=lambda: "", _update_morphs=lambda: None,
    )
    FaceKeyInspector._position_changed(fake, 130, frame_us=41708)
    assert fake._last_index == 1
    FaceKeyInspector._position_changed(fake, 120, frame_us=123125)
    assert fake._last_index == 2
    FaceKeyInspector._position_changed(fake, 150, frame_us=123100)
    assert fake._last_index == 1


def test_missing_sample_clears_raw_label_without_resetting_model_pose():
    class Switch:
        def isChecked(self):
            return False

    class Gain:
        def value(self):
            return 1.0

    class Page:
        def __init__(self):
            self.commands = []

        def runJavaScript(self, text):
            self.commands.append(text)

    page = Page()
    raw_label = Label()
    raw_label.setText("0.40")
    row = SimpleNamespace(raw=raw_label, override=Switch(), gain=Gain())
    fake = SimpleNamespace(rows={"jawOpen": row}, mode=SimpleNamespace(currentIndex=lambda: 0),
                           current_sample=None, web=SimpleNamespace(page=lambda: page))
    FaceKeyInspector._update_morphs(fake)
    assert raw_label.value == "—"
    assert page.commands == []  # no fabricated zero or new pose
