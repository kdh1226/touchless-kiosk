import time
from dataclasses import dataclass, field


@dataclass(frozen=True)
class MenuItem:
    item_id: str
    name: str
    category: str
    price: int
    color: tuple[int, int, int]


@dataclass
class CartLine:
    item: MenuItem
    quantity: int = 1


@dataclass
class KioskController:
    categories: list[str] = field(default_factory=lambda: ["Burgers", "Chicken", "Sides", "Drinks"])
    selected_category: str = "Burgers"
    order_complete: bool = False
    order_completed_at: float | None = None
    cart: dict[str, CartLine] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.menu_items = [
            MenuItem("bigmac", "Big Mac", "Burgers", 5900, (40, 70, 210)),
            MenuItem("quarter", "Quarter Pounder", "Burgers", 6900, (40, 90, 220)),
            MenuItem("bulgogi", "Bulgogi Burger", "Burgers", 4500, (40, 120, 230)),
            MenuItem("1955", "1955 Burger", "Burgers", 7200, (60, 100, 210)),
            MenuItem("mcnuggets", "McNuggets", "Chicken", 3800, (50, 150, 230)),
            MenuItem("chicken_wrap", "Chicken Wrap", "Chicken", 4200, (70, 150, 210)),
            MenuItem("fries", "French Fries", "Sides", 2600, (40, 190, 240)),
            MenuItem("cheese_sticks", "Cheese Sticks", "Sides", 3000, (50, 180, 230)),
            MenuItem("oreo_mcflurry", "Oreo McFlurry", "Sides", 3400, (180, 160, 140)),
            MenuItem("coke", "Coca-Cola", "Drinks", 2200, (60, 60, 210)),
            MenuItem("sprite", "Sprite", "Drinks", 2200, (80, 180, 90)),
            MenuItem("americano", "Iced Americano", "Drinks", 2500, (120, 100, 70)),
        ]

    def visible_items(self) -> list[MenuItem]:
        return [item for item in self.menu_items if item.category == self.selected_category]

    def handle_action(self, action: str, payload: str | None = None) -> str:
        if action not in ("reset", "order"):
            self.order_complete = False
            self.order_completed_at = None

        if action == "category" and payload in self.categories:
            self.selected_category = payload
            return f"category {payload}"
        if action == "add" and payload is not None:
            item = self.find_item(payload)
            if item is not None:
                self.add_item(item)
                return f"add {item.name}"
        if action == "inc" and payload in self.cart:
            self.cart[payload].quantity += 1
            return "quantity +"
        if action == "dec" and payload in self.cart:
            self.cart[payload].quantity -= 1
            if self.cart[payload].quantity <= 0:
                del self.cart[payload]
            return "quantity -"
        if action == "remove" and payload in self.cart:
            del self.cart[payload]
            return "remove"
        if action == "order":
            if self.cart:
                self.order_complete = True
                self.order_completed_at = time.monotonic()
                return "order complete"
            return "cart empty"
        if action == "reset":
            self.reset_order()
            return "new order"
        return "no action"

    def add_item(self, item: MenuItem) -> None:
        if item.item_id not in self.cart:
            self.cart[item.item_id] = CartLine(item=item, quantity=1)
        else:
            self.cart[item.item_id].quantity += 1

    def find_item(self, item_id: str) -> MenuItem | None:
        for item in self.menu_items:
            if item.item_id == item_id:
                return item
        return None

    def total_price(self) -> int:
        return sum(line.item.price * line.quantity for line in self.cart.values())

    def item_count(self) -> int:
        return sum(line.quantity for line in self.cart.values())

    def reset_order(self) -> None:
        self.cart.clear()
        self.order_complete = False
        self.order_completed_at = None
        self.selected_category = self.categories[0]

    def auto_reset_if_due(self, now: float | None = None, delay_seconds: float = 5.0) -> bool:
        if not self.order_complete or self.order_completed_at is None:
            return False
        current_time = time.monotonic() if now is None else now
        if current_time - self.order_completed_at < delay_seconds:
            return False
        self.reset_order()
        return True
