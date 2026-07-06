"""Account connection, OAuth lifecycle, and token handling (§2.1, FR-1..4)."""
from __future__ import annotations

import json
import secrets
from datetime import datetime, timezone

from .. import config, credentials, crypto, db
from ..platforms import get_client


def _now():
    return datetime.now(timezone.utc)


def _parse(dt: str | None):
    if not dt:
        return None
    try:
        return datetime.fromisoformat(dt)
    except ValueError:
        return None


def effective_status(row: dict) -> str:
    """Derive connection status, treating an elapsed token as 'expired' (FR-3)."""
    if not row or row["status"] == "disconnected" or not row["oauth_tokens"]:
        return "disconnected"
    exp = _parse(row["token_expires_at"])
    if exp and exp <= _now():
        return "expired"
    return "connected"


def _meta(platform: str) -> dict:
    m = config.PLATFORM_META[platform]
    return {"platform": platform, "label": m["label"], "color": m["color"],
            "metrics_available": m["metrics"]}


def list_accounts() -> list[dict]:
    """Per-platform connection status (FR-3), always all three platforms."""
    with db.cursor() as conn:
        rows = {r["platform"]: dict(r) for r in
                conn.execute("SELECT * FROM account").fetchall()}
    out = []
    for platform in config.PLATFORMS:
        row = rows.get(platform)
        status = effective_status(row) if row else "disconnected"
        item = _meta(platform)
        item.update({
            "status": status,
            "connected": status == "connected",
            "display_name": row["display_name"] if row else None,
            "handle": row["handle"] if row else None,
            "token_expires_at": row["token_expires_at"] if row and status != "disconnected" else None,
            "last_refreshed_at": row["last_refreshed_at"] if row else None,
        })
        out.append(item)
    return out


def _store_tokens(conn, platform: str, tokens: dict, display_name=None, handle=None) -> None:
    enc = crypto.encrypt(json.dumps({
        "access_token": tokens.get("access_token"),
        "refresh_token": tokens.get("refresh_token"),
        "scope": tokens.get("scope", ""),
    }))
    existing = conn.execute(
        "SELECT id FROM account WHERE platform = ?", (platform,)).fetchone()
    now_iso = _now().isoformat()
    if existing:
        conn.execute(
            "UPDATE account SET status='connected', oauth_tokens=?, token_expires_at=?,"
            " connected_at=COALESCE(connected_at, ?), last_refreshed_at=?,"
            " display_name=COALESCE(?, display_name), handle=COALESCE(?, handle)"
            " WHERE platform=?",
            (enc, tokens.get("token_expires_at"), now_iso, now_iso,
             display_name, handle, platform),
        )
    else:
        conn.execute(
            "INSERT INTO account(platform, display_name, handle, status, oauth_tokens,"
            " token_expires_at, connected_at, last_refreshed_at) "
            "VALUES(?,?,?,'connected',?,?,?,?)",
            (platform, display_name, handle, enc, tokens.get("token_expires_at"),
             now_iso, now_iso),
        )


def begin_connect(platform: str) -> dict:
    """Start the OAuth flow.

    Demo mode completes the connection in-process and returns {connected:true}.
    Real mode returns an {authorize_url} for the browser to redirect to; the
    callback (`complete_oauth`) finishes it.
    """
    if platform not in config.PLATFORMS:
        raise ValueError("unknown platform")
    client = get_client(platform)
    # The platform prefix lets the self-hosted https bridge page route the
    # redirect back to the right local callback (TikTok and Instagram both
    # reject localhost redirect URIs, so one bridge URL serves them all).
    state = f"{platform}.{secrets.token_urlsafe(24)}"
    verifier = secrets.token_urlsafe(48)
    with db.cursor() as conn:
        conn.execute(
            "INSERT INTO oauth_state(state, platform, code_verifier, created_at) "
            "VALUES(?,?,?,?)", (state, platform, verifier, _now().isoformat()))

    if not credentials.is_live(platform):
        # demo/simulated connection — completes in-process, no redirect
        tokens = client.exchange_code("demo-code", verifier)
        info = config.PLATFORM_META[platform]
        with db.cursor() as conn:
            conn.execute("DELETE FROM oauth_state WHERE state = ?", (state,))
            existing = conn.execute(
                "SELECT display_name, handle FROM account WHERE platform=?",
                (platform,)).fetchone()
            dn = existing["display_name"] if existing else info["label"]
            handle = existing["handle"] if existing else None
            _store_tokens(conn, platform, tokens, dn, handle)
        return {"connected": True, "platform": platform}

    # PKCE challenge (TikTok); Google/Meta ignore it harmlessly here.
    import base64
    import hashlib
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    return {"connected": False, "authorize_url": client.authorize_url(state, challenge)}


