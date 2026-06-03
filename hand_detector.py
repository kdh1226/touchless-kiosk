from dataclasses import dataclass
from pathlib import Path
import time
from typing import Any
from urllib.request import urlretrieve

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks import python
from mediapipe.tasks.python import vision


@dataclass
class HandResult:
    landmarks: list[tuple[float, float, float]]
    handedness: str
    raw_landmarks: Any


def correct_handedness_for_mirrored_frame(handedness: str) -> str:
    """Swap MediaPipe handedness for the horizontally flipped preview frame.

    main.py flips webcam frames with cv2.flip(frame, 1) before detection so
    the preview feels like a mirror. In this setup MediaPipe can report the
    opposite label from the user's physical hand, so we normalize it here.
    """
    if handedness == "Left":
        return "Right"
    if handedness == "Right":
        return "Left"
    return handedness


class HandDetector:
    """MediaPipe Tasks HandLandmarker wrapper for 21-landmark hand detection."""

    def __init__(
        self,
        max_num_hands: int = 1,
        min_detection_confidence: float = 0.5,
        min_tracking_confidence: float = 0.5,
    ) -> None:
        model_path = self._ensure_model()
        options = vision.HandLandmarkerOptions(
            base_options=python.BaseOptions(model_asset_path=str(model_path)),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=max_num_hands,
            min_hand_detection_confidence=min_detection_confidence,
            min_hand_presence_confidence=0.5,
            min_tracking_confidence=min_tracking_confidence,
        )
        self.landmarker = vision.HandLandmarker.create_from_options(options)
        self.connections = vision.HandLandmarksConnections.HAND_CONNECTIONS
        self._last_timestamp_ms = 0

    def detect(self, frame_bgr) -> HandResult | None:
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        rgb = np.ascontiguousarray(rgb)
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)

        timestamp_ms = int(time.time() * 1000)
        if timestamp_ms <= self._last_timestamp_ms:
            timestamp_ms = self._last_timestamp_ms + 1
        self._last_timestamp_ms = timestamp_ms

        results = self.landmarker.detect_for_video(image, timestamp_ms)

        if not results.hand_landmarks:
            return None

        raw_landmarks = results.hand_landmarks[0]
        handedness = "Unknown"
        if results.handedness and results.handedness[0]:
            handedness = results.handedness[0][0].category_name
        handedness = correct_handedness_for_mirrored_frame(handedness)

        landmarks = [(lm.x, lm.y, lm.z) for lm in raw_landmarks]
        return HandResult(landmarks=landmarks, handedness=handedness, raw_landmarks=raw_landmarks)

    def draw_landmarks(self, frame_bgr, hand_result: HandResult) -> None:
        height, width = frame_bgr.shape[:2]
        points = []
        for lm in hand_result.raw_landmarks:
            x = max(0, min(width - 1, int(lm.x * width)))
            y = max(0, min(height - 1, int(lm.y * height)))
            points.append((x, y))

        for connection in self.connections:
            cv2.line(frame_bgr, points[connection.start], points[connection.end], (0, 200, 255), 2)
        for idx, point in enumerate(points):
            radius = 5 if idx in (4, 8, 12, 16, 20) else 3
            cv2.circle(frame_bgr, point, radius, (0, 255, 0), cv2.FILLED)

    def close(self) -> None:
        self.landmarker.close()

    def _ensure_model(self) -> Path:
        model_dir = Path(__file__).resolve().parent / "models"
        model_dir.mkdir(exist_ok=True)
        model_path = model_dir / "hand_landmarker.task"
        if model_path.exists():
            return model_path

        url = "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"
        print("Downloading MediaPipe HandLandmarker model...")
        urlretrieve(url, model_path)
        return model_path
