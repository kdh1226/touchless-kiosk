import math
import time
from dataclasses import dataclass
from typing import Tuple


Point = Tuple[float, float]


def euclidean_distance(p1: Point, p2: Point) -> float:
    """Return the 2D Euclidean distance between two normalized points."""
    return math.hypot(p1[0] - p2[0], p1[1] - p2[1])


def point_to_segment_distance(point: Point, start: Point, end: Point) -> float:
    """Return the shortest 2D distance from a point to a line segment."""
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    segment_length_sq = dx * dx + dy * dy
    if segment_length_sq == 0:
        return euclidean_distance(point, start)

    t = ((point[0] - start[0]) * dx + (point[1] - start[1]) * dy) / segment_length_sq
    t = max(0.0, min(1.0, t))
    closest = (start[0] + t * dx, start[1] + t * dy)
    return euclidean_distance(point, closest)


def normalized_to_pixel(point: Point, width: int, height: int) -> Tuple[int, int]:
    """Convert a MediaPipe normalized point into image pixel coordinates."""
    x = max(0, min(width - 1, int(point[0] * width)))
    y = max(0, min(height - 1, int(point[1] * height)))
    return x, y


def map_range(value: float, in_min: float, in_max: float, out_min: float, out_max: float) -> float:
    """Map value from one numeric range to another and clamp the input range."""
    if in_max == in_min:
        return out_min

    clamped = max(in_min, min(in_max, value))
    ratio = (clamped - in_min) / (in_max - in_min)
    return out_min + ratio * (out_max - out_min)


@dataclass
class ExponentialSmoother:
    """Simple previous/current-frame smoothing for noisy hand coordinates."""

    alpha: float = 0.25
    value: Point | None = None

    def update(self, new_value: Point) -> Point:
        if self.value is None:
            self.value = new_value
            return new_value

        x = self.alpha * new_value[0] + (1.0 - self.alpha) * self.value[0]
        y = self.alpha * new_value[1] + (1.0 - self.alpha) * self.value[1]
        self.value = (x, y)
        return self.value


@dataclass
class Cooldown:
    """Prevent repeated actions from firing every frame."""

    seconds: float
    last_action_time: float = 0.0

    def ready(self) -> bool:
        return time.time() - self.last_action_time >= self.seconds

    def trigger(self) -> None:
        self.last_action_time = time.time()
