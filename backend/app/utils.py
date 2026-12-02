"""Small shared helpers."""
from __future__ import annotations

from datetime import UTC, datetime


def as_utc(value: datetime | None) -> datetime | None:
    """Mark a naive database timestamp as the UTC it actually is.

    SQLite's CURRENT_TIMESTAMP and the worker both write UTC, but SQLAlchemy
    reads them back naive. Serialized without an offset, `2026-09-01T01:09`
    is parsed by the browser as *local* time -- so a load that ran at 9pm
    Eastern displays as 1am the next day.

    Marking the value here means the client converts correctly into whatever
    timezone the viewer is in, rather than the portal guessing one.
    """
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
