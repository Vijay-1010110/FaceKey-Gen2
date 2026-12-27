"""The Blender bridge rejects missing, malformed, and unreliable controls."""
import importlib.util
import json
from pathlib import Path

import pytest


spec = importlib.util.spec_from_file_location(
    "blender_live_facekey", Path(__file__).parents[1] / "tools" / "blender_live_facekey.py"
)
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


def packet(**changes):
    data = {"valid": True, "controls": {name: 0.5 for name in bridge.NAMES}}
    data.update(changes)
    return json.dumps(data).encode()


def test_valid_packet_provides_all_four_values():
    assert bridge.parse_packet(packet()) == {name: 0.5 for name in bridge.NAMES}


def test_expression_gain_clamps_shape_key_range():
    assert bridge.scaled_controls({"a": 0.1, "b": 0.5}, 3.0) == pytest.approx({"a": 0.3, "b": 1.0})
    assert bridge.scaled_controls({"a": 0.5}, 0.0) == {"a": 0.0}


def test_lip_weight_reduces_visual_overlap_without_relabeling_jaw():
    assert bridge.lip_overlap_weight(0.55, 0.1) == pytest.approx(0.495)
    assert bridge.lip_overlap_weight(1.0, 0.0) == 1.0
    assert bridge.lip_overlap_weight(1.0, 1.0) == 0.0
    assert bridge.lip_overlap_weight(-1.0, 2.0) == 0.0


def test_roll_review_flag_is_independent_of_validity():
    assert bridge.has_large_roll_warning(packet(image_measurements={"review_flags": ["large_in_plane_roll"]}))
    assert not bridge.has_large_roll_warning(packet(image_measurements={"review_flags": None}))
    assert not bridge.has_large_roll_warning(b"not json")


def test_optional_eye_scores_preserve_individual_missing_values():
    controls = {name: 0.5 for name in bridge.NAMES}
    controls.update(eyeBlinkLeft=0.7, eyeBlinkRight=None, eyeLookUpLeft=float("nan"), jawOpen=0.4,
                    browInnerUp=0.8, browDownLeft=None, lipSeparation=0.55)
    parsed = bridge.parse_packet(packet(controls=controls))
    assert parsed["eyeBlinkLeft"] == 0.7
    assert parsed["jawOpen"] == 0.4
    assert parsed["lipSeparation"] == 0.55
    assert parsed["browInnerUp"] == 0.8
    assert "browDownLeft" not in parsed
    assert "eyeBlinkRight" not in parsed
    assert "eyeLookUpLeft" not in parsed
    controls["jawOpen"] = None
    assert "jawOpen" not in bridge.parse_packet(packet(controls=controls))
    controls["lipSeparation"] = None
    assert "lipSeparation" not in bridge.parse_packet(packet(controls=controls))


@pytest.mark.parametrize("data", [
    b"", b"{", b"null", b"[]", b"\xff",
    packet(valid=False), packet(controls={}), packet(controls=None),
    packet(controls={**{name: 0.5 for name in bridge.NAMES}, bridge.NAMES[0]: True}),
    packet(controls={**{name: 0.5 for name in bridge.NAMES}, bridge.NAMES[0]: float("nan")}),
    packet(controls={**{name: 0.5 for name in bridge.NAMES}, bridge.NAMES[0]: -0.1}),
    packet(controls={**{name: 0.5 for name in bridge.NAMES}, bridge.NAMES[0]: 1.1}),
])
def test_bad_or_incomplete_packets_do_not_drive_morphs(data):
    assert bridge.parse_packet(data) is None
