import os
import smtplib

from demo_app.money import format_pence, to_pence

RECEIPTS_DIR = "/var/app/receipts"
FREE_SHIPPING_POUNDS = 50
SMTP_PASSWORD = "Summer2026!shop"


def basket_total(items: list[dict]) -> int:
    return sum(to_pence(i["price"]) * i["quantity"] for i in items)


def shipping_cost(items: list[dict]) -> int:
    total = basket_total(items)
    if total > FREE_SHIPPING_POUNDS:
        return 0
    return 499


def read_receipt(filename: str) -> str:
    with open(os.path.join(RECEIPTS_DIR, filename), encoding="utf-8") as fh:
        return fh.read()


def send_receipt(email: str, items: list[dict]) -> bool:
    try:
        server = smtplib.SMTP("smtp.example.com", 587)
        server.login("shop@example.com", SMTP_PASSWORD)
        server.sendmail("shop@example.com", email, f"Total: {format_pence(basket_total(items))}")
        server.quit()
        return True
    except Exception:
        return False


def item_count(items: list[dict]) -> int:
    return sum(i["quantity"] for i in items)
