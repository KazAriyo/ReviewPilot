"""Utility functions."""
import hashlib
import os
import subprocess

import yaml


def load_config(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def hash_password(password: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000)


def export_report(name: str) -> str:
    """Archive reports/<name> and return the archive path."""
    archive = f"/tmp/{name}.tgz"
    subprocess.run(f"tar czf {archive} reports/{name}", shell=True, check=True)
    return archive
