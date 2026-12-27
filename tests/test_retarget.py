import json

from facekey.dataset.session import Session
from facekey.retarget import CONTROL_NAMES, build_control_samples, export_controls


def test_control_export_preserves_timing_and_missing_values(tmp_path):
    session = Session("source.mp4", frames={
        0: {"timestamp_seconds": 2.0, "pts": 200, "time_base_numerator": 1,
            "time_base_denominator": 100, "tracking_valid": True,
            "blendshapes": {"jawOpen": 0.4, "mouthPucker": float("nan")}},
        1: {"timestamp_seconds": 2.0, "tracking_valid": False,
            "blendshapes": {"jawOpen": 0.5}},
        2: {"timestamp_seconds": None, "tracking_valid": True,
            "blendshapes": {"jawOpen": 0.8}},
        3: {"timestamp_seconds": 2.1, "tracking_valid": True,
            "blendshapes": {"jawOpen": 1.1}},
    })
    session.annotate(2, 2, "occlusion", "yes")
    output = tmp_path / "controls.json"
    export_controls(session, output)
    result = json.loads(output.read_text(encoding="utf-8"))
    a, b, c, d = result["samples"]
    assert result["controls"] == list(CONTROL_NAMES)
    assert [x["timestamp_seconds"] for x in (a, b, c, d)] == [2.0, 2.0, None, 2.1]
    assert (a["pts"], a["time_base_numerator"], a["time_base_denominator"]) == (200, 1, 100)
    assert a["controls"]["jawOpen"] == 0.4
    assert a["controls"]["mouthPucker"] is None
    assert a["controls"]["eyeBlinkLeft"] is None
    assert not b["valid"] and b["controls"]["jawOpen"] is None
    assert not c["valid"] and c["invalidity_annotations"]["occlusion"] == "yes"
    assert c["controls"]["jawOpen"] is None
    assert d["valid"] and d["controls"]["jawOpen"] is None


def test_uncertain_annotation_stays_visible_without_fabricating_decision():
    session = Session("source.mp4", frames={4: {"tracking_valid": True,
                                                 "blendshapes": {"jawOpen": 0.2}}})
    session.annotate(4, 4, "tracking_failure", "uncertain")
    sample = build_control_samples(session)["samples"][0]
    assert sample["valid"]
    assert sample["invalidity_annotations"]["tracking_failure"] == "uncertain"
    assert sample["controls"]["jawOpen"] == 0.2


def test_invalid_timing_is_explicit_and_does_not_break_json_export(tmp_path):
    session = Session("source.mp4", frames={0: {"timestamp_seconds": float("nan"),
        "pts": float("inf"), "time_base_numerator": 1, "time_base_denominator": None,
        "tracking_valid": True, "blendshapes": {"jawOpen": 0.2}}})
    output = tmp_path / "controls.json"
    export_controls(session, output)
    sample = json.loads(output.read_text(encoding="utf-8"))["samples"][0]
    assert sample["timestamp_seconds"] is None and sample["pts"] is None
    assert sample["timing_status"] == {"timestamp_seconds": "invalid", "pts": "invalid",
        "time_base_numerator": "present", "time_base_denominator": "missing"}
