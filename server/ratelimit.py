"""Centralised, rate-limit-aware accounting for platform calls (NFR-1).

Every platform request — real or demo — goes through `consume()` so the app can
back off before it trips a limit and surface live quota usage in the UI. Limits
mirror the spec: TikTok 6/min, Instagram ~200/hr, YouTube 10,000 quota units/day.
State is in-memory (one process, single user); it resets on restart, which is the
correct behaviour for rolling windows anyway.
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from . import config

_WINDOW_SECONDS = {
    "per_minute": 60,
    "per_hour": 3600,
    "per_day_units": 86400,
}

_lock = threading.Lock()
# platform -> deque[(timestamp, units)]
_events: dict[str, deque] = defaultdict(deque)


class RateLimitError(Exception):
    def __init__(self, platform: str, retry_after: float):
        super().__init__(f"{platform} rate limit reached; retry in {retry_after:.0f}s")
        self.platform = platform
        self.retry_after = retry_after


def _window(platform: str) -> int:
    kind = config.PLATFORM_META[platform]["rate_limit"]["kind"]
    return _WINDOW_SECONDS[kind]


def _prune(platform: str, now: float) -> None:
    window = _window(platform)
    q = _events[platform]
    while q and now - q[0][0] > window:
        q.popleft()


def _used(platform: str, now: float) -> int:
    _prune(platform, now)
    return sum(units for _, units in _events[platform])


def consume(platform: str, units: int = 1, wait: bool = False,
            max_wait: float = 150.0) -> None:
    """Reserve `units` of quota.

    With wait=False, raises RateLimitError immediately if it would overflow.
    With wait=True, blocks (up to max_wait) until quota frees up, then reserves —
    used by long batch jobs like video import so they ride out the per-minute
    limit instead of failing.
    """
    limit = config.PLATFORM_META[platform]["rate_limit"]["limit"]
    deadline = time.time() + max_wait
    while True:
        with _lock:
            now = time.time()
            used = _used(platform, now)
            if used + units <= limit:
                _events[platform].append((now, units))
                return
            q = _events[platform]
            retry_after = (_window(platform) - (now - q[0][0])) if q else _window(platform)
            retry_after = max(retry_after, 0.5)
        remaining = deadline - time.time()
        if not wait or remaining <= 0:
            raise RateLimitError(platform, max(retry_after, 1.0))
        time.sleep(min(retry_after + 0.1, remaining))


def status(platform: str) -> dict:
    meta = config.PLATFORM_META[platform]["rate_limit"]
    with _lock:
        now = time.time()
        used = _used(platform, now)
        q = _events[platform]
        reset_in = _window(platform) - (now - q[0][0]) if q else 0
    return {
        "platform": platform,
        "kind": meta["kind"],
        "limit": meta["limit"],
        "used": used,
        "remaining": max(meta["limit"] - used, 0),
        "window_seconds": _window(platform),
        "reset_in_seconds": max(int(reset_in), 0),
    }


def all_status() -> list[dict]:
    return [status(p) for p in config.PLATFORMS]
