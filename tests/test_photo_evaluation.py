from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from facekey.photo_evaluation import analyze_photo, eye_apertures
from facekey.tracking.detector import DetectionResult


def test_eye_apertures_are_scaled_projected_distances():
    points = np.zeros((478, 3), dtype=float)
    points[33, :2] = (0.25, 0.5)
    points[263, :2] = (0.75, 0.5)
    points[159, :2], points[145, :2] = (0.3, 0.4), (0.3, 0.6)
    points[386, :2], points[374, :2] = (0.7, 0.45), (0.7, 0.55)
    result = eye_apertures(points, 200, 100)
    assert result == pytest.approx({"right_eye_gap": 0.2, "left_eye_gap": 0.1})
    points[159, 0] = float("nan")
    assert eye_apertures(points, 200, 100) is None
    assert eye_apertures(None, 200, 100) is None


def test_no_face_and_unreadable_image_stay_explicit(tmp_path: Path):
    class NoFace:
        def detect(self, rgb):
            assert rgb.shape == (16, 20, 3)
            return None

    path = tmp_path / "blank.png"
    Image.new("RGB", (20, 16)).save(path)
    sample = analyze_photo(path, NoFace())
    assert sample["status"] == "no_face"
    assert sample["controls"] is None
    assert sample["lip_gap_mapping"] is None
    assert sample["roll_degrees"] is None
    assert sample["review_flags"] is None
    assert sample["raw_image_measurements"] is None
    assert sample["normalized_image_measurements"] is None
    unreadable = analyze_photo(tmp_path / "missing.png", NoFace())
    assert unreadable["status"] == "image_error"
    assert unreadable["landmarks_normalized"] is None


def test_photo_retains_raw_and_normalized_gap_and_separate_jaw(tmp_path: Path):
    landmarks = np.zeros((478, 3), dtype=float)
    landmarks[33, :2], landmarks[263, :2] = (0.20, 0.10), (0.55, 0.10)
    landmarks[13, :2], landmarks[14, :2] = (0.35, 0.25), (0.35, 0.275)

    class Face:
        def detect(self, rgb):
            return DetectionResult(landmarks, {"jawOpen": 0.04})

    path = tmp_path / "blank.png"
    Image.new("RGB", (400, 400)).save(path)
    sample = analyze_photo(path, Face())
    assert sample["status"] == "detected"
    assert sample["raw_image_measurements"]["mouth_opening_center"] == pytest.approx(10)
    assert sample["normalized_image_measurements"]["mouth_opening_center"] == pytest.approx(10 / 140)
    assert sample["controls"]["jawOpen"] == 0.04
    assert sample["controls"]["lipSeparation"] == pytest.approx((10 / 140) / 0.30)
    assert sample["lip_gap_mapping"]["lip_gap_full_scale_interocular"] == 0.30
    assert sample["roll_degrees"] == pytest.approx(0.0)
    assert sample["review_flags"] == []


def test_photo_large_roll_warns_without_discarding_original_observations(tmp_path: Path):
    angle = np.deg2rad(38.0)
    eye_dir = np.array([np.cos(angle), np.sin(angle)])
    vertical = np.array([-np.sin(angle), np.cos(angle)])
    landmarks = np.zeros((478, 3), dtype=float)
    landmarks[33, :2] = (0.2, 0.2)
    landmarks[263, :2] = landmarks[33, :2] + 0.35 * eye_dir
    landmarks[13, :2] = (0.35, 0.35)
    landmarks[14, :2] = landmarks[13, :2] + 0.025 * vertical

    class Face:
        def detect(self, rgb):
            return DetectionResult(landmarks, {"jawOpen": 0.04})

    path = tmp_path / "blank.png"
    Image.new("RGB", (400, 400)).save(path)
    sample = analyze_photo(path, Face())
    assert sample["status"] == "detected"
    assert sample["roll_degrees"] == pytest.approx(38.0)
    assert sample["review_flags"] == ["large_in_plane_roll"]
    assert sample["lip_gap_mapping"]["review_flags"] == sample["review_flags"]
    assert sample["raw_image_measurements"]["mouth_opening_center"] == pytest.approx(10)
    assert sample["normalized_image_measurements"]["mouth_opening_center"] == pytest.approx(10 / 140)
    assert sample["controls"]["jawOpen"] == 0.04
