"""Combined account analytics (§2.2, FR-5..7).

Reads are served from the cached snapshots in SQLite and report a "last
refreshed" time plus a staleness flag (NFR-5: never imply cached data is live).
`refresh` re-fetches through the rate-limit-aware client layer and isolates
per-platform failures so one platform can't break the others (NFR-2).
"""
from __future__ import annotations

from datetime import datetime, timezone

from .. import config, db
from ..platforms import get_client
from . import accounts as accounts_svc


def _now():
    return datetime.now(timezone.utc)


def _latest_snapshot(conn, account_id: int) -> dict | None:
    row = conn.execute(
        "SELECT followers, total_likes, total_views, video_count, snapshot_date "
        "FROM account_snapshot WHERE account_id=? ORDER BY snapshot_date DESC LIMIT 1",
        (account_id,)).fetchone()
    return dict(row) if row else None


def _series(conn, account_id: int) -> dict:
    rows = conn.execute(
        "SELECT followers, total_likes, total_views FROM account_snapshot "
        "WHERE account_id=? ORDER BY snapshot_date ASC", (account_id,)).fetchall()
    return {
        "followers": [r["followers"] for r in rows],
        "likes": [r["total_likes"] for r in rows],
        "views": [r["total_views"] for r in rows],
    }


def _combined_series(account_series: list[dict], key: str) -> list[int]:
    length = max((len(s[key]) for s in account_series), default=0)
    out = []
    for i in range(length):
        total = 0
        for s in account_series:
            vals = s[key]
            if i < len(vals) and vals[i] is not None:
                total += vals[i]
        out.append(total)
    return out


def get_analytics() -> dict:
    with db.cursor() as conn:
        rows = {r["platform"]: dict(r) for r in
                conn.execute("SELECT * FROM account").fetchall()}
        accounts_out, connected_series, last_refreshed = [], [], None
        included, excluded = [], []

        for platform in config.PLATFORMS:
            row = rows.get(platform)
            meta = config.PLATFORM_META[platform]
            status = accounts_svc.effective_status(row) if row else "disconnected"
            snap = _latest_snapshot(conn, row["id"]) if row else None
            series = _series(conn, row["id"]) if row else {"followers": [], "likes": [], "views": []}
            item = {
                "platform": platform, "label": meta["label"], "color": meta["color"],
                "handle": row["handle"] if row else None,
                "display_name": row["display_name"] if row else None,
                "status": status, "connected": status == "connected",
                "last_refreshed_at": row["last_refreshed_at"] if row else None,
                "followers": snap["followers"] if snap else None,
                "total_likes": snap["total_likes"] if snap else None,
                "total_views": snap["total_views"] if snap else None,
                "video_count": snap["video_count"] if snap else None,
                "series": series,
                "metrics_available": meta["metrics"],
            }
            accounts_out.append(item)
            if status == "connected" and snap:
                included.append(platform)
                connected_series.append(series)
                if row["last_refreshed_at"]:
                    last_refreshed = max(last_refreshed or "", row["last_refreshed_at"])
            else:
                # excluded from the combined totals; carry the reason for UI-21
                excluded.append({"platform": platform, "label": meta["label"],
                                 "status": status})

    excl = excluded

    def combined(metric_key: str, account_field: str) -> dict:
        breakdown, total = [], 0
        for a in accounts_out:
            if a["platform"] in included and a[account_field] is not None:
                total += a[account_field]
                breakdown.append({"platform": a["platform"], "label": a["label"],
                                  "color": a["color"], "value": a[account_field]})
        return {"total": total, "breakdown": breakdown,
                "series": _combined_series(connected_series, metric_key)}

    ttl = config.CACHE_TTL_SECONDS
    is_stale = True
    if last_refreshed:
        try:
            age = (_now() - datetime.fromisoformat(last_refreshed)).total_seconds()
            is_stale = age > ttl
        except ValueError:
            pass

    return {
        "last_refreshed_at": last_refreshed,
        "cache_ttl_seconds": ttl,
        "is_stale": is_stale,
        "included_platforms": included,
        "excluded_platforms": excl,
        "combined": {
            "followers": combined("followers", "followers"),
            "views": combined("views", "total_views"),
            "likes": combined("likes", "total_likes"),
        },
        "accounts": accounts_out,
    }


def refresh(force: bool = True) -> dict:
    """Re-fetch profiles for connected accounts through the client layer.

    Honors the cache TTL unless forced; per-platform errors (rate limit, auth)
    are caught and reported, never raised past this boundary (NFR-2).
    """
    results = []
    with db.cursor() as conn:
        rows = conn.execute("SELECT * FROM account").fetchall()
    for row in rows:
        row = dict(row)
        platform = row["platform"]
        if accounts_svc.effective_status(row) != "connected":
            continue
        if not force and not _account_stale(row):
            results.append({"platform": platform, "skipped": "fresh"})
            continue
        try:
            with db.cursor() as conn:
                tokens = accounts_svc.ensure_fresh_token(conn, row)
            client = get_client(platform, {"access_token": tokens.get("access_token")})
            profile = client.fetch_profile()
            _apply_profile(platform, profile)
            results.append({"platform": platform, "ok": True})
        except Exception as exc:  # noqa: BLE001
            results.append({"platform": platform, "ok": False,
                            "error": f"{type(exc).__name__}: {exc}"})
    data = get_analytics()
    data["refresh_results"] = results
    return data


def _account_stale(row: dict) -> bool:
    if not row["last_refreshed_at"]:
        return True
    try:
        age = (_now() - datetime.fromisoformat(row["last_refreshed_at"])).total_seconds()
    except ValueError:
        return True
    return age > config.CACHE_TTL_SECONDS


def _apply_profile(platform: str, profile: dict) -> None:
    if not profile:
        return
    today = _now().date().isoformat()
    with db.cursor() as conn:
        acct = conn.execute("SELECT id FROM account WHERE platform=?", (platform,)).fetchone()
        if not acct:
            return
        conn.execute(
            "INSERT INTO account_snapshot(account_id, snapshot_date, followers, total_likes,"
            " total_views, video_count) VALUES(?,?,?,?,?,?) "
            "ON CONFLICT(account_id, snapshot_date) DO UPDATE SET "
            "followers=excluded.followers, total_likes=excluded.total_likes, "
            "total_views=excluded.total_views, video_count=excluded.video_count",
            (acct["id"], today, profile.get("followers"), profile.get("total_likes"),
             profile.get("total_views"), profile.get("video_count")))
        conn.execute("UPDATE account SET last_refreshed_at=?, display_name=COALESCE(?, display_name),"
                     " handle=COALESCE(?, handle) WHERE id=?",
                     (_now().isoformat(), profile.get("display_name"),
                      profile.get("handle"), acct["id"]))
