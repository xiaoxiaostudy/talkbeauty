"""MediaPipe FaceLandmarker wrapper with offline model resolution and adaptive EMA smoothing."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional
import urllib.request

import cv2
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision
import numpy as np

MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/face_landmarker/"
    "face_landmarker/float16/1/face_landmarker.task"
)

# Canonical MediaPipe 468/478 face region landmark indices
FACE_OVAL = [
    10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288,
    397, 365, 379, 378, 400, 377, 152, 148, 176, 149, 150, 136,
    172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109,
]

LEFT_EYE = [
    33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246,
]

RIGHT_EYE = [
    362, 382, 381, 380, 374, 373, 390, 249, 263, 466, 388, 387, 386, 385, 384, 398,
]

LEFT_EYEBROW = [70, 63, 105, 66, 107, 55, 65, 52, 53, 46]
RIGHT_EYEBROW = [300, 293, 334, 296, 336, 285, 295, 282, 283, 276]

LIPS_OUTER = [
    61, 146, 91, 181, 84, 17, 314, 405, 321, 375, 291,
    409, 270, 269, 267, 0, 37, 39, 40, 185,
]

LEFT_NOSTRIL = [60, 75, 59, 235, 166, 79, 218]
RIGHT_NOSTRIL = [290, 305, 289, 455, 392, 309, 438]

# Jawline & cheek contour points for subtle slimming
LEFT_JAW_SLIM = [234, 93, 132, 58, 172, 136]
RIGHT_JAW_SLIM = [454, 323, 361, 288, 397, 365]
NOSE_CENTER_IDX = 4
CHIN_IDX = 152
FOREHEAD_IDX = 10
NOSE_BRIDGE_IDX = 168


def resolve_model_path(explicit_path: Optional[str | Path] = None) -> Path:
    """Locate face_landmarker.task locally or download it to user cache."""
    candidates = []
    if explicit_path:
        candidates.append(Path(explicit_path))
    env_path = os.environ.get("TALKBEAUTY_MODEL")
    if env_path:
        candidates.append(Path(env_path))

    # Relative to package/repo root: <repo>/models/face_landmarker.task
    pkg_dir = Path(__file__).resolve().parent
    candidates.append(pkg_dir / "models" / "face_landmarker.task")
    candidates.append(pkg_dir.parent.parent / "models" / "face_landmarker.task")
    candidates.append(Path.cwd() / "models" / "face_landmarker.task")

    for p in candidates:
        if p.is_file() and p.stat().st_size > 100_000:
            return p

    cache_path = Path.home() / ".cache" / "talkbeauty" / "face_landmarker.task"
    if cache_path.is_file() and cache_path.stat().st_size > 100_000:
        return cache_path

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    urllib.request.urlretrieve(MODEL_URL, str(cache_path))
    return cache_path


class LandmarkSmoother:
    """Adaptive temporal EMA smoother to eliminate jitter without lag during head turns."""

    def __init__(
        self,
        min_alpha: float = 0.32,
        max_alpha: float = 0.80,
        max_miss_frames: int = 4,
    ) -> None:
        self.min_alpha = min_alpha
        self.max_alpha = max_alpha
        self.max_miss_frames = max_miss_frames
        self._prev: Optional[np.ndarray] = None
        self._miss_count: int = 0

    def reset(self) -> None:
        self._prev = None
        self._miss_count = 0

    def update(self, pts: Optional[np.ndarray]) -> Optional[np.ndarray]:
        if pts is None:
            if self._prev is not None and self._miss_count < self.max_miss_frames:
                self._miss_count += 1
                return self._prev.copy()
            self._prev = None
            return None

        self._miss_count = 0
        if self._prev is None or self._prev.shape != pts.shape:
            self._prev = pts.astype(np.float32).copy()
            return self._prev.copy()

        # Normalize motion by current face width
        face_w = max(1.0, float(np.max(pts[:, 0]) - np.min(pts[:, 0])))
        motion = float(np.mean(np.linalg.norm(pts - self._prev, axis=1))) / face_w

        # Scene cut / large jump -> snap immediately
        if motion > 0.25:
            self._prev = pts.astype(np.float32).copy()
            return self._prev.copy()

        # Smooth when still, responsive when moving
        t = min(1.0, motion / 0.04)
        alpha = self.min_alpha + (self.max_alpha - self.min_alpha) * t
        self._prev = (alpha * pts + (1.0 - alpha) * self._prev).astype(np.float32)
        return self._prev.copy()


class FaceTracker:
    """Thin wrapper around MediaPipe FaceLandmarker returning pixel coordinates (N, 2)."""

    def __init__(
        self,
        model_path: Optional[str | Path] = None,
        min_confidence: float = 0.45,
        smooth_temporal: bool = True,
    ) -> None:
        resolved = resolve_model_path(model_path)
        base_options = mp_python.BaseOptions(model_asset_path=str(resolved))
        options = vision.FaceLandmarkerOptions(
            base_options=base_options,
            running_mode=vision.RunningMode.IMAGE,
            num_faces=1,
            min_face_detection_confidence=min_confidence,
            min_face_presence_confidence=min_confidence,
            min_tracking_confidence=min_confidence,
        )
        self._landmarker = vision.FaceLandmarker.create_from_options(options)
        self._smoother = LandmarkSmoother() if smooth_temporal else None

    def detect(self, frame_bgr: np.ndarray) -> Optional[np.ndarray]:
        h, w = frame_bgr.shape[:2]
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        result = self._landmarker.detect(mp_img)

        pts: Optional[np.ndarray] = None
        if result.face_landmarks:
            lm = result.face_landmarks[0]
            pts = np.array([[p.x * w, p.y * h] for p in lm], dtype=np.float32)

        if self._smoother is not None:
            return self._smoother.update(pts)
        return pts

    def reset_smoother(self) -> None:
        if self._smoother is not None:
            self._smoother.reset()

    def close(self) -> None:
        if self._landmarker is not None:
            self._landmarker.close()
            self._landmarker = None

    def __enter__(self) -> "FaceTracker":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()
