def to_pence(pounds: float) -> int:
    return round(pounds * 100)


def format_pence(pence: int) -> str:
    pounds, rem = divmod(pence, 100)
    return f"£{pounds:,}.{rem:02d}"
