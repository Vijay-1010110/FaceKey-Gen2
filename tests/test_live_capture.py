import json
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from facekey.live_capture import BROW_CONTROL_NAMES, CONTROL_NAMES, EYE_CONTROL_NAMES, make_packet, run
from facekey.tracking.detector import DetectionResult


def test_valid_detection_preserves_the_four_scores():
    scores = {name: i / 4 for i, name in enumerate(CONTROL_NAMES)}
    scores["jawOpen"] = 0.9
    result = DetectionResult(np.zeros((478, 3)), scores)
    packet = make_packet(result, 3, 1.25)
    assert packet["valid"] is True
    assert {name: packet["controls"][name] for name in CONTROL_NAMES} == {name: scores[name] for name in CONTROL_NAMES}
    assert packet["controls"]["jawOpen"] == 0.9
    assert all(packet["controls"][name] is None for name in EYE_CONTROL_NAMES)
    assert all(packet["controls"][name] is None for name in BROW_CONTROL_NAMES)
    assert packet["sequence"] == 3
    assert packet["elapsed_seconds"] == 1.25
    json.dumps(packet, allow_nan=False)


def test_missing_face_and_invalid_scores_are_explicitly_invalid():
    missing = make_packet(None, 4, 1.5)
    assert missing["valid"] is False
    assert all(value is None for value in missing["controls"].values())
    result = DetectionResult(np.zeros((478, 3)), dict(zip(CONTROL_NAMES, (float("nan"), -1, True, 1.01))))
    invalid = make_packet(result, 5, 1.75)
    assert invalid["valid"] is False
    assert all(value is None for value in invalid["controls"].values())
    json.dumps(invalid, allow_nan=False)


def test_one_missing_score_invalidates_the_whole_sample():
    result = DetectionResult(np.zeros((478, 3)), {name: 0.5 for name in CONTROL_NAMES[:-1]})
    packet = make_packet(result, 0, 0.0)
    assert packet["valid"] is False
    assert packet["controls"][CONTROL_NAMES[-1]] is None


def test_optional_eye_scores_are_preserved_without_invalidating_mouth():
    scores = {name: 0.5 for name in CONTROL_NAMES}
    scores.update({"eyeBlinkLeft": 0.7, "eyeLookInLeft": float("nan"), "eyeLookUpRight": 0.3,
                   "browInnerUp": 0.8})
    packet = make_packet(DetectionResult(np.zeros((478, 3)), scores), 0, 0.0)
    assert packet["valid"] is True
    assert packet["controls"]["eyeBlinkLeft"] == 0.7
    assert packet["controls"]["eyeLookUpRight"] == 0.3
    assert packet["controls"]["browInnerUp"] == 0.8
    assert packet["controls"]["browDownLeft"] is None
    assert packet["controls"]["eyeLookInLeft"] is None
    assert packet["controls"]["eyeBlinkRight"] is None
    assert packet["controls"]["jawOpen"] is None
    json.dumps(packet, allow_nan=False)


def test_projected_lip_gap_is_separate_from_jaw_and_preserves_source_values():
    landmarks = np.zeros((478, 3), dtype=float)
    landmarks[33, :2] = (0.20, 0.10)
    landmarks[263, :2] = (0.55, 0.10)  # eye corners 140 pixels apart in a 400x400 image
    landmarks[13, :2] = (0.35, 0.25)
    landmarks[14, :2] = (0.35, 0.275)  # 10-pixel projected center lip gap
    scores = {name: 0.5 for name in CONTROL_NAMES}
    scores["jawOpen"] = 0.04
    result = DetectionResult(landmarks, scores)
    packet = make_packet(result, 2, 1.0, width=400, height=400)
    source = packet["image_measurements"]
    assert source["status"] == "valid"
    assert source["mouth_opening_center_pixels"] == pytest.approx(10.0)
    assert source["mouth_opening_center_interocular"] == pytest.approx(10 / 140)
    assert source["lip_gap_full_scale_interocular"] == 0.30
    assert source["roll_degrees"] == pytest.approx(0.0)
    assert source["review_flags"] == []
    assert packet["controls"]["lipSeparation"] == pytest.approx((10 / 140) / 0.30)
    assert packet["controls"]["jawOpen"] == 0.04
    # Moving the chin proxy alone must not change either input control.
    landmarks[152, 1] += 0.1
    moved = make_packet(result, 3, 1.1, width=400, height=400)
    assert moved["controls"]["lipSeparation"] == packet["controls"]["lipSeparation"]
    assert moved["controls"]["jawOpen"] == 0.04
    # An artistic full-scale parameter is explicit and clamps to the rig range.
    clamped = make_packet(result, 4, 1.2, width=400, height=400, lip_gap_full_scale=0.02)
    assert clamped["controls"]["lipSeparation"] == 1.0
    assert clamped["image_measurements"]["mouth_opening_center_pixels"] == pytest.approx(10.0)
    assert clamped["image_measurements"]["lip_gap_full_scale_interocular"] == 0.02


