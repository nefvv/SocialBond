"""First-run demo data.

Seeds a believable single-creator account so the dashboard is fully populated
with zero setup: three connected platforms, ~16 canonical works with varied
cross-posting (so the present/missing matrix has real variety), 14 days of daily
history for the trend sparklines, and a handful of pre-existing videos to drive
the back-fill reconciliation flow. The fuzzy matcher (§4) is run for real over
those pre-existing videos to produce the proposals — nothing is hard-coded.
"""
from __future__ import annotations

import json
import random
from datetime import datetime, timedelta, timezone

from .. import crypto, matching

HISTORY_DAYS = 14

# Per-platform reach factor and engagement profile. Shares are unavailable on
# Instagram/YouTube here (FR-9) — stored as None, never a misleading zero.
PLATFORM_PROFILE = {
    "tiktok": {"reach": 1.00, "like": (0.08, 0.12), "comment": (0.003, 0.008),
               "share": (0.010, 0.020), "shares": True},
    "instagram": {"reach": 0.55, "like": (0.05, 0.09), "comment": (0.002, 0.006),
                  "share": (0.0, 0.0), "shares": False},
    "youtube": {"reach": 0.40, "like": (0.03, 0.05), "comment": (0.002, 0.005),
                "share": (0.0, 0.0), "shares": False},
}

ACCOUNTS = {
    "tiktok": {"display_name": "Mara Ellis", "handle": "@maracreates", "followers": 128400},
    "instagram": {"display_name": "Mara Ellis", "handle": "@mara.creates", "followers": 84200},
    "youtube": {"display_name": "Mara Ellis", "handle": "@MaraCreates", "followers": 52600},
}

# (canonical_title, duration_s, days_ago, accent, base_reach, [platforms])
WORKS = [
    ("Sunday morning reset routine", 42, 2, "#6366f1", 540000, ["tiktok", "instagram", "youtube"]),
    ("I tried the viral cloud bread", 31, 4, "#ec4899", 880000, ["tiktok", "instagram", "youtube"]),
    ("5 desk setup upgrades under $50", 58, 6, "#14b8a6", 210000, ["tiktok", "instagram"]),
    ("Editing a vlog start to finish", 67, 9, "#f59e0b", 154000, ["tiktok", "youtube"]),
    ("Golden hour in Lisbon", 28, 12, "#f97316", 1240000, ["tiktok", "instagram", "youtube"]),
    ("POV: you finally clean your room", 19, 14, "#8b5cf6", 430000, ["tiktok"]),
    ("How I plan my content week", 74, 17, "#06b6d4", 98000, ["instagram", "youtube"]),
    ("3-ingredient pasta that slaps", 24, 20, "#ef4444", 760000, ["tiktok", "instagram", "youtube"]),
    ("Packing one bag for two weeks", 46, 23, "#10b981", 320000, ["tiktok", "instagram"]),
    ("My honest camera gear list 2026", 188, 26, "#3b82f6", 64000, ["youtube"]),
    ("Reacting to my first ever video", 53, 29, "#a855f7", 290000, ["tiktok", "instagram", "youtube"]),
    ("Coffee shop ambience to study to", 61, 33, "#0ea5e9", 122000, ["tiktok", "youtube"]),
    ("Get ready with me: gallery opening", 37, 37, "#d946ef", 198000, ["instagram"]),
    ("Why I quit my 9 to 5 (one year on)", 95, 41, "#22c55e", 175000, ["tiktok", "instagram", "youtube"]),
    ("Tiny apartment tour (38 sqm)", 84, 46, "#eab308", 256000, ["tiktok", "instagram", "youtube"]),
    ("Sunset run through the old town", 22, 52, "#fb7185", 610000, ["tiktok", "instagram"]),
]

