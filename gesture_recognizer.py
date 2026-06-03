from dataclasses import dataclass, field
from enum import Enum

from utils import Cooldown, ExponentialSmoother, euclidean_distance, normalized_to_pixel


class PressPhase(str, Enum):
    NO_HAND = "NO_HAND"
    HOVER = "HOVER"
    PRESSING = "PRESSING"
    PRESSED = "PRESSED"
    RELEASED = "RELEASED"


@dataclass
class PressState:
    phase: PressPhase
    pointer: tuple[int, int] | None = None
    pressed: bool = False
    pressed_key: str | None = None
    hover_key: str | None = None
    palm_width: float = 0.0
    palm_growth: float = 0.0
    index_z_delta: float = 0.0
    hand_motion: float = 0.0


@dataclass
class GestureRecognizer:
    """Recognize a far-distance kiosk press gesture.

    Press is not a thumb-index pinch. It is judged from index-tip pointer hover
    plus a short forward push, estimated by palm-width growth and optional
    MediaPipe z movement.
    """

    press_growth_threshold: float = 0.070
    press_z_threshold: float = 0.035
    release_growth_threshold: float = 0.025
    hand_motion_threshold: float = 0.085
    press_stable_frames: int = 1
    pointer_gain_x: float = 1.55
    pointer_gain_y: float = 1.45
    pointer_smoother: ExponentialSmoother = field(default_factory=lambda: ExponentialSmoother(alpha=0.58))
    cooldown: Cooldown = field(default_factory=lambda: Cooldown(0.42))
    phase: PressPhase = PressPhase.NO_HAND
    previous_palm_width: float | None = None
    previous_hand_center: tuple[float, float] | None = None
    previous_index_z: float | None = None
    anchor_palm_width: float | None = None
    anchor_index_z: float | None = None
    anchor_key: str | None = None
    pressing_frames: int = 0
    active_key: str | None = None

    def update(
        self,
        landmarks: list[tuple[float, ...]] | None,
        frame_size: tuple[int, int],
        hover_key: str | None,
    ) -> PressState:
        if landmarks is None:
            self.reset()
            return PressState(phase=PressPhase.NO_HAND)

        width, height = frame_size
        index_tip = landmarks[8]
        pointer_norm = self.pointer_smoother.update(self._amplify_pointer((index_tip[0], index_tip[1])))
        pointer = normalized_to_pixel(pointer_norm, width, height)

        palm_width = max(0.001, euclidean_distance(landmarks[5], landmarks[17]))
        frame_palm_growth = 0.0
        if self.previous_palm_width is not None:
            frame_palm_growth = palm_width / max(0.001, self.previous_palm_width) - 1.0

        center = self._hand_center(landmarks)
        hand_motion = 0.0
        if self.previous_hand_center is not None:
            hand_motion = euclidean_distance(center, self.previous_hand_center)

        index_z = index_tip[2] if len(index_tip) >= 3 else 0.0
        frame_index_z_delta = 0.0
        if self.previous_index_z is not None:
            # MediaPipe hand z usually becomes smaller when the fingertip moves
            # toward the camera. Positive delta therefore means forward press.
            frame_index_z_delta = self.previous_index_z - index_z

        if hover_key is not None and self.anchor_key != hover_key:
            self.anchor_palm_width = palm_width
            self.anchor_index_z = index_z
            self.anchor_key = hover_key

        if self.anchor_palm_width is None:
            self.anchor_palm_width = palm_width
        if self.anchor_index_z is None:
            self.anchor_index_z = index_z

        # Press is judged against the stable hover anchor, not just the previous
        # frame. This lets a natural, slower forward push still register.
        palm_growth = palm_width / max(0.001, self.anchor_palm_width) - 1.0
        index_z_delta = self.anchor_index_z - index_z

        press_candidate = (
            hover_key is not None
            and hand_motion <= self.hand_motion_threshold
            and (palm_growth >= self.press_growth_threshold or index_z_delta >= self.press_z_threshold)
        )

        pressed = False
        pressed_key = None

        if hover_key is None:
            self.phase = PressPhase.HOVER
            self.pressing_frames = 0
            self.active_key = None
            self.anchor_palm_width = palm_width
            self.anchor_index_z = index_z
            self.anchor_key = None
        elif self.phase == PressPhase.PRESSED:
            released_back = (
                palm_growth <= self.release_growth_threshold
                or index_z_delta <= self.press_z_threshold * 0.35
                or frame_palm_growth <= -self.release_growth_threshold
                or frame_index_z_delta <= -self.press_z_threshold * 0.35
            )
            if released_back:
                self.phase = PressPhase.RELEASED
                self.pressing_frames = 0
                self.active_key = None
                self.anchor_palm_width = palm_width
                self.anchor_index_z = index_z
                self.anchor_key = hover_key
        elif press_candidate:
            if self.active_key != hover_key:
                self.active_key = hover_key
                self.pressing_frames = 0
            self.pressing_frames += 1
            self.phase = PressPhase.PRESSING
            if self.pressing_frames >= self.press_stable_frames and self.cooldown.ready():
                self.phase = PressPhase.PRESSED
                pressed = True
                pressed_key = hover_key
                self.cooldown.trigger()
        else:
            self.phase = PressPhase.HOVER if self.phase != PressPhase.RELEASED else PressPhase.HOVER
            self.pressing_frames = 0
            self.active_key = hover_key

        self.previous_palm_width = palm_width
        self.previous_hand_center = center
        self.previous_index_z = index_z

        return PressState(
            phase=self.phase,
            pointer=pointer,
            pressed=pressed,
            pressed_key=pressed_key,
            hover_key=hover_key,
            palm_width=palm_width,
            palm_growth=palm_growth,
            index_z_delta=index_z_delta,
            hand_motion=hand_motion,
        )

    def reset(self) -> None:
        self.phase = PressPhase.NO_HAND
        self.previous_palm_width = None
        self.previous_hand_center = None
        self.previous_index_z = None
        self.anchor_palm_width = None
        self.anchor_index_z = None
        self.anchor_key = None
        self.pressing_frames = 0
        self.active_key = None
        self.pointer_smoother.value = None

    def _hand_center(self, landmarks: list[tuple[float, ...]]) -> tuple[float, float]:
        points = [landmarks[i] for i in (0, 5, 9, 13, 17)]
        return (
            sum(point[0] for point in points) / len(points),
            sum(point[1] for point in points) / len(points),
        )

    def _amplify_pointer(self, point: tuple[float, float]) -> tuple[float, float]:
        x, y = point
        x = 0.5 + (x - 0.5) * self.pointer_gain_x
        y = 0.5 + (y - 0.5) * self.pointer_gain_y
        return (min(0.98, max(0.02, x)), min(0.98, max(0.02, y)))
