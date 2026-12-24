"""Dates relative to today, so the suite does not start failing once a hard-coded day has passed."""
from __future__ import annotations

import datetime

_TODAY = datetime.datetime.now(datetime.timezone.utc).date()


def day(offset: int) -> str:
    return (_TODAY + datetime.timedelta(days=offset)).isoformat()


def at(offset: int, time: str) -> str:
    """ISO timestamp `offset` days from today, e.g. at(30, "09:30") -> ...T09:30:00Z."""
    return f"{day(offset)}T{time}:00Z"
