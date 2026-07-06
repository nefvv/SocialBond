"""Canonical works, the present/missing matrix, and per-video metrics (§2.3-2.4).

Presence is computed from canonical records (FR-11): a work with no PlatformPost
for a platform is missing there — robust, never title-matching at read time.
Metric gaps surface as None so the UI can render "—" rather than a misleading
zero (FR-9 / NFR-5).
"""
from __future__ import annotations

from datetime import datetime, timezone

from .. import config, db
from ..platforms import get_client
from . import accounts as accounts_svc

_METRIC_KEYS = ("views", "likes", "shares", "comments")

# Format filter: at/below this duration a work counts as short-form (TikTok /
# Reel / YouTube Short). Platforms don't flag "is a short" in their read APIs,
# so duration is the honest signal we have.
SHORT_MAX_SECONDS = 90


def _is_short(item: dict) -> bool:
    """Short-form = duration ≤ SHORT_MAX_SECONDS. Instagram doesn't expose
    duration, so an unknown-duration work counts as short-form unless it is
    also on YouTube (where duration is always known and would have been set)."""
    d = item["duration_seconds"]
    if d is not None:
        return d <= SHORT_MAX_SECONDS
    return "youtube" not in item["present_platforms"]


def _combine(cells: dict) -> dict:
    """Sum each metric across present platforms; None if no platform exposes it."""
    combined = {}
    for key in _METRIC_KEYS:
        present_vals = [c["metrics"][key] for c in cells.values()
                        if c["present"] and c["metrics"]]
        non_null = [v for v in present_vals if v is not None]
        combined[key] = sum(non_null) if non_null else None
        # partial == at least one present platform doesn't expose this metric
        combined[key + "_partial"] = bool(non_null) and len(non_null) < len(present_vals)
    return combined


def _assemble(conn, works: list) -> list[dict]:
    work_ids = [w["id"] for w in works]
    if not work_ids:
        return []
    ph = ",".join("?" for _ in work_ids)
    posts = conn.execute(
        f"SELECT pp.*, m.views, m.likes, m.shares, m.comments, m.fetched_at "
        f"FROM platform_post pp LEFT JOIN metrics m ON m.platform_post_id = pp.id "
        f"WHERE pp.work_id IN ({ph})", work_ids).fetchall()
    by_work: dict[int, dict] = {}
    for p in posts:
        by_work.setdefault(p["work_id"], {})[p["platform"]] = p

    out = []
    for w in works:
        cells, present, missing = {}, [], []
        for platform in config.PLATFORMS:
            p = by_work.get(w["id"], {}).get(platform)
            if p:
                present.append(platform)
                cells[platform] = {
                    "present": True,
                    "platform_post_id": p["platform_post_id"],
                    "url": p["platform_url"],
                    "published_at": p["published_at"],
                    "fetched_at": p["fetched_at"],
                    "metrics": {k: p[k] for k in _METRIC_KEYS},
                }
            else:
                missing.append(platform)
                cells[platform] = {"present": False, "metrics": None}
        out.append({
            "id": w["id"], "title": w["canonical_title"], "description": w["description"],
            "duration_seconds": w["duration_seconds"], "accent": w["accent"],
            "created_at": w["created_at"],
            "cells": cells, "present_platforms": present, "missing_platforms": missing,
            "missing_count": len(missing),
            "combined": _combine(cells),
        })
    return out


def list_works(sort: str = "date", filt: str = "all",
               platform: str = "", fmt: str = "all") -> dict:
    with db.cursor() as conn:
        works = conn.execute("SELECT * FROM work").fetchall()
        items = _assemble(conn, works)
    for i in items:
        i["is_short"] = _is_short(i)

    if filt == "missing":
        items = [i for i in items if i["missing_count"] > 0]
    elif filt == "complete":
        items = [i for i in items if i["missing_count"] == 0]
    elif filt in config.PLATFORMS:
        items = [i for i in items if filt in i["missing_platforms"]]

    if platform in config.PLATFORMS:  # only works posted on this platform
        items = [i for i in items if platform in i["present_platforms"]]

    if fmt == "short":
        items = [i for i in items if i["is_short"]]
    elif fmt == "long":
        items = [i for i in items if not i["is_short"]]

    if sort == "views":
        items.sort(key=lambda i: i["combined"]["views"] or 0, reverse=True)
    elif sort == "title":
        items.sort(key=lambda i: i["title"].lower())
    else:  # date (newest first)
        items.sort(key=lambda i: i["created_at"], reverse=True)

    return {
        "works": items,
        "count": len(items),
        "platforms": [config.PLATFORM_META[p] | {"platform": p} for p in config.PLATFORMS],
    }


def get_work(work_id: int) -> dict | None:
    with db.cursor() as conn:
        w = conn.execute("SELECT * FROM work WHERE id=?", (work_id,)).fetchone()
        if not w:
            return None
        item = _assemble(conn, [w])[0]
        # 14-day view trend per present platform + combined
        trends, combined_by_date = {}, {}
        for platform in item["present_platforms"]:
            rows = conn.execute(
                "SELECT mh.snapshot_date, mh.views FROM metric_history mh "
                "JOIN platform_post pp ON pp.id = mh.platform_post_id "
                "WHERE pp.work_id=? AND pp.platform=? ORDER BY mh.snapshot_date ASC",
                (work_id, platform)).fetchall()
            trends[platform] = [r["views"] for r in rows]
            for r in rows:
                combined_by_date[r["snapshot_date"]] = combined_by_date.get(
                    r["snapshot_date"], 0) + (r["views"] or 0)
        item["trends"] = trends
        item["combined_trend"] = [combined_by_date[d] for d in sorted(combined_by_date)]
    return item


def refresh_metrics() -> dict:
    """Re-fetch per-video metrics for connected platforms through the client layer.

    Per-platform failures (rate limit, auth) are isolated and reported (NFR-2).
    """
    results = []
    now_iso = datetime.now(timezone.utc).isoformat()
    with db.cursor() as conn:
        accounts = conn.execute("SELECT * FROM account").fetchall()
    for acct in accounts:
        acct = dict(acct)
        platform = acct["platform"]
        if accounts_svc.effective_status(acct) != "connected":
            continue
        with db.cursor() as conn:
            posts = conn.execute(
                "SELECT id, platform_post_id FROM platform_post WHERE platform=?",
                (platform,)).fetchall()
        id_by_pid = {p["platform_post_id"]: p["id"] for p in posts}
        if not id_by_pid:
            results.append({"platform": platform, "updated": 0})
            continue
        try:
            with db.cursor() as conn:
                tokens = accounts_svc.ensure_fresh_token(conn, acct)
            client = get_client(platform, {"access_token": tokens.get("access_token")})
            # many posts -> several chunked calls; ride out the per-minute
            # rate limit (TikTok: 6/min) instead of failing mid-refresh
            client.wait_on_limit = True
            fetched = client.fetch_metrics(list(id_by_pid.keys()))
            with db.cursor() as conn:
                for pid, m in fetched.items():
                    conn.execute(
                        "UPDATE metrics SET views=?, likes=?, shares=?, comments=?, fetched_at=?"
                        " WHERE platform_post_id=?",
                        (m.get("views"), m.get("likes"), m.get("shares"),
                         m.get("comments"), now_iso, id_by_pid[pid]))
            results.append({"platform": platform, "updated": len(fetched), "ok": True})
        except Exception as exc:  # noqa: BLE001
            results.append({"platform": platform, "ok": False,
                            "error": f"{type(exc).__name__}: {exc}"})
    return {"results": results}
