from dataclasses import dataclass
from enum import Enum
from pathlib import Path

import cv2
import numpy as np

from gesture_recognizer import PressPhase, PressState
from kiosk_controller import KioskController, MenuItem


RED = (24, 24, 196)
DARK_RED = (12, 12, 142)
YELLOW = (0, 205, 255)
GOLD = (0, 178, 242)
CREAM = (232, 242, 255)
PAPER = (248, 249, 252)
INK = (28, 28, 34)
MUTED = (116, 116, 124)
GREEN = (70, 158, 42)
MENU_VIEWPORT = (40, 198, 700, 406)
CART_VIEWPORT = (790, 184, 428, 354)
SCROLL_TRIGGER_PX = 42
SCROLL_RETURN_PX = 18
MENU_SCROLL_STEP = 220
CART_SCROLL_STEP = 104
MENU_IMAGE_SLOTS = {
    "bigmac": ("burgers_sheet.png", 2, 2, 0),
    "quarter": ("burgers_sheet.png", 2, 2, 1),
    "bulgogi": ("burgers_sheet.png", 2, 2, 2),
    "1955": ("burgers_sheet.png", 2, 2, 3),
    "mcnuggets": ("chicken_sheet.png", 1, 3, 0),
    "chicken_wrap": ("chicken_sheet.png", 1, 3, 2),
    "fries": ("sides_sheet.png", 1, 3, 0),
    "cheese_sticks": ("sides_sheet.png", 1, 3, 1),
    "oreo_mcflurry": ("sides_sheet.png", 1, 3, 2),
    "coke": ("drinks_sheet.png", 1, 3, 0),
    "sprite": ("drinks_sheet.png", 1, 3, 1),
    "americano": ("drinks_sheet.png", 1, 3, 2),
}


class ScrollDirection(str, Enum):
    UP = "UP"
    DOWN = "DOWN"


@dataclass
class ScrollGesture:
    area: str | None = None
    anchor_y: int | None = None
    locked_direction: ScrollDirection | None = None


@dataclass
class Button:
    key: str
    rect: tuple[int, int, int, int]
    label: str
    action: str
    payload: str | None = None
    enabled: bool = True

    def contains(self, point: tuple[int, int] | None) -> bool:
        if point is None or not self.enabled:
            return False
        x, y, w, h = self.rect
        return x <= point[0] <= x + w and y <= point[1] <= y + h


