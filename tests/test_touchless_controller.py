import unittest

from gesture_recognizer import GestureRecognizer, PressPhase, PressState
from hand_detector import correct_handedness_for_mirrored_frame
from kiosk_controller import KioskController, MenuItem
from kiosk_ui import KioskUI, MENU_IMAGE_SLOTS


def make_landmarks(
    *,
    index_tip=(0.50, 0.50, 0.0),
    palm_left=(0.44, 0.65, 0.0),
    palm_right=(0.56, 0.65, 0.0),
    offset=(0.0, 0.0),
) -> list[tuple[float, float, float]]:
    ox, oy = offset
    points = [(0.50 + ox, 0.80 + oy, 0.0)] * 21
    points[0] = (0.50 + ox, 0.85 + oy, 0.0)
    points[4] = (0.40 + ox, 0.55 + oy, 0.0)
    points[5] = (palm_left[0] + ox, palm_left[1] + oy, palm_left[2])
    points[8] = (index_tip[0] + ox, index_tip[1] + oy, index_tip[2])
    points[9] = (0.50 + ox, 0.64 + oy, 0.0)
    points[12] = (0.53 + ox, 0.48 + oy, 0.0)
    points[13] = (0.54 + ox, 0.66 + oy, 0.0)
    points[17] = (palm_right[0] + ox, palm_right[1] + oy, palm_right[2])
    return points


def make_press_sequence():
    return [
        make_landmarks(palm_left=(0.44, 0.65, 0.0), palm_right=(0.56, 0.65, 0.0), index_tip=(0.50, 0.50, 0.0)),
        make_landmarks(palm_left=(0.42, 0.65, 0.0), palm_right=(0.58, 0.65, 0.0), index_tip=(0.50, 0.50, -0.04)),
        make_landmarks(palm_left=(0.40, 0.65, 0.0), palm_right=(0.60, 0.65, 0.0), index_tip=(0.50, 0.50, -0.08)),
    ]


