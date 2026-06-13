"""Demo client: makes the whole dashboard work with zero credentials.

It still goes through `_logged`, so quota usage and the activity log are real —
only the data is synthesised. Refreshes apply small, monotonic positive growth
to the numbers already in the database, so a manual refresh visibly updates the
figures and the "last refreshed" timestamp, the way a real fetch would.
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from .. import db
from .base import PlatformClient


def _grow(value: int | None, lo: float, hi: float, rng: random.Random) -> int | None:
    if value is None:
        return None
    return value + int(value * rng.uniform(lo, hi)) + rng.randint(0, 3)


class DemoClient(PlatformClient):
    def __init__(self, platform: str, account: dict | None = None):
        super().__init__(account)
        self.platform = platform

    # -- reads --------------------------------------------------------------
    def fetch_profile(self) -> dict:
        def _do():
            rng = random.Random()
            with db.cursor() as conn:
                acct = conn.execute(
                    "SELECT id, display_name, handle FROM account WHERE platform = ?",
                    (self.platform,),
                ).fetchone()
                if not acct:
                    return {}
                latest = conn.execute(
                    "SELECT followers, total_likes, total_views, video_count "
                    "FROM account_snapshot WHERE account_id = ? "
                    "ORDER BY snapshot_date DESC LIMIT 1",
                    (acct["id"],),
                ).fetchone()
            base = dict(latest) if latest else {
                "followers": 1000, "total_likes": 0, "total_views": 0, "video_count": 0}
            return {
                "display_name": acct["display_name"],
                "handle": acct["handle"],
                "followers": _grow(base["followers"], 0.001, 0.004, rng),
                "total_likes": _grow(base["total_likes"], 0.002, 0.006, rng),
                "total_views": _grow(base["total_views"], 0.003, 0.009, rng),
                "video_count": base["video_count"],
            }

        return self._logged(f"/{self.platform}/profile", units=1, fn=_do)

    def fetch_videos(self) -> list[dict]:
        def _do():
            with db.cursor() as conn:
                rows = conn.execute(
                    "SELECT platform_post_id, platform_url, title, caption, published_at "
                    "FROM platform_post WHERE platform = ?",
                    (self.platform,),
                ).fetchall()
            return db.rows_to_dicts(rows)

        return self._logged(f"/{self.platform}/videos", units=1, fn=_do)

    def fetch_metrics(self, platform_post_ids: list[str]) -> dict[str, dict]:
        def _do():
            rng = random.Random()
            out: dict[str, dict] = {}
            if not platform_post_ids:
                return out
            placeholders = ",".join("?" for _ in platform_post_ids)
            with db.cursor() as conn:
                rows = conn.execute(
                    f"SELECT pp.platform_post_id, m.views, m.likes, m.shares, m.comments "
                    f"FROM platform_post pp JOIN metrics m ON m.platform_post_id = pp.id "
                    f"WHERE pp.platform = ? AND pp.platform_post_id IN ({placeholders})",
                    (self.platform, *platform_post_ids),
                ).fetchall()
            for r in rows:
                out[r["platform_post_id"]] = {
                    "views": _grow(r["views"], 0.004, 0.02, rng),
                    "likes": _grow(r["likes"], 0.003, 0.018, rng),
                    "shares": _grow(r["shares"], 0.002, 0.015, rng),
                    "comments": _grow(r["comments"], 0.002, 0.02, rng),
                }
            return out

        # batched read; ~1 quota unit, like a real videos.list page
        return self._logged(f"/{self.platform}/metrics", units=1, fn=_do)

    # -- OAuth (simulated) --------------------------------------------------
    def authorize_url(self, state: str, code_challenge: str | None = None) -> str:
        # In demo mode the UI completes the connection without leaving the app.
        return f"/api/oauth/{self.platform}/callback?state={state}&code=demo-code"

    def exchange_code(self, code: str, code_verifier: str | None = None) -> dict:
        return self._fake_tokens()

    def refresh_tokens(self, refresh_token: str) -> dict:
        return self._fake_tokens()

    def _fake_tokens(self) -> dict:
        expires = datetime.now(timezone.utc) + timedelta(days=60)
        return {
            "access_token": "demo-access-" + self.platform,
            "refresh_token": "demo-refresh-" + self.platform,
            "token_expires_at": expires.isoformat(),
            "scope": "demo",
        }
