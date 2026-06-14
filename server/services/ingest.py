"""Import a creator's real videos from a connected platform (FR-12 ingestion).

Pulls the account's existing uploads via the live client and turns each into a
canonical Work + PlatformPost + Metrics, so the dashboard and matrix reflect the
user's own catalogue. Re-running is safe (already-imported posts are skipped).

Cross-platform de-duplication (merging the same video posted to two platforms)
is left to the back-fill reconciliation flow once a second platform is connected
— so nothing is ever merged without confirmation (§4).
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

from .. import db
from ..platforms import get_client
from . import accounts as accounts_svc
from . import analytics as analytics_svc

_ACCENTS = ["#6366f1", "#ec4899", "#14b8a6", "#f59e0b", "#f97316", "#8b5cf6",
            "#06b6d4", "#ef4444", "#10b981", "#3b82f6", "#a855f7", "#0ea5e9"]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def import_videos(platform: str) -> dict:
    with db.cursor() as conn:
        acct = conn.execute("SELECT * FROM account WHERE platform=?", (platform,)).fetchone()
    if not acct:
        raise ValueError("connect the account first")
    acct = dict(acct)
    if accounts_svc.effective_status(acct) != "connected":
        raise ValueError("account is not connected")

    with db.cursor() as conn:
        tokens = accounts_svc.ensure_fresh_token(conn, acct)
    if not tokens.get("access_token"):
        raise ValueError("No access token stored — disconnect and reconnect this account.")
    client = get_client(platform, {"access_token": tokens.get("access_token")})
    client.wait_on_limit = True  # ride out the per-minute rate limit instead of failing

    started = time.time()
    # refresh follower/profile numbers so the Overview reflects the real account
    try:
        analytics_svc._apply_profile(platform, client.fetch_profile())
    except Exception:  # noqa: BLE001 - import shouldn't fail if profile call does
        pass

    videos = client.fetch_videos()
    now = _now_iso()
    imported = skipped = 0
    with db.cursor() as conn:
        for i, v in enumerate(videos):
            pid = v.get("platform_post_id")
            if not pid:
                continue
            if conn.execute("SELECT 1 FROM platform_post WHERE platform=? AND platform_post_id=?",
                            (platform, pid)).fetchone():
                skipped += 1
                continue
            published = v.get("published_at") or now
            wc = conn.execute(
                "INSERT INTO work(canonical_title, description, duration_seconds, accent,"
                " created_at) VALUES(?,?,?,?,?)",
                (v.get("title") or "Untitled", v.get("caption"),
                 v.get("duration_seconds"), _ACCENTS[i % len(_ACCENTS)], published))
            pc = conn.execute(
                "INSERT INTO platform_post(work_id, platform, platform_post_id, platform_url,"
                " title, caption, published_at) VALUES(?,?,?,?,?,?,?)",
                (wc.lastrowid, platform, pid, v.get("platform_url"),
                 v.get("title"), v.get("caption"), published))
            conn.execute(
                "INSERT INTO metrics(platform_post_id, views, likes, shares, comments,"
                " fetched_at) VALUES(?,?,?,?,?,?)",
                (pc.lastrowid, v.get("views"), v.get("likes"), v.get("shares"),
                 v.get("comments"), now))
            imported += 1
    return {"imported": imported, "skipped": skipped, "total": len(videos),
            "platform": platform, "elapsed_seconds": round(time.time() - started, 1)}