# Pre-existing videos (posted before the tool) to reconcile via back-fill (FR-12).
# Three cross-posted sets (the matcher should cluster them) plus two singletons
# that should stay distinct. Titles vary across platforms on purpose.
RECON = [
    {"platform": "tiktok", "title": "Sunrise timelapse from the rooftop 🌅 #morning",
     "duration_seconds": 38, "days_ago": 41, "accent": "#f59e0b"},
    {"platform": "youtube", "title": "Rooftop Sunrise Timelapse (4K)",
     "duration_seconds": 39, "days_ago": 40, "accent": "#f59e0b"},
    {"platform": "instagram", "title": "rooftop sunrise ☀️ golden hour",
     "duration_seconds": 38, "days_ago": 41, "accent": "#f59e0b"},
    {"platform": "tiktok", "title": "How I edit my videos in 60 seconds",
     "duration_seconds": 59, "days_ago": 30, "accent": "#6366f1"},
    {"platform": "youtube", "title": "How I Edit My Videos (60 second tutorial)",
     "duration_seconds": 61, "days_ago": 29, "accent": "#6366f1"},
    {"platform": "tiktok", "title": "quick pasta hack you need to try",
     "duration_seconds": 27, "days_ago": 22, "accent": "#ef4444"},
    {"platform": "instagram", "title": "pasta hack 🍝 save this for later",
     "duration_seconds": 31, "days_ago": 17, "accent": "#ef4444"},
    {"platform": "tiktok", "title": "answering your weird questions",
     "duration_seconds": 95, "days_ago": 12, "accent": "#8b5cf6"},
    {"platform": "youtube", "title": "Studio tour 2026",
     "duration_seconds": 220, "days_ago": 8, "accent": "#0ea5e9"},
]


