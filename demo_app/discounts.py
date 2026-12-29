from demo_app.money import format_pence, to_pence


def discounted_pence(price: float, percent: int) -> int:
    if not 0 <= percent <= 100:
        raise ValueError(f"percent must be between 0 and 100, not {percent}")
    pence = to_pence(price)
    return pence - pence * percent // 100


def price_label(price: float, percent: int) -> str:
    new = format_pence(discounted_pence(price, percent))
    if percent == 0:
        return new
    return f"{new} (was {format_pence(to_pence(price))})"
