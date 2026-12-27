"""MediaPipe face landmarks, returned as approximate image measurements."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray


@dataclass(frozen=True)
class DetectionResult:
    """Normalized x/y/z coordinates and optional approximate blendshape scores."""

    landmarks: NDArray[np.float64]
    blendshapes: dict[str, float]
    face_transform: NDArray[np.float64] | None = None


class FaceDetector:
    """Detect a single face independently per frame, with no network access.

    A separately acquired MediaPipe Face Landmarker .task model is required.
    IMAGE mode makes results independent of frame navigation order.
    """

    def __init__(self, model_path: str | Path, *, min_detection_confidence: float = 0.5,
                 output_blendshapes: bool = True, output_transform: bool = False) -> None:
        model = Path(model_path).expanduser()
        if not model.is_file():
            raise FileNotFoundError(f"Face Landmarker model not found: {model}")
        import mediapipe as mp
        from mediapipe.tasks import python
        from mediapipe.tasks.python import vision

        self._mp = mp
        options = vision.FaceLandmarkerOptions(
            base_options=python.BaseOptions(model_asset_path=str(model)),
            running_mode=vision.RunningMode.IMAGE,
            num_faces=1,
            min_face_detection_confidence=min_detection_confidence,
            output_face_blendshapes=output_blendshapes,
            output_facial_transformation_matrixes=output_transform,
        )
        self._detector = vision.FaceLandmarker.create_from_options(options)

    def detect(self, rgb: NDArray[np.uint8]) -> DetectionResult | None:
        """Return one face or None; input is an RGB uint8 image (H, W, 3)."""
        if rgb.ndim != 3 or rgb.shape[2] != 3 or rgb.dtype != np.uint8:
            raise ValueError("Expected an RGB uint8 image of shape (height, width, 3)")
        image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB,
                               data=np.ascontiguousarray(rgb))
        result = self._detector.detect(image)
        if not result.face_landmarks:
            return None
        points = np.asarray([(p.x, p.y, p.z) for p in result.face_landmarks[0]], dtype=np.float64)
        shapes = ({item.category_name: float(item.score) for item in result.face_blendshapes[0]}
                  if result.face_blendshapes else {})
        matrices = result.facial_transformation_matrixes
        transform = np.array(matrices[0], dtype=float, copy=True) if matrices else None
        return DetectionResult(points, shapes, transform)

    def close(self) -> None:
        self._detector.close()

    def __enter__(self) -> FaceDetector:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