def _iso(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _post_url(platform: str, pid: str) -> str:
    return {
        "tiktok": f"https://www.tiktok.com/@maracreates/video/{pid}",
        "instagram": f"https://www.instagram.com/reel/{pid}/",
        "youtube": f"https://youtube.com/shorts/{pid}",
    }[platform]


def _metrics_for(views: int, platform: str, rng: random.Random) -> dict:
    prof = PLATFORM_PROFILE[platform]
    likes = int(views * rng.uniform(*prof["like"]))
    comments = int(views * rng.uniform(*prof["comment"]))
    shares = int(views * rng.uniform(*prof["share"])) if prof["shares"] else None
    return {"views": views, "likes": likes, "comments": comments, "shares": shares}


def _ramp(current: int | None, day_idx: int, total_days: int) -> int | None:
    """Older snapshot value: ramp 0.84 -> 1.0 of current across the window."""
    if current is None:
        return None
    frac = 0.84 + 0.16 * (day_idx / max(total_days - 1, 1))
    return int(current * frac)


def seed(conn) -> None:
    now = _now()

    # --- accounts (all three connected) ----------------------------------
    account_ids: dict[str, int] = {}
    for platform, info in ACCOUNTS.items():
        tokens = crypto.encrypt(json.dumps({
            "access_token": f"demo-access-{platform}",
            "refresh_token": f"demo-refresh-{platform}",
            "scope": "demo",
        }))
        expires = _iso(now + timedelta(days=60))
        cur = conn.execute(
            "INSERT INTO account(platform, display_name, handle, status, oauth_tokens,"
            " token_expires_at, connected_at, last_refreshed_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (platform, info["display_name"], info["handle"], "connected", tokens,
             expires, _iso(now - timedelta(days=30)), _iso(now - timedelta(minutes=12))),
        )
        account_ids[platform] = cur.lastrowid

    # --- works + posts + metrics + history -------------------------------
    account_totals = {p: {"views": 0, "likes": 0, "count": 0} for p in ACCOUNTS}
    for w_idx, (title, dur, days_ago, accent, base, platforms) in enumerate(WORKS):
        created = now - timedelta(days=days_ago, hours=w_idx % 12)
        work_cur = conn.execute(
            "INSERT INTO work(canonical_title, description, duration_seconds, accent, created_at)"
            " VALUES(?,?,?,?,?)",
            (title, f"{title} — full clip.", dur, accent, _iso(created)),
        )
        work_id = work_cur.lastrowid
        for platform in platforms:
            rng = random.Random(f"{w_idx}:{platform}")
            views = int(base * PLATFORM_PROFILE[platform]["reach"] * rng.uniform(0.8, 1.2))
            m = _metrics_for(views, platform, rng)
            pid = f"{platform[:2]}{1000000 + w_idx * 37 + hash(platform) % 900}"
            published = created + timedelta(hours=rng.randint(0, 6))
            post_cur = conn.execute(
                "INSERT INTO platform_post(work_id, platform, platform_post_id, platform_url,"
                " title, caption, published_at) VALUES(?,?,?,?,?,?,?)",
                (work_id, platform, pid, _post_url(platform, pid), title, title, _iso(published)),
            )
            post_id = post_cur.lastrowid
            conn.execute(
                "INSERT INTO metrics(platform_post_id, views, likes, shares, comments, fetched_at)"
                " VALUES(?,?,?,?,?,?)",
                (post_id, m["views"], m["likes"], m["shares"], m["comments"],
                 _iso(now - timedelta(minutes=12))),
            )
            # daily history (oldest -> newest) for sparklines
            for d in range(HISTORY_DAYS):
                snap_date = (now - timedelta(days=HISTORY_DAYS - 1 - d)).date().isoformat()
                conn.execute(
                    "INSERT OR IGNORE INTO metric_history(platform_post_id, snapshot_date,"
                    " views, likes, shares, comments) VALUES(?,?,?,?,?,?)",
                    (post_id, snap_date, _ramp(m["views"], d, HISTORY_DAYS),
                     _ramp(m["likes"], d, HISTORY_DAYS), _ramp(m["shares"], d, HISTORY_DAYS),
                     _ramp(m["comments"], d, HISTORY_DAYS)),
                )
            account_totals[platform]["views"] += m["views"]
            account_totals[platform]["likes"] += m["likes"]
            account_totals[platform]["count"] += 1

    # --- account snapshots (followers/likes/views over the window) -------
    for platform, acct_id in account_ids.items():
        totals = account_totals[platform]
        followers = ACCOUNTS[platform]["followers"]
        for d in range(HISTORY_DAYS):
            snap_date = (now - timedelta(days=HISTORY_DAYS - 1 - d)).date().isoformat()
            f = 0.985 + 0.015 * (d / (HISTORY_DAYS - 1))
            conn.execute(
                "INSERT OR IGNORE INTO account_snapshot(account_id, snapshot_date, followers,"
                " total_likes, total_views, video_count) VALUES(?,?,?,?,?,?)",
                (acct_id, snap_date, int(followers * f), _ramp(totals["likes"], d, HISTORY_DAYS),
                 _ramp(totals["views"], d, HISTORY_DAYS), totals["count"]),
            )

    # --- reconciliation candidates + proposals (real matcher) ------------
    candidates = []
    for i, c in enumerate(RECON):
        published = now - timedelta(days=c["days_ago"])
        pid = f"old{i}{c['platform'][:2]}"
        cur = conn.execute(
            "INSERT INTO recon_candidate(platform, platform_post_id, platform_url, title,"
            " caption, duration_seconds, published_at, accent, status) "
            "VALUES(?,?,?,?,?,?,?,?, 'pending')",
            (c["platform"], pid, _post_url(c["platform"], pid), c["title"], c["title"],
             c["duration_seconds"], _iso(published), c["accent"]),
        )
        candidates.append({"id": cur.lastrowid, "platform": c["platform"],
                           "title": c["title"], "duration_seconds": c["duration_seconds"],
                           "published_at": _iso(published)})

    for prop in matching.cluster_candidates(candidates):
        group_key = f"g{prop['member_ids'][0]}"
        p_cur = conn.execute(
            "INSERT INTO recon_proposal(group_key, band, score, title_score, duration_score,"
            " date_score, fingerprint_score, status) VALUES(?,?,?,?,?,?,?, 'pending')",
            (group_key, prop["band"], prop["score"], prop["title_score"],
             prop["duration_score"], prop["date_score"], prop["fingerprint_score"]),
        )
        for cid in prop["member_ids"]:
            conn.execute(
                "INSERT INTO recon_proposal_member(proposal_id, candidate_id) VALUES(?,?)",
                (p_cur.lastrowid, cid),
            )

    # --- a little starter activity (NFR-4) -------------------------------
    for platform in ACCOUNTS:
        conn.execute(
            "INSERT INTO api_log(ts, platform, endpoint, method, ok, status, units_cost,"
            " latency_ms, message) VALUES(?,?,?,?,?,?,?,?,?)",
            (_iso(now - timedelta(minutes=12)), platform, f"/{platform}/profile", "GET",
             1, 200, 1, 180, "ok"),
        )
