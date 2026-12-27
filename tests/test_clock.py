from fractions import Fraction

import pytest

from facekey.dataset.clock import MasterClock


@pytest.mark.parametrize("num,den", [(24, 1), (30, 1), (60, 1), (30000, 1001)])
def test_frame_centers_and_exact_long_clip_mapping(num, den):
    clock = MasterClock(16000 * 120, num, den)
    assert clock.frame_count == round(Fraction(120 * num, den))
    assert clock.duration_error_seconds <= Fraction(den, 2 * num)
    for index in (0, 1, clock.frame_count // 2, clock.frame_count - 1):
        frame = clock.frame(index)
        assert frame.center_seconds == Fraction((2 * index + 1) * den, 2 * num)
        assert frame.sample_index == round(frame.center_seconds * 16000)
        assert frame.sample_in_range
        assert abs(Fraction(frame.sample_index, 16000) - frame.center_seconds) <= Fraction(1, 32000)


def test_half_frame_tie_fails_strict_gate_without_silent_trimming():
    clock = MasterClock(400, 20)  # 25 ms is exactly half of a 50 ms frame.
    assert clock.frame_count == 0  # ties-to-even
    assert clock.duration_error_seconds == Fraction(1, 40)
    assert not clock.strict_duration_invariant
    assert clock.sample_count == 400


def test_frame_center_can_round_to_end_and_is_not_clamped():
    clock = MasterClock(1, 8001)
    frame = clock.frame(0)
    assert frame.sample_index == 1
    assert not frame.sample_in_range
    assert clock.window_bounds(0, 400) == (-199, 201)


def test_window_edges_and_exact_sample_rounding():
    clock = MasterClock(16000, 30)
    assert clock.frame(0).sample_index == 267
    assert clock.window_bounds(0) == (67, 467)
    assert clock.frame(29).sample_index == 15733
    assert clock.metadata()["rounding"] == "nearest_ties_to_even"
    assert len(list(clock.frames())) == 30


@pytest.mark.parametrize("args", [(-1, 30, 1, 16000), (1, 0, 1, 16000), (1, 30, 0, 16000), (1, 30, 1, 0), (True, 30, 1, 16000)])
def test_invalid_parameters_rejected(args):
    with pytest.raises(ValueError):
        MasterClock(*args)


def test_bounds_and_empty_audio():
    clock = MasterClock(0, 30)
    assert clock.frame_count == 0
    assert clock.strict_duration_invariant
    with pytest.raises(IndexError):
        clock.frame(0)
    with pytest.raises(ValueError):
        MasterClock(16000, 30).window_bounds(0, 0)
