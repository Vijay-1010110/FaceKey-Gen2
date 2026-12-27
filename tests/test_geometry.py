import math
import unittest

import numpy as np

from facekey.calibration.neutral import NeutralCalibration
from facekey.geometry.measurements import (MeasurementFrame, in_plane_roll_review_flags,
                                           lip_separation_control, measure_landmarks)
from facekey.tracking import topology as t


def synthetic_face():
    """Return an unmirrored 400x400 landmark array with symmetric lips."""
    xy = np.zeros((478, 2), dtype=float)
    xy[t.RIGHT_EYE] = (80, 40)
    xy[t.LEFT_EYE] = (220, 40)
    xy[t.CHIN] = (150, 200)
    xy[t.NOSE] = (150, 70)
    for seq, amplitude in ((t.UPPER_OUTER_LIP, -15), (t.UPPER_INNER_LIP, -5),
                           (t.LOWER_INNER_LIP, 5), (t.LOWER_OUTER_LIP, 15)):
        for i, index in enumerate(seq):
            xy[index] = (100 + 10 * i, 105 + amplitude * math.sin(math.pi * i / 10))
    return xy / 400


class GeometryTests(unittest.TestCase):
    def test_projected_values_and_normalization(self):
        result = measure_landmarks(synthetic_face(), 400, 400)
        self.assertTrue(result.tracking_valid)
        self.assertAlmostEqual(result.raw["mouth_width"], 100)
        self.assertAlmostEqual(result.raw["mouth_opening_center"], 10)
        self.assertAlmostEqual(result.raw["mouth_opening_max"], 10)
        self.assertAlmostEqual(result.raw["upper_lip_height"], 10)
        self.assertAlmostEqual(result.raw["lower_lip_height"], 10)
        self.assertAlmostEqual(result.raw["upper_lip_curvature"], -15)
        self.assertAlmostEqual(result.raw["lower_lip_curvature"], 15)
        expected_area = sum(100 * math.sin(math.pi * i / 10) for i in range(1, 10))
        self.assertAlmostEqual(result.raw["mouth_opening_area"], expected_area)
        self.assertAlmostEqual(result.normalized["mouth_opening_area"], expected_area / 140**2)
        self.assertAlmostEqual(result.normalized["mouth_width"], 100 / 140)
        self.assertAlmostEqual(result.raw["lip_asymmetry"], 0)

    def test_similarity_transform_leaves_normalized_values_unchanged(self):
        source = synthetic_face()
        angle = math.radians(25)
        rotation = np.array([[math.cos(angle), -math.sin(angle)],
                             [math.sin(angle), math.cos(angle)]])
        transformed = (source @ rotation.T) * 1.2 + np.array([0.2, 0.1])
        first = measure_landmarks(source, 400, 400)
        second = measure_landmarks(transformed, 400, 400)
        for key in first.normalized:
            self.assertAlmostEqual(first.normalized[key], second.normalized[key], places=10, msg=key)
        self.assertAlmostEqual(second.roll_degrees, 25)

    def test_jaw_proxy_and_mouth_opening_are_independent(self):
        neutral = synthetic_face()
        moved = neutral.copy()
        moved[t.CHIN, 1] += 20 / 400
        initial = measure_landmarks(neutral, 400, 400)
        current = measure_landmarks(moved, 400, 400)
        calibration = NeutralCalibration.from_frames([initial])
        delta = calibration.delta(current)
        self.assertAlmostEqual(delta["chin_y"], 20 / 140)
        self.assertAlmostEqual(delta["mouth_opening_center"], 0)

    def test_lip_closure_does_not_require_chin_motion(self):
        face = synthetic_face()
        initial = measure_landmarks(face, 400, 400)
        face[13, 1] = face[14, 1] = 105 / 400
        closed = measure_landmarks(face, 400, 400)
        self.assertAlmostEqual(closed.raw["mouth_opening_center"], 0)
        self.assertAlmostEqual(closed.raw["chin_y"], initial.raw["chin_y"])

    def test_collapsed_eye_baseline_is_invalid(self):
        face = synthetic_face()
        face[t.LEFT_EYE] = face[t.RIGHT_EYE]
        self.assertFalse(measure_landmarks(face, 400, 400).tracking_valid)

    def test_lip_separation_mapping_is_bounded_and_missing_explicit(self):
        frame = measure_landmarks(synthetic_face(), 400, 400)
        self.assertAlmostEqual(lip_separation_control(frame), (10 / 140) / 0.30)
        self.assertEqual(lip_separation_control(frame, 0.01), 1.0)
        self.assertIsNone(lip_separation_control(None))
        self.assertIsNone(lip_separation_control(MeasurementFrame({}, {}, False, None)))
        for value in (float('nan'), float('inf'), -0.01):
            corrupt = MeasurementFrame({}, {'mouth_opening_center': value}, True, None)
            self.assertIsNone(lip_separation_control(corrupt))

    def test_large_in_plane_roll_is_a_review_cue_not_a_validity_rule(self):
        self.assertIsNone(in_plane_roll_review_flags(None))
        self.assertIsNone(in_plane_roll_review_flags(MeasurementFrame({}, {}, False, 40.0)))
        self.assertIsNone(in_plane_roll_review_flags(MeasurementFrame({}, {}, True, float('nan'))))
        for roll in (-30.0, 0.0, 30.0):
            self.assertEqual(in_plane_roll_review_flags(MeasurementFrame({}, {}, True, roll)), [])
        for roll in (-30.01, 30.01):
            self.assertEqual(in_plane_roll_review_flags(MeasurementFrame({}, {}, True, roll)), ['large_in_plane_roll'])

    def test_invalid_input_and_calibration_round_trip(self):
        self.assertFalse(measure_landmarks(np.zeros((2, 3)), 400, 400).tracking_valid)
        corrupt = synthetic_face()
        corrupt[t.CHIN, 0] = np.nan
        self.assertFalse(measure_landmarks(corrupt, 400, 400).tracking_valid)
        self.assertFalse(measure_landmarks(synthetic_face(), 0, 400).tracking_valid)
        valid = measure_landmarks(synthetic_face(), 400, 400)
        cal = NeutralCalibration.from_frames([valid, valid])
        restored = NeutralCalibration.from_dict(cal.to_dict())
        self.assertEqual(restored.frame_count, 2)
        self.assertAlmostEqual(restored.delta(valid)["chin_y"], 0)
        with self.assertRaises(ValueError):
            NeutralCalibration.from_frames([])


if __name__ == "__main__":
    unittest.main()
