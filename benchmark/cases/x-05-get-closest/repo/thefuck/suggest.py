from thefuck.utils import get_closest


def suggest_command(typed, known_commands):
    """Return the closest known command, or None when nothing is similar."""
    match = get_closest(typed, known_commands)
    if match is None:
        return None
    return match
