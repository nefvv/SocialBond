"""One-time back-fill reconciliation of pre-existing videos (FR-12, §4).

Surfaces the matcher's proposals for the user to confirm or reject. Confirming a
proposal promotes its members into a single canonical Work with one PlatformPost
per platform — after which day-to-day missing detection is exact. Nothing is ever
merged without explicit confirmation.
"""
from __future__ import annotations

import random
import statistics
from datetime import datetime, timedelta, timezone

from .. import config, db
from ..platforms import demo_data


def _now():
    return datetime.now(timezone.utc)


def _candidate_dict(row) -> dict:
    d = dict(row)
    d["label"] = config.PLATFORM_META[d["platform"]]["label"]
    d["color"] = config.PLATFORM_META[d["platform"]]["color"]
    return d


def get_reconciliation() -> dict:
    with db.cursor() as conn:
        proposals = conn.execute(
            "SELECT * FROM recon_proposal WHERE status='pending' ORDER BY score DESC"
        ).fetchall()
        out = []
        matched_ids = set()
        for p in proposals:
            members = conn.execute(
                "SELECT c.* FROM recon_candidate c "
                "JOIN recon_proposal_member m ON m.candidate_id = c.id "
                "WHERE m.proposal_id=? AND c.status='pending'", (p["id"],)).fetchall()
            if len(members) < 2:
                continue
            for m in members:
                matched_ids.add(m["id"])
            out.append({
                "id": p["id"], "band": p["band"], "score": p["score"],
                "scores": {"title": p["title_score"], "duration": p["duration_score"],
                           "date": p["date_score"], "fingerprint": p["fingerprint_score"]},
                "members": [_candidate_dict(m) for m in members],
            })
        unmatched = conn.execute(
            "SELECT * FROM recon_candidate WHERE status='pending'").fetchall()
        unmatched = [_candidate_dict(r) for r in unmatched if r["id"] not in matched_ids]

    return {
        "proposals": out,
        "unmatched": unmatched,
        "pending_count": len(out),
        "bands": {"high": "Auto-suggested — confident match",
                  "mid": "Possible match — please review",
                  "low": "Treated as distinct"},
    }


def _synth_metrics(conn, post_id: int, platform: str, seed: str) -> None:
    """Attach plausible metrics + 14-day history to a back-filled post (demo).

    In live mode this is where you'd call client.fetch_metrics for the post id.
    """
    rng = random.Random(seed)
    base = int(rng.uniform(80000, 420000) * demo_data.PLATFORM_PROFILE[platform]["reach"])
    m = demo_data._metrics_for(base, platform, rng)
    now = _now()
    conn.execute(
        "INSERT INTO metrics(platform_post_id, views, likes, shares, comments, fetched_at)"
        " VALUES(?,?,?,?,?,?)",
        (post_id, m["views"], m["likes"], m["shares"], m["comments"], now.isoformat()))
    for d in range(demo_data.HISTORY_DAYS):
        snap = (now - timedelta(days=demo_data.HISTORY_DAYS - 1 - d)).date().isoformat()
        conn.execute(
            "INSERT OR IGNORE INTO metric_history(platform_post_id, snapshot_date, views,"
            " likes, shares, comments) VALUES(?,?,?,?,?,?)",
            (post_id, snap, demo_data._ramp(m["views"], d, demo_data.HISTORY_DAYS),
             demo_data._ramp(m["likes"], d, demo_data.HISTORY_DAYS),
             demo_data._ramp(m["shares"], d, demo_data.HISTORY_DAYS),
             demo_data._ramp(m["comments"], d, demo_data.HISTORY_DAYS)))


def confirm_proposal(proposal_id: int) -> dict:
    with db.cursor() as conn:
        prop = conn.execute("SELECT * FROM recon_proposal WHERE id=?",
                            (proposal_id,)).fetchone()
        if not prop or prop["status"] != "pending":
            raise ValueError("proposal not found or already resolved")
        members = conn.execute(
            "SELECT c.* FROM recon_candidate c "
            "JOIN recon_proposal_member m ON m.candidate_id=c.id "
            "WHERE m.proposal_id=? AND c.status='pending'", (proposal_id,)).fetchall()
        if len(members) < 2:
            raise ValueError("proposal has too few pending members")

        work_id = _create_work(conn, members)
        conn.execute("UPDATE recon_proposal SET status='confirmed' WHERE id=?", (proposal_id,))
    return {"confirmed": True, "work_id": work_id}


def create_work_from_candidate(candidate_id: int) -> dict:
    with db.cursor() as conn:
        cand = conn.execute("SELECT * FROM recon_candidate WHERE id=? AND status='pending'",
                            (candidate_id,)).fetchone()
        if not cand:
            raise ValueError("candidate not found or already resolved")
        work_id = _create_work(conn, [cand])
    return {"confirmed": True, "work_id": work_id}


def _create_work(conn, members) -> int:
    title = max((m["title"] for m in members), key=lambda t: len(t or ""))
    durations = [m["duration_seconds"] for m in members if m["duration_seconds"]]
    duration = int(statistics.median(durations)) if durations else None
    created = min((m["published_at"] for m in members if m["published_at"]),
                  default=_now().isoformat())
    accent = members[0]["accent"]
    work_cur = conn.execute(
        "INSERT INTO work(canonical_title, description, duration_seconds, accent, created_at)"
        " VALUES(?,?,?,?,?)",
        (title, f"{title} — reconciled from {len(members)} platform(s).",
         duration, accent, created))
    work_id = work_cur.lastrowid
    for m in members:
        post_cur = conn.execute(
            "INSERT INTO platform_post(work_id, platform, platform_post_id, platform_url,"
            " title, caption, published_at) VALUES(?,?,?,?,?,?,?)",
            (work_id, m["platform"], m["platform_post_id"], m["platform_url"],
             m["title"], m["caption"], m["published_at"]))
        _synth_metrics(conn, post_cur.lastrowid, m["platform"], f"recon:{m['id']}")
        conn.execute("UPDATE recon_candidate SET status='confirmed' WHERE id=?", (m["id"],))
    return work_id


def reject_proposal(proposal_id: int) -> dict:
    with db.cursor() as conn:
        conn.execute("UPDATE recon_proposal SET status='rejected' WHERE id=?", (proposal_id,))
    return {"rejected": True}


def dismiss_candidate(candidate_id: int) -> dict:
    with db.cursor() as conn:
        conn.execute("UPDATE recon_candidate SET status='rejected' WHERE id=?", (candidate_id,))
    return {"dismissed": True}