class PressRecognizerTest(unittest.TestCase):
    def test_press_on_hovered_button_clicks_once(self):
        recognizer = GestureRecognizer(press_stable_frames=2)
        sequence = make_press_sequence()

        first = recognizer.update(sequence[0], (1280, 720), "item:bigmac")
        second = recognizer.update(sequence[1], (1280, 720), "item:bigmac")
        third = recognizer.update(sequence[2], (1280, 720), "item:bigmac")

        self.assertFalse(first.pressed)
        self.assertEqual(second.phase, PressPhase.PRESSING)
        self.assertTrue(third.pressed)
        self.assertEqual(third.pressed_key, "item:bigmac")
        self.assertEqual(third.phase, PressPhase.PRESSED)

    def test_slow_forward_push_clicks_from_hover_anchor(self):
        recognizer = GestureRecognizer()
        sequence = [
            make_landmarks(palm_left=(0.44, 0.65, 0.0), palm_right=(0.56, 0.65, 0.0), index_tip=(0.50, 0.50, 0.0)),
            make_landmarks(palm_left=(0.435, 0.65, 0.0), palm_right=(0.565, 0.65, 0.0), index_tip=(0.50, 0.50, -0.01)),
            make_landmarks(palm_left=(0.43, 0.65, 0.0), palm_right=(0.57, 0.65, 0.0), index_tip=(0.50, 0.50, -0.02)),
        ]

        recognizer.update(sequence[0], (1280, 720), "item:bigmac")
        middle = recognizer.update(sequence[1], (1280, 720), "item:bigmac")
        clicked = recognizer.update(sequence[2], (1280, 720), "item:bigmac")

        self.assertTrue(middle.pressed or clicked.pressed)
        self.assertEqual((middle.pressed_key or clicked.pressed_key), "item:bigmac")

    def test_pointer_movement_is_amplified_for_comfort(self):
        recognizer = GestureRecognizer()
        state = recognizer.update(make_landmarks(index_tip=(0.60, 0.50, 0.0)), (1280, 720), "item:bigmac")

        self.assertIsNotNone(state.pointer)
        self.assertGreater(state.pointer[0], int(0.60 * 1280))

    def test_press_hold_does_not_repeat(self):
        recognizer = GestureRecognizer(press_stable_frames=2)
        sequence = make_press_sequence()

        recognizer.update(sequence[0], (1280, 720), "item:bigmac")
        recognizer.update(sequence[1], (1280, 720), "item:bigmac")
        clicked = recognizer.update(sequence[2], (1280, 720), "item:bigmac")
        held = recognizer.update(sequence[2], (1280, 720), "item:bigmac")

        self.assertTrue(clicked.pressed)
        self.assertFalse(held.pressed)
        self.assertEqual(held.phase, PressPhase.PRESSED)

    def test_release_then_press_again(self):
        recognizer = GestureRecognizer(press_stable_frames=2)
        recognizer.cooldown.seconds = 0
        sequence = make_press_sequence()

        recognizer.update(sequence[0], (1280, 720), "item:bigmac")
        recognizer.update(sequence[1], (1280, 720), "item:bigmac")
        first_click = recognizer.update(sequence[2], (1280, 720), "item:bigmac")
        released = recognizer.update(sequence[0], (1280, 720), "item:bigmac")
        recognizer.update(sequence[1], (1280, 720), "item:bigmac")
        second_click = recognizer.update(sequence[2], (1280, 720), "item:bigmac")

        self.assertTrue(first_click.pressed)
        self.assertIn(released.phase, (PressPhase.RELEASED, PressPhase.HOVER))
        self.assertTrue(second_click.pressed)

    def test_no_hover_never_presses(self):
        recognizer = GestureRecognizer(press_stable_frames=2)
        sequence = make_press_sequence()

        recognizer.update(sequence[0], (1280, 720), None)
        recognizer.update(sequence[1], (1280, 720), None)
        state = recognizer.update(sequence[2], (1280, 720), None)

        self.assertFalse(state.pressed)
        self.assertIsNone(state.pressed_key)

    def test_fast_hand_motion_blocks_press(self):
        recognizer = GestureRecognizer(press_stable_frames=2)
        first = make_press_sequence()[0]
        moved = make_landmarks(
            palm_left=(0.42, 0.65, 0.0),
            palm_right=(0.58, 0.65, 0.0),
            index_tip=(0.50, 0.50, -0.06),
            offset=(0.20, 0.0),
        )

        recognizer.update(first, (1280, 720), "item:bigmac")
        state = recognizer.update(moved, (1280, 720), "item:bigmac")

        self.assertFalse(state.pressed)
        self.assertNotEqual(state.phase, PressPhase.PRESSED)

    def test_no_hand_resets_input(self):
        recognizer = GestureRecognizer()
        recognizer.update(make_press_sequence()[0], (1280, 720), "item:bigmac")

        state = recognizer.update(None, (1280, 720), None)

        self.assertEqual(state.phase, PressPhase.NO_HAND)
        self.assertIsNone(state.pointer)


class KioskControllerTest(unittest.TestCase):
    def test_add_menu_item_to_cart(self):
        controller = KioskController()

        action = controller.handle_action("add", "bigmac")

        self.assertEqual(action, "add Big Mac")
        self.assertEqual(controller.cart["bigmac"].quantity, 1)
        self.assertGreater(controller.total_price(), 0)

    def test_quantity_and_remove_controls(self):
        controller = KioskController()
        controller.handle_action("add", "bigmac")
        controller.handle_action("inc", "bigmac")
        controller.handle_action("dec", "bigmac")

        self.assertEqual(controller.cart["bigmac"].quantity, 1)
        controller.handle_action("remove", "bigmac")
        self.assertNotIn("bigmac", controller.cart)

    def test_order_complete_requires_cart(self):
        controller = KioskController()

        empty = controller.handle_action("order")
        controller.handle_action("add", "bigmac")
        complete = controller.handle_action("order")

        self.assertEqual(empty, "cart empty")
        self.assertEqual(complete, "order complete")
        self.assertTrue(controller.order_complete)

    def test_order_auto_resets_after_delay(self):
        controller = KioskController()
        controller.handle_action("add", "bigmac")
        controller.handle_action("order")
        assert controller.order_completed_at is not None

        before = controller.auto_reset_if_due(controller.order_completed_at + 4.9)
        after = controller.auto_reset_if_due(controller.order_completed_at + 5.0)

        self.assertFalse(before)
        self.assertTrue(after)
        self.assertFalse(controller.order_complete)
        self.assertEqual(controller.cart, {})
        self.assertEqual(controller.selected_category, "Burgers")


