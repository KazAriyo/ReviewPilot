"""Utility functions."""
import hashlib
import os

import yaml


def load_config(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def hash_password(password: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000)


def format_price(pence: int) -> str:
    """Format an integer amount in pence as a GBP string, e.g. 1999 -> '£19.99'."""
    if pence < 0:
        raise ValueError("price cannot be negative")
    pounds, rem = divmod(pence, 100)
    return f"£{pounds:,}.{rem:02d}"
