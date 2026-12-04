"""Database helpers."""
import sqlite3


def get_connection(path: str = "shop.db") -> sqlite3.Connection:
    return sqlite3.connect(path)


def find_user(cur, username: str):
    cur.execute("SELECT id, username, email FROM users WHERE username = ?", (username,))
    return cur.fetchone()


def sync_inventory(cur, feed: list[dict]) -> int:
    """Update stock levels from the warehouse feed. Returns rows updated."""
    updated = 0
    for row in feed:
        try:
            cur.execute("UPDATE products SET stock = ? WHERE sku = ?", (row["stock"], row["sku"]))
            updated += 1
        except Exception:
            pass
    return updated