def test_unavailable_lip_gap_stays_missing_and_does_not_erase_jaw():
    scores = {name: 0.5 for name in CONTROL_NAMES}
    scores["jawOpen"] = 0.8
    landmarks = np.zeros((478, 3), dtype=float)  # collapsed eye baseline
    result = DetectionResult(landmarks, scores)
    invalid = make_packet(result, 0, 0.0, width=400, height=400)
    assert invalid["valid"] is True
    assert invalid["controls"]["lipSeparation"] is None
    assert invalid["controls"]["jawOpen"] == 0.8
    assert invalid["image_measurements"]["status"] == "invalid_geometry"
    assert invalid["image_measurements"]["mouth_opening_center_pixels"] is None
    assert invalid["image_measurements"]["roll_degrees"] is None
    assert invalid["image_measurements"]["review_flags"] is None
    # Even with a usable eye baseline, nonfinite inner-lip points must not
    # become a numeric opening or serialize as NaN.
    landmarks[33, :2], landmarks[263, :2] = (0.20, 0.10), (0.55, 0.10)
    landmarks[13, 0] = float("nan")
    nonfinite = make_packet(result, 0, 0.0, width=400, height=400)
    assert nonfinite["controls"]["lipSeparation"] is None
    assert nonfinite["controls"]["jawOpen"] == 0.8
    assert nonfinite["image_measurements"]["status"] == "invalid_geometry"
    json.dumps(nonfinite, allow_nan=False)
    missing_size = make_packet(result, 1, 0.1)
    assert missing_size["controls"]["lipSeparation"] is None
    assert missing_size["image_measurements"]["status"] == "missing_or_invalid_image_size"
    no_face = make_packet(None, 2, 0.2, width=400, height=400)
    assert no_face["controls"]["lipSeparation"] is None
    assert no_face["image_measurements"]["status"] == "no_face"
    assert no_face["image_measurements"]["review_flags"] is None
    for scale in (0, -1, float("nan"), float("inf"), True):
        with pytest.raises(ValueError):
            make_packet(result, 3, 0.3, width=400, height=400, lip_gap_full_scale=scale)
    json.dumps(invalid, allow_nan=False)


def test_large_roll_flags_for_review_without_invalidating_or_zeroing_measurement():
    angle = np.deg2rad(-38.0)
    eye_dir = np.array([np.cos(angle), np.sin(angle)])
    vertical = np.array([-np.sin(angle), np.cos(angle)])
    landmarks = np.zeros((478, 3), dtype=float)
    landmarks[33, :2] = (0.2, 0.2)
    landmarks[263, :2] = landmarks[33, :2] + 0.35 * eye_dir
    landmarks[13, :2] = (0.35, 0.35)
    landmarks[14, :2] = landmarks[13, :2] + 0.025 * vertical
    scores = {name: 0.5 for name in CONTROL_NAMES}
    scores["jawOpen"] = 0.08
    packet = make_packet(DetectionResult(landmarks, scores), 0, 0.0, width=400, height=400)
    assert packet["valid"] is True
    assert packet["image_measurements"]["status"] == "valid"
    assert packet["image_measurements"]["roll_degrees"] == pytest.approx(-38.0)
    assert packet["image_measurements"]["review_flags"] == ["large_in_plane_roll"]
    assert packet["image_measurements"]["mouth_opening_center_pixels"] == pytest.approx(10.0)
    assert packet["image_measurements"]["mouth_opening_center_interocular"] == pytest.approx(10 / 140)
    assert packet["controls"]["lipSeparation"] == pytest.approx((10 / 140) / 0.30)
    assert packet["controls"]["jawOpen"] == 0.08


def test_run_releases_camera_and_sends_invalid_on_quit(monkeypatch):
    sent = []
    displayed_text = []
    camera = SimpleNamespace(released=False)
    camera.isOpened = lambda: True
    camera.read = lambda: (True, np.zeros((2, 2, 3), dtype=np.uint8))
    camera.release = lambda: setattr(camera, "released", True)
    cv = SimpleNamespace(
        CAP_ANY=0, CAP_DSHOW=700, COLOR_BGR2RGB=1, WINDOW_NORMAL=0,
        FONT_HERSHEY_SIMPLEX=0, WND_PROP_VISIBLE=0,
        VideoCapture=lambda *args: camera, namedWindow=lambda *args: None,
        cvtColor=lambda img, code: img, flip=lambda img, code: img,
        putText=lambda image, text, *args: displayed_text.append(text), imshow=lambda *args: None,
        waitKey=lambda delay: ord("q"), destroyAllWindows=lambda: None,
    )
    class Detector:
        def __init__(self, model): pass
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def detect(self, rgb):
            return DetectionResult(np.zeros((0, 3)), {**{name: 0.5 for name in CONTROL_NAMES}, "eyeBlinkLeft": 0.73})
    class Sock:
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def sendto(self, payload, address): sent.append((json.loads(payload), address))
    monkeypatch.setitem(sys.modules, "cv2", cv)
    monkeypatch.setattr("facekey.live_capture.FaceDetector", Detector)
    monkeypatch.setattr("facekey.live_capture.socket.socket", lambda *args: Sock())
    run("unused.task", show_landmarks=False)
    assert camera.released
    assert [packet["valid"] for packet, _ in sent] == [True, False]
    assert sent[-1][0]["reason"] == "stopped"
    assert all(address == ("127.0.0.1", 8765) for _, address in sent)
    assert "eyeBlinkLeft: 0.73" in displayed_text
    assert "eyeBlinkRight: missing" in displayed_text
    assert "jawOpen: missing" in displayed_text
