from dataclasses import replace
from copy import deepcopy

import pytest

from facekey.model_viewer.landmark_response import Cues, read_cues, solve, prepare_response
from facekey.tracking.topology import EXPRESSION_POINTS


REST = Cues(.72, .62, (.02, .02), (.23, .23), (.28, .28), (.11, .11), 0., 180.)
RAW = dict(jawOpen=.01, mouthClose=0., lipSeparation=.2, eyeBlinkLeft=0.,
           eyeBlinkRight=0., mouthSmileLeft=0., mouthSmileRight=0.,
           browDownLeft=.01, browDownRight=.01, mouthRollLower=.84)


def sample():
    points = [[.5, .5, 0.] for _ in EXPRESSION_POINTS]
    for k, p in {33: [.4,.4,0], 263: [.6,.4,0], 2: [.5,.5,0],
                 152: [.5,.7,0], 175: [.5,.65,0], 61: [.43,.61,0], 291: [.57,.61,0]}.items():
        points[EXPRESSION_POINTS.index(k)] = p
    return {"valid": True, "image_measurements": {"image_width_pixels": 1000,
            "image_height_pixels": 800, "mouth_opening_center_interocular": .1},
            "landmarks_xyz": points, "face_transform": [[1,0,0,0],[0,1,0,0],[0,0,1,-45],[0,0,0,1]]}


def test_cues_normalization_and_missing():
    row = sample()
    before = deepcopy(row)
    cues = read_cues(row)
    assert cues.chin == pytest.approx(.7)
    assert cues.width == pytest.approx(.7)
    assert row == before
    row["landmarks_xyz"][0] = [float("nan"), .4, 0]
    assert read_cues(row) is None
    assert read_cues({"valid": False}) is None


def test_jaw_uses_chin_not_lip_gap_and_lip_seal():
    raw = dict(RAW)
    closed = solve(raw, REST, REST)
    open_lips = solve(raw, replace(REST, gap=.24), REST)
    lowered = solve(raw, replace(REST, gap=.24, chin=.82), REST)
    assert closed["jawOpen"] == open_lips["jawOpen"] < lowered["jawOpen"]
    assert open_lips["lipSeparation"] > lowered["lipSeparation"]
    assert closed["lipSeparation"] == 0
    assert closed["mouthRollLower"] <= .32
    assert raw == RAW
    assert solve({}, REST, REST) == {}


def test_unilateral_lids_and_brows():
    pose = solve(RAW, replace(REST, lids=(.005,.11), inner=(.23,.17)), REST)
    assert pose["eyeBlinkLeft"] > .7 and pose["eyeBlinkRight"] == 0
    assert pose["browDownRight"] > pose["browDownLeft"]
    assert all(0 <= v <= 1 for v in pose.values())


def test_response_never_bridges_missing_detections_or_changes_source():
    frames = [dict(source=sample(), head=(0,0,0), valid=True, held=dict(RAW)) for _ in range(15)]
    frames[7].update(head=None, valid=False, source={"valid": False})
    original = deepcopy(frames)
    times = [i*.04 for i in range(15)]
    prepare_response({}, frames, times)
    assert frames == original
    prepare_response({"landmark_indices": list(EXPRESSION_POINTS)}, frames, times)
    assert frames[7]["fitted"] == frames[6]["fitted"]
    assert frames[7]["valid"] is False
    assert all(frame["held"] == RAW and frame["source"] == base["source"]
               for frame, base in zip(frames, original))
