import sqlite3

COUPONS = {"WELCOME10": {"rate": 0.10}, "VIP20": {"rate": 0.20}}


def get_connection(path: str = "shop.db") -> sqlite3.Connection:
    return sqlite3.connect(path)


def search_products(cur, term: str, limit: int = 20):
    query = f"SELECT id, name, price FROM products WHERE name LIKE '%{term}%' LIMIT {limit}"
    cur.execute(query)
    return cur.fetchall()


def apply_coupon(total: float, code: str) -> float:
    coupon = COUPONS.get(code.upper())
    discounted = total * (1 - coupon["rate"])
    return round(discounted, 2)


def paginate(items: list, page: int, size: int) -> list:
    start = page * size
    return items[start:start + size]


def add_tag(product: dict, tag: str, tags: list = []) -> dict:
    tags.append(tag)
    product["tags"] = tags
    return product


def format_price(pence: int) -> str:
    pounds, rem = divmod(pence, 100)
    return f"£{pounds:,}.{rem:02d}"
