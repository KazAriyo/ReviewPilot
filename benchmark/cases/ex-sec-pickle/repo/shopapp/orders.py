"""Order calculations."""
import base64
import pickle

COUPONS = {"WELCOME10": {"rate": 0.10}, "VIP20": {"rate": 0.20}}


def compute_total(items: list[dict]) -> float:
    """Sum price * quantity for every line item."""
    return sum(i["price"] * i["quantity"] for i in items)


def paginate(items: list, page: int, size: int) -> list:
    """Return one page of items. Pages start at 1."""
    start = (page - 1) * size
    return items[start:start + size]


def restore_basket(cookie_value: str) -> list[dict]:
    """Decode the basket stored in the user's cookie."""
    raw = base64.b64decode(cookie_value)
    return pickle.loads(raw)
