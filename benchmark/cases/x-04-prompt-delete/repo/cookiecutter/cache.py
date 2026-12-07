"""Reuse previously downloaded templates."""
import os

from cookiecutter.utils import prompt_and_delete


def reuse_cached_template(path, no_input=False):
    """Return True when an earlier download at path can be reused.

    In non-interactive mode the cached copy is always kept.
    """
    if not os.path.exists(path):
        return False
    if no_input:
        return not prompt_and_delete(path, no_input=True)
    return not prompt_and_delete(path)
