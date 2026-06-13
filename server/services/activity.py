"""Activity / observability surface (NFR-4).

Exposes the platform API call log, a rolled-up summary, and live rate-limit
status so the user can see exactly what the tool is doing and why a platform
might be throttled.
"""
from __future__ import annotations

from .. import db, ratelimit


def list_activity(limit: int = 50, platform: str | None = None) -> dict:
    limit = max(1, min(limit, 500))
    with db.cursor() as conn:
        if platform:
            rows = conn.execute(
                "SELECT * FROM api_log WHERE platform=? ORDER BY id DESC LIMIT ?",
                (platform, limit)).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM api_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        totals = conn.execute(
            "SELECT COUNT(*) c, SUM(CASE WHEN ok=0 THEN 1 ELSE 0 END) errs FROM api_log"
        ).fetchone()
        by_platform = conn.execute(
            "SELECT platform, COUNT(*) c, SUM(CASE WHEN ok=0 THEN 1 ELSE 0 END) errs,"
            " SUM(units_cost) units FROM api_log GROUP BY platform").fetchall()
        last_error = conn.execute(
            "SELECT * FROM api_log WHERE ok=0 ORDER BY id DESC LIMIT 1").fetchone()

    return {
        "events": db.rows_to_dicts(rows),
        "summary": {
            "total_calls": totals["c"] or 0,
            "total_errors": totals["errs"] or 0,
            "by_platform": db.rows_to_dicts(by_platform),
            "last_error": dict(last_error) if last_error else None,
        },
        "rate_limits": ratelimit.all_status(),
    }


def rate_limits() -> dict:
    return {"rate_limits": ratelimit.all_status()}
