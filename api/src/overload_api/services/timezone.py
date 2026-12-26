"""The user's time zone and calendar weeks (Monday start)."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from overload_api.models import Profile


def user_tz(db: Session) -> ZoneInfo:
    p = db.get(Profile, 1)
    try:
        return ZoneInfo(p.timezone if p else "UTC")
    except (KeyError, ValueError):
        return ZoneInfo("UTC")


def week_start(dt: datetime, tz: ZoneInfo) -> date:
    d = dt.astimezone(tz).date()
    return d - timedelta(days=d.weekday())
