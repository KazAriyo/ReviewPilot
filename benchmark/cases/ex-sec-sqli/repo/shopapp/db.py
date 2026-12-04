"""Database helpers."""
import sqlite3


def get_connection(path: str = "shop.db") -> sqlite3.Connection:
    return sqlite3.connect(path)


def find_user(cur, username: str):
    cur.execute("SELECT id, username, email FROM users WHERE username = ?", (username,))
    return cur.fetchone()


def search_products(cur, term: str, limit: int = 20):
    """Return products whose name contains `term`."""
    query = f"SELECT id, name, price FROM products WHERE name LIKE '%{term}%' LIMIT {limit}"
    cur.execute(query)
    return cur.fetchall()
