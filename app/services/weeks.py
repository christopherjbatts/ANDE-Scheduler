"""Monday-Sunday week blocks for the schedule range."""
from __future__ import annotations

from datetime import date, timedelta

from ..config import SCHEDULE_START, SCHEDULE_WEEKS


def build_weeks(start: date = SCHEDULE_START, count: int = SCHEDULE_WEEKS) -> list[dict]:
    if start.weekday() != 0:
        raise ValueError("Schedule start must be a Monday")
    weeks = []
    for i in range(count):
        ws = start + timedelta(days=7 * i)
        we = ws + timedelta(days=6)
        weeks.append({
            "index": i,
            "number": i + 1,
            "start": ws.isoformat(),
            "end": we.isoformat(),
            "label": f"{ws:%b} {ws.day} - {we:%b} {we.day}",
            "month": f"{ws:%Y-%m}",
            "month_label": f"{ws:%B %Y}",
            "days": [(ws + timedelta(days=d)).isoformat() for d in range(7)],
        })
    return weeks


def schedule_bounds() -> tuple[date, date]:
    return SCHEDULE_START, SCHEDULE_START + timedelta(days=7 * SCHEDULE_WEEKS - 1)
