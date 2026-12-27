"""Playback-only motion and missing-sample safeguards."""
from copy import deepcopy
from pathlib import Path
import shutil
import subprocess

import numpy as np
import pytest

from facekey.model_viewer.app import tracked_section
from facekey.model_viewer.cli import arguments_for, parser
from facekey.model_viewer.motion import MotionTrack


def frame(v, *, gap=.05, span=180):
    controls = {"jawOpen": v, "eyeBlinkLeft": v} if v is not None else {}
    return dict(valid=v is not None, raw=controls, held=dict(controls),
                eye_span=span, head=(v*10, 0, 0) if v is not None else None,
                source={"image_measurements": {"mouth_opening_center_interocular": gap}})


def test_bridge_keeps_real_timestamps_and_provenance():
    frames = [frame(.1), frame(None), frame(None), frame(.7)]
    before = deepcopy(frames)
    track = MotionTrack(frames, [21, 21.02, 21.08, 21.12], False, 140)
    assert track.bridged.tolist() == [False, True, True, False]
    assert track.pose(1, 0)[0]["jawOpen"] == pytest.approx(.2)
    assert track.pose(2, 0)[1] == pytest.approx((5,0,0))
    assert frames == before
    # A seek back to a repaired sample is independent of playback history.
    expected = track.pose(1, .7)
    track.pose(3, 1)
    assert track.pose(1, .7) == expected


def test_only_missing_channels_are_repaired():
    frames = [frame(.1), frame(.91), frame(.3)]
    frames[1]["raw"]["jawOpen"] = None
    frames[1]["held"]["jawOpen"] = .1
    frames[1]["head"] = None
    track = MotionTrack(frames, [0,.04,.08], False, 100)
    assert track.pose(1, 0)[0] == pytest.approx({"jawOpen":.2,"eyeBlinkLeft":.91})
    assert track.pose(1, 0)[1] == pytest.approx((2,0,0))
    assert track.repaired[1].tolist() == [False, True, True, True, True]


def test_fitted_landmark_loss_does_not_switch_response_or_pitch_gain():
    frames = [frame(.1), frame(.95), frame(.3)]
    frames[0]["fitted"] = {"jawOpen": .2}
    frames[2]["fitted"] = {"jawOpen": .4}
    frames[1]["head"] = None
    track = MotionTrack(frames, [0.,.041,.082], True, 140)
    assert track.pose(1, 0)[0]["jawOpen"] == pytest.approx(.3)
    assert track.fitted.all()
    assert frames[1]["raw"]["jawOpen"] == .95


@pytest.mark.parametrize("case", ["long", "cut", "off", "timing", "pose_jump"])
def test_never_blend_across_unreliable_intervals(case):
    frames = [frame(.2), frame(None), frame(.7)]
    if case == "cut":
        frames[2]["eye_span"] = 350
    if case == "timing":
        frames[2]["timing_break"] = True
    if case == "pose_jump":
        frames[2]["head"] = (35,0,0)
    times = [0,.04,.2 if case == "long" else .08]
    track = MotionTrack(frames, times, False, 0 if case == "off" else 140)
    assert not track.bridged.any()
    assert track.pose(1, 1) == track.pose(0, 1)
    assert track.segment(0, 1) is None and track.segment(1, 1) is None


def test_leading_trailing_and_all_missing():
    for frames in ([frame(None),frame(.5),frame(None)], [frame(None)]*3):
        track = MotionTrack(frames, [0,.04,.08], False, 140)
        assert track.pose(0, 1) == ({}, None)
        assert track.pose(2, 1) == track.pose(1, 1)
        assert not track.bridged.any()


def test_filter_preserves_fast_events_and_reduces_oscillation():
    frames = [frame(.19+.04*(i%2)) for i in range(25)]
    frames[12] = frame(0, gap=.001)
    frames[12]["held"]["eyeBlinkLeft"] = frames[12]["raw"]["eyeBlinkLeft"] = 1
    track = MotionTrack(frames, [i*.041 for i in range(25)], False, 140)
    assert track.pose(12,.7)[0]["jawOpen"] == 0
    assert track.pose(12,.7)[0]["eyeBlinkLeft"] > .99
    values = [track.pose(i,.7)[0]["jawOpen"] for i in range(10)]
    assert np.mean(abs(np.diff(values))) < .02
    assert track.segment(1, 0) is None
    assert track.segment(24, 1) is None


def test_cut_and_variable_rate_curve():
    frames = [frame(.1),frame(.4),frame(.5),frame(.3),frame(.7,span=320)]
    track = MotionTrack(frames, [1,1.03,1.08,1.115,1.16], False, 140)
    dt, channels = track.segment(1,.7)
    end, left, right = channels[track.names.index("jawOpen")]
    assert dt == pytest.approx(.05)
    assert left > 0 and right == 0
    assert end == track.pose(2,.7)[0]["jawOpen"]
    assert track.segment(3, .7) is None
    assert track.pose(4, .7)[0]["jawOpen"] == .7


def test_loop_can_span_a_repaired_sample():
    frames = [frame(.2) for _ in range(31)]
    frames[15] = frame(None)
    times = [i*.04 for i in range(31)]
    track = MotionTrack(frames, times, False, 100)
    assert tracked_section(times,frames,0) is None
    assert tracked_section(times,frames,0,track.bridged) == (0,1200000)


def test_cli_smoothing_matches_mcp_bounds():
    assert arguments_for(parser().parse_args(["set-smoothing", "70", "--gap-ms", "140"])) == (
        "set_smoothing", {"percent": 70, "gap_ms": 140})
    for args in (["101"], ["10","--gap-ms","251"]):
        with pytest.raises(ValueError):
            arguments_for(parser().parse_args(["set-smoothing", *args]))


@pytest.mark.skipif(not shutil.which("node"), reason="Optional Node.js renderer test")
def test_browser_curve_respects_limits_and_endpoints():
    folder = Path(__file__).resolve().parents[1] / "src/facekey/model_viewer/web"
    subprocess.run(["node", "-e", """
        const fn = new Function(require('fs').readFileSync('morphs.js','utf8') +
                    '\\nreturn facekeyHermite;')();
        const assert = require('node:assert/strict');
        assert.equal(fn(0,[1,0,0],.5,0,1),.5);
        assert.equal(fn(-6,[3,1,1],0,-40,40),-6);
        assert.equal(fn(-6,[3,1,1],1,-40,40),3);
        for(let i=0;i<101;i++){
          const v=fn(.5,[3,8,1],i/100,0,1);
          assert(v>=.5 && v<=1);
        }
    """],cwd=folder,check=True,timeout=15)
