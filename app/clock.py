"""Injectable 'now' so link-expiry can be tested with simulated time."""
from __future__ import annotations

from datetime import datetime, timezone


def now() -> datetime:
    """Current instant in UTC. Tests freeze/monkeypatch this to simulate hours passing."""
    return datetime.now(timezone.utc)
