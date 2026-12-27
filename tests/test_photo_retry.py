from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from facekey.live_capture import CONTROL_NAMES
from facekey.photo_retry import _annotated, _square_bounds, diagnose_photo
from facekey.tracking.detector import DetectionResult


def _face():
    landmarks = np.full((478, 3), 0.5, dtype=float)
    landmarks[33, :2], landmarks[263, :2] = (0.25, 0.35), (0.75, 0.35)
    landmarks[13, :2], landmarks[14, :2] = (0.45, 0.55), (0.45, 0.60)
    scores = {name: 0.5 for name in CONTROL_NAMES}
    scores["jawOpen"] = 0.1
    return DetectionResult(landmarks, scores)


def test_retry_preserves_original_and_records_transform(tmp_path: Path):
    path = tmp_path / "input.png"
    Image.new("RGB", (200, 100), (20, 40, 60)).save(path)
    before = path.read_bytes()

    class Detector:
        count = 0
        def detect(self, rgb):
            self.count += 1
            return _face()

    detector = Detector()
    result, crop = diagnose_photo(path, detector, output_size=128)
    assert detector.count == 3  # original, rotated and retry
    assert result["status"] == "retry_completed"
    assert result["selection"].startswith("none")
    assert result["original"]["controls"]["jawOpen"] == 0.1
    assert result["retry"]["controls"]["jawOpen"] == 0.1
    assert result["original"]["raw_image_measurements"]["mouth_opening_center"] == pytest.approx(5)
    assert result["retry"]["raw_image_measurements"]["mouth_opening_center"] == pytest.approx(6.4)
    assert result["transform"]["source_size_after_exif_pixels"] == [200, 100]
    assert result["transform"]["rotation_ccw_degrees"] == pytest.approx(0)
    assert result["transform"]["crop_box_rotated_xyxy_pixels"][1] < 0
    assert result["transform"]["output_size_pixels"] == [128, 128]
    assert crop is not None and crop.size == (128, 128)
    assert crop.getpixel((0, 0)) == (255, 255, 255)
    assert path.read_bytes() == before
    assert _annotated(crop, result["retry"]).size == crop.size


def test_missing_original_face_skips_retry_without_inventing_values(tmp_path: Path):
    path = tmp_path / "blank.png"
    Image.new("RGB", (40, 30)).save(path)

    class Detector:
        count = 0
        def detect(self, rgb):
            self.count += 1
            return None

    detector = Detector()
    result, crop = diagnose_photo(path, detector, output_size=128)
    assert detector.count == 1
    assert crop is None
    assert result["original"]["status"] == "no_face"
    assert result["status"] == "retry_skipped"
    assert result["rotated_pass"] is None and result["retry"] is None


def test_invalid_crop_bounds_and_parameters_fail_explicitly(tmp_path: Path):
    with pytest.raises(ValueError):
        _square_bounds([[float("nan"), float("nan")]], 100, 100, 1.9)
    with pytest.raises(ValueError):
        diagnose_photo(tmp_path / "no-image.png", object(), crop_scale=float("nan"))
    with pytest.raises(ValueError):
        diagnose_photo(tmp_path / "no-image.png", object(), output_size=9999)
    with pytest.raises(ValueError):
        diagnose_photo(tmp_path / "no-image.png", object(), full_scale=0)