class KioskUITest(unittest.TestCase):
    def test_pointer_hover_hits_button(self):
        controller = KioskController()
        ui = KioskUI()
        buttons = ui.layout(controller)
        bigmac = next(button for button in buttons if button.key == "item:bigmac")
        x, y, w, h = bigmac.rect

        hit = ui.hit_test((x + w // 2, y + h // 2))

        self.assertIsNotNone(hit)
        self.assertEqual(hit.key, "item:bigmac")

    def test_disabled_order_button_not_hit_when_cart_empty(self):
        controller = KioskController()
        ui = KioskUI()
        buttons = ui.layout(controller)
        order = next(button for button in buttons if button.key == "order")
        x, y, w, h = order.rect

        hit = ui.hit_test((x + w // 2, y + h // 2))

        self.assertIsNone(hit)

    def test_every_menu_item_has_matching_image_asset(self):
        controller = KioskController()
        ui = KioskUI()

        missing = [item.item_id for item in controller.menu_items if item.item_id not in MENU_IMAGE_SLOTS]
        unloaded = [
            item.item_id
            for item in controller.menu_items
            if item.item_id in MENU_IMAGE_SLOTS and MENU_IMAGE_SLOTS[item.item_id][0] not in ui.menu_images
        ]

        self.assertEqual(missing, [])
        self.assertEqual(unloaded, [])

    def test_menu_area_scroll_reveals_lower_cards(self):
        controller = KioskController()
        controller.menu_items.extend(
            [
                MenuItem(f"extra_{idx}", f"Extra {idx}", "Burgers", 1000 + idx, (40, 80, 200))
                for idx in range(8)
            ]
        )
        ui = KioskUI()
        ui.layout(controller)
        self.assertIsNone(next((button for button in ui.buttons if button.key == "item:extra_7"), None))

        ui.update_scroll(PressState(phase=PressPhase.HOVER, pointer=(300, 360)), controller)
        ui.update_scroll(PressState(phase=PressPhase.HOVER, pointer=(300, 300)), controller)
        ui.update_scroll(PressState(phase=PressPhase.HOVER, pointer=(300, 360)), controller)
        action = ui.update_scroll(PressState(phase=PressPhase.HOVER, pointer=(300, 300)), controller)
        buttons = ui.layout(controller)

        self.assertEqual(action, "scroll menu down")
        self.assertGreater(ui.menu_scroll, 0)
        self.assertIsNotNone(next((button for button in buttons if button.key == "item:extra_7"), None))

    def test_scroll_return_motion_does_not_reverse_direction(self):
        controller = KioskController()
        for item in controller.menu_items:
            controller.handle_action("add", item.item_id)
        ui = KioskUI()

        ui.update_scroll(PressState(phase=PressPhase.HOVER, pointer=(930, 350)), controller)
        first = ui.update_scroll(PressState(phase=PressPhase.HOVER, pointer=(930, 290)), controller)
        after_first = ui.cart_scroll
        reverse = ui.update_scroll(PressState(phase=PressPhase.HOVER, pointer=(930, 410)), controller)

        self.assertEqual(first, "scroll cart down")
        self.assertIsNone(reverse)
        self.assertEqual(ui.cart_scroll, after_first)

    def test_pressing_does_not_scroll(self):
        controller = KioskController()
        for item in controller.menu_items:
            controller.handle_action("add", item.item_id)
        ui = KioskUI()

        ui.update_scroll(PressState(phase=PressPhase.PRESSING, pointer=(930, 350)), controller)
        action = ui.update_scroll(PressState(phase=PressPhase.PRESSING, pointer=(930, 290)), controller)

        self.assertIsNone(action)
        self.assertEqual(ui.cart_scroll, 0)

    def test_mirrored_camera_handedness_is_swapped(self):
        self.assertEqual(correct_handedness_for_mirrored_frame("Right"), "Left")
        self.assertEqual(correct_handedness_for_mirrored_frame("Left"), "Right")
        self.assertEqual(correct_handedness_for_mirrored_frame("Unknown"), "Unknown")


if __name__ == "__main__":
    unittest.main()
