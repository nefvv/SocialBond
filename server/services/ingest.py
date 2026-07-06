"""Import a creator's real videos from a connected platform (FR-12 ingestion).

Pulls the account's existing uploads via the live client and turns each into a
canonical Work + PlatformPost + Metrics, so the dashboard and matrix reflect the
user's own catalogue. Re-running is safe (already-imported posts are skipped).

Videos can also arrive from a platform's data export (see ig_export.py), which
carries no platform media id — so duplicate detection is by publish time (and
title as a tiebreak), not id alone. Whichever source runs second recognises the
posts of the first: an export import skips posts the API already added, and an
API import "claims" export rows in place (filling in the real id, permalink and
metrics) instead of doubling them up.

Cross-platform de-duplication (merging the same video posted to two platforms)
is left to the back-fill reconciliation flow once a second platform is connected
— so nothing is ever merged without confirmation (§4).
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

from .. import db, matching
from ..platforms import get_client
from . import accounts as accounts_svc
from . import analytics as analytics_svc

_ACCENTS = ["#6366f1", "#ec4899", "#14b8a6", "#f59e0b", "#f97316", "#8b5cf6",
            "#06b6d4", "#ef4444", "#10b981", "#3b82f6", "#a855f7", "#0ea5e9"]

# Posts imported from a data export get a synthetic id with this prefix (the
# export doesn't contain the platform's media id). A later API import upgrades
# such rows in place with the real id.
EXPORT_ID_PREFIX = "export:"

_SAME_MOMENT_S = 90            # same publish timestamp (clock/rounding slack)
_SAME_WINDOW_S = 30 * 60       # close in time — requires title agreement too
_TITLE_MATCH = 0.6


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _parse_dt(s: str | None) -> datetime | None:
    if not s:
        return None
    s = s.replace("Z", "+00:00")
    if len(s) >= 5 and s[-5] in "+-" and s[-3] != ":":
        s = s[:-2] + ":" + s[-2:]  # "+0000" (IG Graph style) -> "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def find_existing_post(conn, platform: str, video: dict) -> dict | None:
    """Find the platform_post that is the same real-world post as `video`.

    Exact (platform, platform_post_id) first; otherwise match by publish time —
    a data-export row and an API row for the same post share a timestamp but
    not an id. Within a wider window, a strong title match is also required so
    two genuinely different posts minutes apart are never merged.
    """
    pid = video.get("platform_post_id")
    if pid:
        row = conn.execute(
            "SELECT * FROM platform_post WHERE platform=? AND platform_post_id=?",
            (platform, pid)).fetchone()
        if row:
            return dict(row)
    pub = _parse_dt(video.get("published_at"))
    if not pub:
        return None
    close = None
    for row in conn.execute(
            "SELECT * FROM platform_post WHERE platform=?", (platform,)).fetchall():
        rpub = _parse_dt(row["published_at"])
        if not rpub:
            continue
        diff = abs((rpub - pub).total_seconds())
        if diff <= _SAME_MOMENT_S:
            return dict(row)
        if diff <= _SAME_WINDOW_S and close is None:
            a = video.get("title") or video.get("caption") or ""
            b = row["title"] or row["caption"] or ""
            if a and b and matching.token_set_ratio(a, b) >= _TITLE_MATCH:
                close = dict(row)
    return close


def insert_video(conn, platform: str, v: dict, accent_index: int,
                 now: str | None = None) -> int:
    """Insert one video as a new Work + PlatformPost + Metrics; returns post id."""
    now = now or _now_iso()
    published = v.get("published_at") or now
    wc = conn.execute(
        "INSERT INTO work(canonical_title, description, duration_seconds, accent,"
        " created_at) VALUES(?,?,?,?,?)",
        (v.get("title") or "Untitled", v.get("caption"),
         v.get("duration_seconds"), _ACCENTS[accent_index % len(_ACCENTS)], published))
    pc = conn.execute(
        "INSERT INTO platform_post(work_id, platform, platform_post_id, platform_url,"
        " title, caption, published_at) VALUES(?,?,?,?,?,?,?)",
        (wc.lastrowid, platform, v["platform_post_id"], v.get("platform_url"),
         v.get("title"), v.get("caption"), published))
    conn.execute(
        "INSERT INTO metrics(platform_post_id, views, likes, shares, comments,"
        " fetched_at) VALUES(?,?,?,?,?,?)",
        (pc.lastrowid, v.get("views"), v.get("likes"), v.get("shares"),
         v.get("comments"), now))
    return pc.lastrowid


def _claim_export_post(conn, row: dict, v: dict, now: str) -> None:
    """Upgrade a data-export row in place with the API's canonical identity —
    real media id, permalink, fresh metrics — instead of inserting a duplicate."""
    conn.execute(
        "UPDATE platform_post SET platform_post_id=?, platform_url=?, title=?,"
        " caption=?, published_at=? WHERE id=?",
        (v["platform_post_id"], v.get("platform_url") or row["platform_url"],
         v.get("title") or row["title"], v.get("caption") or row["caption"],
         v.get("published_at") or row["published_at"], row["id"]))
    conn.execute(
        "INSERT INTO metrics(platform_post_id, views, likes, shares, comments, fetched_at)"
        " VALUES(?,?,?,?,?,?) ON CONFLICT(platform_post_id) DO UPDATE SET"
        " views=excluded.views, likes=excluded.likes, shares=excluded.shares,"
        " comments=excluded.comments, fetched_at=excluded.fetched_at",
        (row["id"], v.get("views"), v.get("likes"), v.get("shares"),
         v.get("comments"), now))


def upsert_videos(platform: str, videos: list[dict],
                  from_export: bool = False) -> dict:
    """Idempotently merge a batch of videos (from the API or a data export)
    into the catalogue. Returns {imported, skipped, updated, total}."""
    now = _now_iso()
    imported = skipped = updated = 0
    with db.cursor() as conn:
        for i, v in enumerate(videos):
            if not v.get("platform_post_id"):
                continue
            existing = find_existing_post(conn, platform, v)
            if existing:
                is_export_row = str(existing["platform_post_id"]).startswith(EXPORT_ID_PREFIX)
                if is_export_row and not from_export:
                    _claim_export_post(conn, existing, v, now)
                    updated += 1
                else:
                    skipped += 1
                continue
            insert_video(conn, platform, v, i, now)
            imported += 1
    return {"imported": imported, "skipped": skipped, "updated": updated,
            "total": len(videos)}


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
    result = upsert_videos(platform, videos)
    result.update(platform=platform,
                  elapsed_seconds=round(time.time() - started, 1))
    return result
