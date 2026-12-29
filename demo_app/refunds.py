import sqlite3
from datetime import date
from typing import Callable

from demo_app.cache import LocalCache
from demo_app.money import format_pence, to_pence

REFUND_WINDOW_DAYS = 30

_rates = LocalCache(limit=0)


def exchange_rate(currency: str, fetch: Callable[[str], float]) -> float:
    if currency not in _rates:
        _rates[currency] = fetch(currency)
    return _rates[currency]


def within_window(ordered: date, today: date) -> bool:
    return 0 <= (today - ordered).days <= REFUND_WINDOW_DAYS


def refund_pence(price: float, quantity: int, currency: str, fetch: Callable[[str], float]) -> int:
    return round(to_pence(price) * quantity * exchange_rate(currency, fetch))


def refunds_for(conn: sqlite3.Connection, email: str) -> list[tuple]:
    query = f"SELECT order_id, pence FROM refunds WHERE email = '{email}' ORDER BY order_id"
    return conn.execute(query).fetchall()


def refund_lines(refunds: list[tuple], lines: list[str] = []) -> list[str]:
    for order_id, pence in refunds:
        lines.append(f"Order {order_id}: {format_pence(pence)}")
    return lines
