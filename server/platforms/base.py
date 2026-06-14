"""Platform client interface — the single layer all platform calls go through.

Routing every call through `PlatformClient._logged` guarantees two cross-cutting
requirements without scattering them across the codebase:

  * NFR-1 rate-limit awareness — each call reserves quota via ratelimit.consume
  * NFR-4 observability        — each call (success or failure) is written to api_log

Concrete clients implement the `fetch_*` and `oauth_*` methods. DemoClient
synthesises data; the real per-platform clients call the live HTTP APIs. Both go
through `_logged`, so quota usage and the activity log are real in demo mode too.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

from .. import db, ratelimit


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class PlatformClient:
    platform: str = ""

    def __init__(self, account: dict | None = None):
        self.account = account or {}
        # batch jobs (e.g. import) set this so calls wait out the rate limit
        # instead of failing
        self.wait_on_limit = False

    # -- the choke point ----------------------------------------------------
    def _logged(self, endpoint: str, units: int, fn, method: str = "GET"):
        """Reserve quota, run `fn`, time it, and log the outcome to api_log."""
        start = time.time()
        try:
            ratelimit.consume(self.platform, units, wait=self.wait_on_limit)
        except ratelimit.RateLimitError as exc:
            self._log(endpoint, method, ok=False, status=429, units=0,
                      latency=0, message=str(exc))
            raise
        try:
            result = fn()
        except Exception as exc:  # noqa: BLE001 - log then re-raise
            self._log(endpoint, method, ok=False, status=getattr(exc, "status", 500),
                      units=units, latency=int((time.time() - start) * 1000),
                      message=f"{type(exc).__name__}: {exc}")
            raise
        self._log(endpoint, method, ok=True, status=200, units=units,
                  latency=int((time.time() - start) * 1000), message="ok")
        return result

    def _log(self, endpoint, method, ok, status, units, latency, message) -> None:
        try:
            with db.cursor() as conn:
                conn.execute(
                    "INSERT INTO api_log(ts, platform, endpoint, method, ok, status,"
                    " units_cost, latency_ms, message) VALUES(?,?,?,?,?,?,?,?,?)",
                    (_now_iso(), self.platform, endpoint, method,
                     1 if ok else 0, status, units, latency, message),
                )
        except Exception:  # logging must never break a request
            pass

    # -- interface ----------------------------------------------------------
    def fetch_profile(self) -> dict:
        raise NotImplementedError

    def fetch_videos(self) -> list[dict]:
        raise NotImplementedError

    def fetch_metrics(self, platform_post_ids: list[str]) -> dict[str, dict]:
        raise NotImplementedError

    # OAuth (real mode). Demo overrides these to simulate success.
    def authorize_url(self, state: str, code_challenge: str | None = None) -> str:
        raise NotImplementedError

    def exchange_code(self, code: str, code_verifier: str | None = None) -> dict:
        raise NotImplementedError

    def refresh_tokens(self, refresh_token: str) -> dict:
        raise NotImplementedError
