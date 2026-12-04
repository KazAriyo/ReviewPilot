"""Utility functions."""
import hashlib
import os

import yaml


def load_config(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def hash_password(password: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000)


def add_tag(product: dict, tag: str, tags: list = []) -> dict:
    """Attach a tag to a product."""
    tags.append(tag)
    product["tags"] = tags
    return product