class KioskUI:
    def __init__(self, width: int = 1280, height: int = 720) -> None:
        self.width = width
        self.height = height
        self.buttons: list[Button] = []
        self.menu_images = self._load_menu_images()
        self.menu_scroll = 0
        self.cart_scroll = 0
        self.scroll_gesture = ScrollGesture()

    def layout(self, controller: KioskController) -> list[Button]:
        buttons: list[Button] = []
        self._clamp_scroll_offsets(controller)

        tab_x = 40
        for category in controller.categories:
            buttons.append(Button(f"cat:{category}", (tab_x, 118, 150, 54), category, "category", category))
            tab_x += 164

        items = controller.visible_items()
        card_w, card_h = 218, 194
        start_x, start_y = 40, 198
        gap_x, gap_y = 18, 18
        viewport_x, viewport_y, viewport_w, viewport_h = MENU_VIEWPORT
        for idx, item in enumerate(items):
            row = idx // 3
            col = idx % 3
            x = start_x + col * (card_w + gap_x)
            y = start_y + row * (card_h + gap_y) - self.menu_scroll
            if x + card_w < viewport_x or x > viewport_x + viewport_w:
                continue
            if y < viewport_y or y + card_h > viewport_y + viewport_h:
                continue
            buttons.append(Button(f"item:{item.item_id}", (x, y, card_w, card_h), item.name, "add", item.item_id))

        cart_x = 790
        y = 210 - self.cart_scroll
        cart_view_x, cart_view_y, cart_view_w, cart_view_h = CART_VIEWPORT
        for item_id, _line in list(controller.cart.items()):
            row_visible = (
                cart_x >= cart_view_x
                and cart_x <= cart_view_x + cart_view_w
                and y >= cart_view_y
                and y + 80 <= cart_view_y + cart_view_h
            )
            if row_visible:
                buttons.append(Button(f"dec:{item_id}", (cart_x + 230, y + 35, 44, 44), "-", "dec", item_id))
                buttons.append(Button(f"inc:{item_id}", (cart_x + 282, y + 35, 44, 44), "+", "inc", item_id))
                buttons.append(Button(f"remove:{item_id}", (cart_x + 334, y + 35, 84, 44), "DEL", "remove", item_id))
            y += 88

        buttons.append(Button("order", (790, 622, 284, 62), "ORDER", "order", enabled=bool(controller.cart)))
        buttons.append(Button("reset", (1090, 622, 150, 62), "NEW", "reset"))

        self.buttons = buttons
        return buttons

    def hit_test(self, point: tuple[int, int] | None) -> Button | None:
        for button in reversed(self.buttons):
            if button.contains(point):
                return button
        return None

    def update_scroll(self, press_state: PressState, controller: KioskController) -> str | None:
        self._clamp_scroll_offsets(controller)
        if press_state.pointer is None:
            self.reset_scroll_gesture()
            return None
        if press_state.phase in (PressPhase.PRESSING, PressPhase.PRESSED):
            return None

        area = self._scroll_area_at(press_state.pointer)
        if area is None or self._max_scroll_for_area(area, controller) <= 0:
            self.reset_scroll_gesture()
            return None

        pointer_y = press_state.pointer[1]
        if self.scroll_gesture.area != area or self.scroll_gesture.anchor_y is None:
            self.scroll_gesture = ScrollGesture(area=area, anchor_y=pointer_y)
            return None

        dy = pointer_y - self.scroll_gesture.anchor_y
        if self.scroll_gesture.locked_direction is not None:
            if abs(dy) <= SCROLL_RETURN_PX:
                self.scroll_gesture.locked_direction = None
                self.scroll_gesture.anchor_y = pointer_y
            return None

        if abs(dy) < SCROLL_TRIGGER_PX:
            return None

        direction = ScrollDirection.UP if dy < 0 else ScrollDirection.DOWN
        before = self.menu_scroll if area == "menu" else self.cart_scroll
        self._scroll_area(area, direction, controller)
        after = self.menu_scroll if area == "menu" else self.cart_scroll
        self.scroll_gesture.locked_direction = direction
        if before == after:
            return None

        readable = "down" if direction == ScrollDirection.UP else "up"
        return f"scroll {area} {readable}"

    def reset_scroll_gesture(self) -> None:
        self.scroll_gesture = ScrollGesture()

    def _scroll_area_at(self, point: tuple[int, int]) -> str | None:
        if self._point_in_rect(point, MENU_VIEWPORT):
            return "menu"
        if self._point_in_rect(point, CART_VIEWPORT):
            return "cart"
        return None

    def _scroll_area(self, area: str, direction: ScrollDirection, controller: KioskController) -> None:
        step = MENU_SCROLL_STEP if area == "menu" else CART_SCROLL_STEP
        delta = step if direction == ScrollDirection.UP else -step
        if area == "menu":
            self.menu_scroll += delta
        elif area == "cart":
            self.cart_scroll += delta
        self._clamp_scroll_offsets(controller)

    def _clamp_scroll_offsets(self, controller: KioskController) -> None:
        self.menu_scroll = min(max(0, self.menu_scroll), self._max_scroll_for_area("menu", controller))
        self.cart_scroll = min(max(0, self.cart_scroll), self._max_scroll_for_area("cart", controller))

    def _max_scroll_for_area(self, area: str, controller: KioskController) -> int:
        if area == "menu":
            rows = (len(controller.visible_items()) + 2) // 3
            content_h = max(0, rows * 194 + max(0, rows - 1) * 18)
            return max(0, content_h - MENU_VIEWPORT[3])
        if area == "cart":
            content_h = len(controller.cart) * 88
            return max(0, content_h - CART_VIEWPORT[3])
        return 0

    def _point_in_rect(self, point: tuple[int, int], rect: tuple[int, int, int, int]) -> bool:
        x, y, w, h = rect
        return x <= point[0] <= x + w and y <= point[1] <= y + h

    def draw(
        self,
        controller: KioskController,
        press_state: PressState,
        fps: float,
        last_action: str,
    ) -> np.ndarray:
        canvas = np.full((self.height, self.width, 3), PAPER, dtype=np.uint8)
        self.layout(controller)

        self._draw_header(canvas)
        self._draw_category_tabs(canvas, controller, press_state)
        self._draw_menu_area(canvas, controller, press_state)
        self._draw_cart(canvas, controller, press_state)
        self._draw_status(canvas, press_state, fps, last_action)
        self._draw_pointer(canvas, press_state)

        if controller.order_complete:
            self._draw_order_complete(canvas, controller)

        return canvas

    def _draw_header(self, canvas: np.ndarray) -> None:
        cv2.rectangle(canvas, (0, 0), (self.width, 96), RED, -1)
        cv2.rectangle(canvas, (0, 74), (self.width, 96), DARK_RED, -1)
        cv2.circle(canvas, (64, 48), 31, YELLOW, -1)
        cv2.putText(canvas, "M", (42, 62), cv2.FONT_HERSHEY_DUPLEX, 1.45, RED, 4)
        cv2.putText(canvas, "McDonald's", (112, 44), cv2.FONT_HERSHEY_DUPLEX, 1.16, (255, 255, 255), 2)
        cv2.putText(canvas, "Touchless Order Kiosk", (113, 72), cv2.FONT_HERSHEY_SIMPLEX, 0.68, (226, 232, 255), 2)
        cv2.putText(canvas, "Point  >  Push to press", (930, 57), cv2.FONT_HERSHEY_SIMPLEX, 0.72, (255, 255, 255), 2)

    def _draw_category_tabs(self, canvas: np.ndarray, controller: KioskController, press_state: PressState) -> None:
        cv2.putText(canvas, "Choose a category", (42, 108), cv2.FONT_HERSHEY_SIMPLEX, 0.58, MUTED, 2)
        for button in [btn for btn in self.buttons if btn.action == "category"]:
            selected = button.payload == controller.selected_category
            hovered = button.key == press_state.hover_key
            x, y, w, h = button.rect
            color = RED if selected else (255, 255, 255)
            border = YELLOW if hovered else ((190, 190, 198) if not selected else RED)
            text = (255, 255, 255) if selected else INK
            self._round_rect(canvas, button.rect, color, border, radius=14, thickness=3)
            if hovered:
                cv2.rectangle(canvas, (x + 12, y + h - 8), (x + w - 12, y + h - 4), YELLOW, -1)
            cv2.putText(canvas, button.label, (x + 22, y + 35), cv2.FONT_HERSHEY_SIMPLEX, 0.66, text, 2)

    def _draw_menu_area(self, canvas: np.ndarray, controller: KioskController, press_state: PressState) -> None:
        cv2.putText(canvas, "Popular Menu", (40, 192), cv2.FONT_HERSHEY_DUPLEX, 0.84, INK, 2)
        cv2.putText(canvas, "Large cards make distant hand selection easier", (220, 192), cv2.FONT_HERSHEY_SIMPLEX, 0.52, MUTED, 1)

        for item in controller.visible_items():
            button = next((btn for btn in self.buttons if btn.key == f"item:{item.item_id}"), None)
            if button is None:
                continue
            self._draw_item_card(canvas, item, button, press_state)
        self._draw_scrollbar(canvas, MENU_VIEWPORT, self.menu_scroll, self._max_scroll_for_area("menu", controller))

    def _draw_item_card(self, canvas: np.ndarray, item: MenuItem, button: Button, press_state: PressState) -> None:
        x, y, w, h = button.rect
        hovered = button.key == press_state.hover_key
        pressed = hovered and press_state.phase in (PressPhase.PRESSING, PressPhase.PRESSED)
        border = YELLOW if hovered else (222, 222, 228)
        if pressed:
            border = RED
        fill = (255, 255, 255) if not pressed else (236, 242, 255)

        self._round_rect(canvas, (x, y, w, h), fill, border, radius=18, thickness=4 if hovered else 2)
        if hovered:
            cv2.rectangle(canvas, (x + 14, y + 12), (x + w - 14, y + 17), YELLOW, -1)

        image_rect = (x + 17, y + 24, w - 34, 98)
        if not self._draw_food_image(canvas, item, image_rect):
            plate_center = (x + w // 2, y + 76)
            cv2.ellipse(canvas, plate_center, (78, 40), 0, 0, 360, (226, 226, 232), -1)
            cv2.ellipse(canvas, plate_center, (69, 33), 0, 0, 360, (250, 250, 252), -1)
            self._draw_food_icon(canvas, item, plate_center)

        cv2.putText(canvas, item.name, (x + 18, y + 142), cv2.FONT_HERSHEY_SIMPLEX, 0.62, INK, 2)
        cv2.putText(canvas, f"W {item.price:,}", (x + 18, y + 172), cv2.FONT_HERSHEY_SIMPLEX, 0.68, RED, 2)
        cv2.rectangle(canvas, (x + w - 54, y + h - 47), (x + w - 18, y + h - 15), YELLOW, -1)
        cv2.putText(canvas, "+", (x + w - 45, y + h - 23), cv2.FONT_HERSHEY_DUPLEX, 0.8, RED, 2)

    def _draw_food_icon(self, canvas: np.ndarray, item: MenuItem, center: tuple[int, int]) -> None:
        cx, cy = center
        category = item.category
        if category == "Burgers":
            cv2.ellipse(canvas, (cx, cy - 10), (58, 20), 0, 0, 180, (40, 155, 232), -1)
            cv2.rectangle(canvas, (cx - 56, cy - 10), (cx + 56, cy + 1), (44, 116, 74), -1)
            cv2.rectangle(canvas, (cx - 55, cy + 2), (cx + 55, cy + 12), (32, 74, 142), -1)
            cv2.rectangle(canvas, (cx - 56, cy + 14), (cx + 56, cy + 24), (0, 205, 255), -1)
            cv2.ellipse(canvas, (cx, cy + 24), (58, 15), 0, 0, 180, (35, 132, 214), -1)
        elif category == "Chicken":
            cv2.ellipse(canvas, (cx - 12, cy), (44, 28), -12, 0, 360, (58, 167, 226), -1)
            cv2.circle(canvas, (cx + 36, cy - 8), 14, (58, 167, 226), -1)
            cv2.circle(canvas, (cx + 48, cy - 16), 8, (245, 245, 245), -1)
        elif category == "Sides":
            cv2.rectangle(canvas, (cx - 40, cy - 18), (cx + 40, cy + 32), RED, -1)
            for dx in (-28, -14, 0, 14, 28):
                cv2.rectangle(canvas, (cx + dx - 4, cy - 44), (cx + dx + 6, cy + 14), YELLOW, -1)
        else:
            cv2.rectangle(canvas, (cx - 32, cy - 42), (cx + 32, cy + 34), item.color, -1)
            cv2.rectangle(canvas, (cx - 38, cy - 48), (cx + 38, cy - 34), (235, 235, 240), -1)
            cv2.rectangle(canvas, (cx - 24, cy + 34), (cx + 24, cy + 42), (190, 190, 198), -1)

    def _load_menu_images(self) -> dict[str, np.ndarray]:
        asset_dir = Path(__file__).resolve().parent / "assets" / "menu"
        images: dict[str, np.ndarray] = {}
        for filename, _rows, _cols, _slot in set(MENU_IMAGE_SLOTS.values()):
            asset_path = asset_dir / filename
            if not asset_path.exists():
                continue
            image = cv2.imread(str(asset_path), cv2.IMREAD_COLOR)
            if image is not None:
                images[filename] = image
        return images

    def _draw_food_image(self, canvas: np.ndarray, item: MenuItem, rect: tuple[int, int, int, int]) -> bool:
        if item.item_id not in MENU_IMAGE_SLOTS:
            return False
        filename, rows, cols, slot = MENU_IMAGE_SLOTS[item.item_id]
        sprite = self.menu_images.get(filename)
        if sprite is None:
            return False
        crop = self._crop_sprite_slot(sprite, rows, cols, slot)
        if crop is None:
            return False

        x, y, w, h = rect
        resized = self._resize_to_fit(crop, w, h)
        canvas[y : y + h, x : x + w] = (255, 255, 255)
        ox = x + (w - resized.shape[1]) // 2
        oy = y + (h - resized.shape[0]) // 2
        canvas[oy : oy + resized.shape[0], ox : ox + resized.shape[1]] = resized
        cv2.rectangle(canvas, (x, y), (x + w, y + h), (242, 242, 246), 1)
        return True

    def _crop_sprite_slot(self, sprite: np.ndarray, rows: int, cols: int, slot: int) -> np.ndarray | None:
        image_h, image_w = sprite.shape[:2]
        cell_w = image_w // cols
        cell_h = image_h // rows
        row = slot // cols
        col = slot % cols
        if row >= rows:
            return None
        pad_x = int(cell_w * 0.05)
        pad_y = int(cell_h * 0.05)
        x1 = col * cell_w + pad_x
        y1 = row * cell_h + pad_y
        x2 = (col + 1) * cell_w - pad_x
        y2 = (row + 1) * cell_h - pad_y
        return self._trim_light_background(sprite[y1:y2, x1:x2])

    def _resize_to_fit(self, image: np.ndarray, max_w: int, max_h: int) -> np.ndarray:
        h, w = image.shape[:2]
        scale = min(max_w / max(w, 1), max_h / max(h, 1))
        new_w = max(1, int(w * scale))
        new_h = max(1, int(h * scale))
        return cv2.resize(image, (new_w, new_h), interpolation=cv2.INTER_AREA)

    def _trim_light_background(self, image: np.ndarray) -> np.ndarray:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
        mask = ((gray < 242) | (hsv[:, :, 1] > 24)).astype(np.uint8) * 255
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            return image
        x, y, w, h = cv2.boundingRect(np.vstack(contours))
        pad = 12
        x1 = max(0, x - pad)
        y1 = max(0, y - pad)
        x2 = min(image.shape[1], x + w + pad)
        y2 = min(image.shape[0], y + h + pad)
        return image[y1:y2, x1:x2]

    def _draw_cart(self, canvas: np.ndarray, controller: KioskController, press_state: PressState) -> None:
        self._round_rect(canvas, (760, 116, 490, 486), (255, 255, 255), (222, 222, 228), radius=22, thickness=2)
        cv2.rectangle(canvas, (760, 116), (1250, 174), RED, -1)
        cv2.putText(canvas, "Your Order", (790, 154), cv2.FONT_HERSHEY_DUPLEX, 0.9, (255, 255, 255), 2)
        cv2.putText(canvas, f"{controller.item_count()} items", (1124, 153), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (240, 240, 255), 2)

        y = 214 - self.cart_scroll
        if not controller.cart:
            cv2.putText(canvas, "Point at a menu card", (790, 260), cv2.FONT_HERSHEY_SIMPLEX, 0.72, MUTED, 2)
            cv2.putText(canvas, "then push your finger forward.", (790, 296), cv2.FONT_HERSHEY_SIMPLEX, 0.62, MUTED, 2)
        _cart_view_x, cart_view_y, _cart_view_w, cart_view_h = CART_VIEWPORT
        for item_id, line in list(controller.cart.items()):
            if y < cart_view_y or y + 78 > cart_view_y + cart_view_h:
                y += 88
                continue
            cv2.circle(canvas, (810, y + 22), 22, line.item.color, -1)
            cv2.putText(canvas, line.item.name, (845, y + 8), cv2.FONT_HERSHEY_SIMPLEX, 0.59, INK, 2)
            cv2.putText(canvas, f"x{line.quantity}  W {line.item.price * line.quantity:,}", (845, y + 39), cv2.FONT_HERSHEY_SIMPLEX, 0.56, MUTED, 2)
            y += 88

        for button in [btn for btn in self.buttons if btn.action in ("inc", "dec", "remove", "order", "reset")]:
            self._draw_control_button(canvas, button, press_state)

        self._draw_scrollbar(canvas, CART_VIEWPORT, self.cart_scroll, self._max_scroll_for_area("cart", controller))
        cv2.line(canvas, (790, 548), (1218, 548), (226, 226, 232), 2)
        cv2.putText(canvas, "TOTAL", (790, 583), cv2.FONT_HERSHEY_SIMPLEX, 0.62, MUTED, 2)
        cv2.putText(canvas, f"W {controller.total_price():,}", (1028, 584), cv2.FONT_HERSHEY_DUPLEX, 0.86, RED, 2)

    def _draw_control_button(self, canvas: np.ndarray, button: Button, press_state: PressState) -> None:
        hovered = button.key == press_state.hover_key
        pressed = hovered and press_state.phase in (PressPhase.PRESSING, PressPhase.PRESSED)
        if button.action == "order":
            fill = GREEN if button.enabled else (198, 198, 202)
            text = (255, 255, 255)
        elif button.action == "reset":
            fill = RED
            text = (255, 255, 255)
        else:
            fill = YELLOW if button.action in ("inc", "dec") else (238, 238, 242)
            text = RED if button.action in ("inc", "dec") else INK
        border = RED if hovered else fill
        if pressed:
            fill = (0, 160, 255)
            border = RED
        self._round_rect(canvas, button.rect, fill, border, radius=12, thickness=4 if hovered else 2)
        x, y, _w, h = button.rect
        cv2.putText(canvas, button.label, (x + 16, y + int(h * 0.66)), cv2.FONT_HERSHEY_DUPLEX, 0.62, text, 2)

    def _draw_scrollbar(self, canvas: np.ndarray, viewport: tuple[int, int, int, int], offset: int, max_offset: int) -> None:
        if max_offset <= 0:
            return
        x, y, w, h = viewport
        track_x = x + w - 8
        cv2.rectangle(canvas, (track_x, y + 8), (track_x + 4, y + h - 8), (225, 225, 230), -1)
        thumb_h = max(44, int((h / (h + max_offset)) * (h - 16)))
        travel = h - 16 - thumb_h
        thumb_y = y + 8 + int((offset / max_offset) * travel)
        cv2.rectangle(canvas, (track_x - 2, thumb_y), (track_x + 6, thumb_y + thumb_h), RED, -1)

    def _draw_status(self, canvas: np.ndarray, press_state: PressState, fps: float, last_action: str) -> None:
        self._round_rect(canvas, (40, 628, 700, 58), (255, 255, 255), (225, 225, 232), radius=16, thickness=2)
        state_color = RED if press_state.phase in (PressPhase.PRESSING, PressPhase.PRESSED) else GREEN
        cv2.circle(canvas, (70, 657), 13, state_color, -1)
        cv2.putText(canvas, f"{press_state.phase.value}", (94, 650), cv2.FONT_HERSHEY_DUPLEX, 0.62, INK, 2)
        cv2.putText(canvas, f"Growth {press_state.palm_growth:+.3f}", (94, 675), cv2.FONT_HERSHEY_SIMPLEX, 0.48, MUTED, 1)
        cv2.putText(canvas, f"FPS {fps:.1f}", (315, 664), cv2.FONT_HERSHEY_SIMPLEX, 0.58, INK, 2)
        cv2.putText(canvas, f"Action: {last_action}", (450, 664), cv2.FONT_HERSHEY_SIMPLEX, 0.52, MUTED, 2)

    def _draw_pointer(self, canvas: np.ndarray, press_state: PressState) -> None:
        if press_state.pointer is None:
            return
        color = YELLOW
        radius = 19
        if press_state.phase == PressPhase.PRESSING:
            color = GOLD
            radius = 27
        elif press_state.phase == PressPhase.PRESSED:
            color = RED
            radius = 31
        cv2.circle(canvas, press_state.pointer, radius, (255, 255, 255), -1)
        cv2.circle(canvas, press_state.pointer, radius, color, 4)
        cv2.circle(canvas, press_state.pointer, 5, color, -1)

    def _draw_order_complete(self, canvas: np.ndarray, controller: KioskController) -> None:
        overlay = canvas.copy()
        cv2.rectangle(overlay, (245, 148), (1035, 570), (255, 255, 255), -1)
        cv2.rectangle(overlay, (245, 148), (1035, 570), RED, 7)
        cv2.addWeighted(overlay, 0.96, canvas, 0.04, 0, canvas)
        cv2.circle(canvas, (640, 250), 54, YELLOW, -1)
        cv2.putText(canvas, "M", (603, 274), cv2.FONT_HERSHEY_DUPLEX, 2.1, RED, 5)
        cv2.putText(canvas, "Order Complete", (400, 345), cv2.FONT_HERSHEY_DUPLEX, 1.35, RED, 3)
        cv2.putText(canvas, f"Total  W {controller.total_price():,}", (474, 402), cv2.FONT_HERSHEY_SIMPLEX, 0.9, INK, 2)
        cv2.putText(canvas, "Returning to start in 5 seconds", (396, 464), cv2.FONT_HERSHEY_SIMPLEX, 0.72, MUTED, 2)

    def _round_rect(
        self,
        canvas: np.ndarray,
        rect: tuple[int, int, int, int],
        fill: tuple[int, int, int],
        border: tuple[int, int, int],
        radius: int = 12,
        thickness: int = 2,
    ) -> None:
        x, y, w, h = rect
        r = min(radius, w // 2, h // 2)
        cv2.rectangle(canvas, (x + r, y), (x + w - r, y + h), fill, -1)
        cv2.rectangle(canvas, (x, y + r), (x + w, y + h - r), fill, -1)
        cv2.circle(canvas, (x + r, y + r), r, fill, -1)
        cv2.circle(canvas, (x + w - r, y + r), r, fill, -1)
        cv2.circle(canvas, (x + r, y + h - r), r, fill, -1)
        cv2.circle(canvas, (x + w - r, y + h - r), r, fill, -1)
        cv2.line(canvas, (x + r, y), (x + w - r, y), border, thickness)
        cv2.line(canvas, (x + r, y + h), (x + w - r, y + h), border, thickness)
        cv2.line(canvas, (x, y + r), (x, y + h - r), border, thickness)
        cv2.line(canvas, (x + w, y + r), (x + w, y + h - r), border, thickness)
        cv2.ellipse(canvas, (x + r, y + r), (r, r), 180, 0, 90, border, thickness)
        cv2.ellipse(canvas, (x + w - r, y + r), (r, r), 270, 0, 90, border, thickness)
        cv2.ellipse(canvas, (x + w - r, y + h - r), (r, r), 0, 0, 90, border, thickness)
        cv2.ellipse(canvas, (x + r, y + h - r), (r, r), 90, 0, 90, border, thickness)
