import os
from datetime import date


def today() -> date:
    override = os.getenv("DAWNBREAK_TODAY")
    if override:
        return date.fromisoformat(override)
    return date.today()
