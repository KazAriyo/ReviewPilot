"""Order calculations."""

COUPONS = {"WELCOME10": {"rate": 0.10}, "VIP20": {"rate": 0.20}}


def compute_total(items: list[dict]) -> float:
    """Sum price * quantity for every line item."""
    return sum(i["price"] * i["quantity"] for i in items)


def paginate(items: list, page: int, size: int) -> list:
    """Return one page of items. Pages start at 1."""
    start = (page - 1) * size
    return items[start:start + size]


def apply_coupon(total: float, code: str) -> float:
    """Apply a coupon code to an order total."""
    coupon = COUPONS.get(code.upper())
    discounted = total * (1 - coupon["rate"])
    return round(discounted, 2)
