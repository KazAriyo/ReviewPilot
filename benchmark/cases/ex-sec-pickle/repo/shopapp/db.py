"""Database helpers."""
import sqlite3


def get_connection(path: str = "shop.db") -> sqlite3.Connection:
    return sqlite3.connect(path)


def find_user(cur, username: str):
    cur.execute("SELECT id, username, email FROM users WHERE username = ?", (username,))
    return cur.fetchone()