def complete_oauth(platform: str, code: str, state: str) -> dict:
    """OAuth redirect callback (real mode)."""
    with db.cursor() as conn:
        row = conn.execute(
            "SELECT code_verifier FROM oauth_state WHERE state=? AND platform=?",
            (state, platform)).fetchone()
        if not row:
            raise ValueError("invalid or expired OAuth state")
        verifier = row["code_verifier"]
        conn.execute("DELETE FROM oauth_state WHERE state=?", (state,))
    client = get_client(platform)
    tokens = client.exchange_code(code, verifier)
    profile = {}
    try:
        profile = get_client(platform, {"access_token": tokens.get("access_token")}).fetch_profile()
    except Exception:  # profile fetch is best-effort at connect time
        pass
    with db.cursor() as conn:
        _store_tokens(conn, platform, tokens,
                      profile.get("display_name"), profile.get("handle"))
    return {"connected": True, "platform": platform}


def reauthorize(platform: str) -> dict:
    """One-action re-authorization (FR-3)."""
    return begin_connect(platform)


def disconnect(platform: str) -> dict:
    """Disconnect a platform without touching the others (FR-4).

    Tokens are cleared, but the canonical works/posts remain — so missing
    detection still works and reconnecting restores live metrics.
    """
    with db.cursor() as conn:
        conn.execute(
            "UPDATE account SET status='disconnected', oauth_tokens=NULL,"
            " token_expires_at=NULL WHERE platform=?", (platform,))
    return {"connected": False, "platform": platform}


def simulate_expiry(platform: str) -> dict:
    """Demo helper: force a token to look expired to exercise the re-auth UI."""
    past = datetime(2020, 1, 1, tzinfo=timezone.utc).isoformat()
    with db.cursor() as conn:
        conn.execute(
            "UPDATE account SET status='connected', token_expires_at=? WHERE platform=?",
            (past, platform))
    return {"platform": platform, "status": "expired"}


def decrypt_tokens(row: dict) -> dict:
    if not row or not row["oauth_tokens"]:
        return {}
    try:
        return json.loads(crypto.decrypt(row["oauth_tokens"]))
    except ValueError:
        return {}


def ensure_fresh_token(conn, row: dict) -> dict:
    """Auto-refresh a token nearing expiry (FR-2). Returns access creds for a client."""
    tokens = decrypt_tokens(row)
    exp = _parse(row["token_expires_at"])
    # only refresh when actually close to expiry, so a freshly issued token is
    # used as-is (a TikTok token is valid 24h; refreshing it immediately was both
    # wasteful and a failure surface)
    near = exp and (exp - _now()).total_seconds() < 600  # within 10 minutes
    if near and tokens.get("refresh_token"):
        client = get_client(row["platform"], {"access_token": tokens.get("access_token")})
        try:
            new = client.refresh_tokens(tokens["refresh_token"])
            if new.get("access_token"):  # never overwrite a good token with an empty one
                _store_tokens(conn, row["platform"], new, row["display_name"], row["handle"])
                tokens = decrypt_tokens(
                    conn.execute("SELECT * FROM account WHERE platform=?",
                                 (row["platform"],)).fetchone())
        except Exception:
            pass  # surfaced as stale data, not a crash (NFR-2)
    return tokens


_CONTENT_TABLES = ("recon_proposal_member", "recon_proposal", "recon_candidate",
                   "metric_history", "metrics", "platform_post", "work",
                   "account_snapshot", "api_log", "oauth_state", "account")


def diagnose(platform: str) -> dict:
    """Non-destructive connection diagnostic: what scopes were granted, a token
    preview, and the raw result of a live profile call (with the platform's own
    error text). Used to debug a real connection."""
    with db.cursor() as conn:
        row = conn.execute("SELECT * FROM account WHERE platform=?", (platform,)).fetchone()
    if not row:
        return {"platform": platform, "connected": False, "note": "account not connected"}
    row = dict(row)
    tokens = decrypt_tokens(row)
    at = tokens.get("access_token") or ""
    out = {
        "platform": platform,
        "status": effective_status(row),
        "token_expires_at": row["token_expires_at"],
        "requested_scope": ",".join(config.PLATFORM_META[platform]["oauth"]["scopes"]),
        "granted_scope": tokens.get("scope"),
        "access_token_len": len(at),
        "access_token_preview": (at[:6] + "…" + at[-4:]) if len(at) > 12 else (at or None),
        "has_refresh_token": bool(tokens.get("refresh_token")),
        "credentials": credentials.status(platform),
    }
    client = get_client(platform, {"access_token": at})
    try:
        out["live_profile_call"] = {"ok": True, "result": client.fetch_profile()}
    except Exception as e:  # noqa: BLE001
        out["live_profile_call"] = {"ok": False, "error": str(e)}
    return out


def reset_demo() -> dict:
    """Wipe all data back to the first-run empty state (demo convenience)."""
    with db.cursor() as conn:
        for table in (*_CONTENT_TABLES, "setting"):
            conn.execute(f"DELETE FROM {table}")
    return {"reset": True}


def start_fresh() -> dict:
    """Clear demo content and switch to 'bring your own data' mode.

    Preserves saved developer-app credentials, and sets data_mode=live so the
    demo seed never repopulates on the next launch.
    """
    with db.cursor() as conn:
        for table in _CONTENT_TABLES:
            conn.execute(f"DELETE FROM {table}")
        db.set_setting(conn, "data_mode", "live")
    return {"ok": True, "mode": "live"}
