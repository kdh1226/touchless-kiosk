import time

import cv2

from gesture_recognizer import GestureRecognizer, PressPhase, PressState
from hand_detector import HandDetector
from kiosk_controller import KioskController
from kiosk_ui import KioskUI


WINDOW_NAME = "McDonald's Touchless Kiosk"
CAMERA_WIDTH = 960
CAMERA_HEIGHT = 540
CAMERA_FPS = 30
KIOSK_WIDTH = 1280
KIOSK_HEIGHT = 720


def configure_camera(cap: cv2.VideoCapture) -> None:
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, CAMERA_WIDTH)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAMERA_HEIGHT)
    cap.set(cv2.CAP_PROP_FPS, CAMERA_FPS)
    actual_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    actual_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    print(f"Camera resolution: {actual_width}x{actual_height}")


def main() -> None:
    print("McDonald's Touchless Kiosk")
    print("Point with your index finger. Push your hand toward the camera to press.")
    print("Press ESC or q to quit.")

    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        raise RuntimeError("Cannot open webcam. Check camera permission or device index.")
    configure_camera(cap)

    detector = HandDetector()
    recognizer = GestureRecognizer()
    controller = KioskController()
    ui = KioskUI(width=KIOSK_WIDTH, height=KIOSK_HEIGHT)

    cv2.namedWindow(WINDOW_NAME, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(WINDOW_NAME, KIOSK_WIDTH, KIOSK_HEIGHT)

    previous_time = time.time()
    last_action = "ready"
    press_state = PressState(phase=PressPhase.NO_HAND)

    try:
        while True:
            success, frame = cap.read()
            if not success:
                print("Failed to read webcam frame.")
                break

            if controller.auto_reset_if_due(delay_seconds=5.0):
                recognizer.reset()
                press_state = PressState(phase=PressPhase.NO_HAND)
                last_action = "auto reset"

            frame = cv2.flip(frame, 1)
            hand = detector.detect(frame)
            frame_size = (KIOSK_WIDTH, KIOSK_HEIGHT)

            ui.layout(controller)
            hover_button = ui.hit_test(press_state.pointer)
            hover_key = hover_button.key if hover_button is not None else None

            if hand is None:
                recognizer.reset()
                ui.reset_scroll_gesture()
                press_state = PressState(phase=PressPhase.NO_HAND)
            else:
                # First pass uses the previous pointer to decide hover. The
                # second hit-test below corrects hover for the newly smoothed
                # pointer before applying a press action.
                press_state = recognizer.update(hand.landmarks, frame_size, hover_key)
                scroll_action = ui.update_scroll(press_state, controller)
                if scroll_action is not None:
                    last_action = scroll_action
                ui.layout(controller)
                hover_button = ui.hit_test(press_state.pointer)
                hover_key = hover_button.key if hover_button is not None else None
                press_state.hover_key = hover_key

                if press_state.pressed and press_state.pressed_key is not None:
                    pressed_button = next((button for button in ui.buttons if button.key == press_state.pressed_key), None)
                    if pressed_button is not None:
                        last_action = controller.handle_action(pressed_button.action, pressed_button.payload)
                elif press_state.phase == PressPhase.HOVER and hover_button is not None:
                    last_action = f"hover {hover_button.label}"

            current_time = time.time()
            fps = 1.0 / max(current_time - previous_time, 1e-6)
            previous_time = current_time

            canvas = ui.draw(controller, press_state, fps, last_action)
            cv2.imshow(WINDOW_NAME, canvas)

            key = cv2.waitKey(1) & 0xFF
            if key in (27, ord("q")):
                break
            if key == ord("f"):
                cv2.setWindowProperty(WINDOW_NAME, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)
    finally:
        detector.close()
        cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
