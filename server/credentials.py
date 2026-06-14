"""Per-platform developer-app credentials and the demo/live switch.

The user pastes a Client ID/Secret (from the platform's developer portal) into the
app; we store the secret encrypted and flip that platform to "live", so it uses
the real API instead of synthesised demo data. Everything is per-platform — you
can run YouTube live while TikTok is still in demo, etc.

This is a low-level module (depends only on db/crypto/config) so both the platform
clients and the services can use it without import cycles.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from . import config, crypto, db


def default_redirect(platform: str) -> str:
    return f"http://{config.HOST}:{config.PORT}/api/oauth/{platform}/callback"


def get(platform: str) -> dict:
    """Return decrypted credentials for a platform (empty dict if none)."""
    with db.cursor() as conn:
        row = conn.execute(
            "SELECT * FROM platform_app WHERE platform = ?", (platform,)).fetchone()
    if not row:
        # fall back to environment (supports the headless/live deployment path)
        env = config.oauth_credentials(platform)
        if env.get("client_id"):
            return {"client_id": env["client_id"], "client_secret": env["client_secret"],
                    "redirect_uri": env["redirect_uri"], "extra": {},
                    "live": not config.DEMO_MODE, "source": "env"}
        return {}
    secret = ""
    if row["client_secret"]:
        try:
            secret = crypto.decrypt(row["client_secret"])
        except ValueError:
            secret = ""
    extra = {}
    if row["extra"]:
        try:
            extra = json.loads(crypto.decrypt(row["extra"]))
        except (ValueError, json.JSONDecodeError):
            extra = {}
    return {
        "client_id": row["client_id"] or "",
        "client_secret": secret,
        "redirect_uri": row["redirect_uri"] or default_redirect(platform),
        "extra": extra,
        "live": bool(row["live"]),
        "source": "db",
    }


def save(platform: str, client_id: str, client_secret: str,
         redirect_uri: str | None = None, extra: dict | None = None) -> None:
    enc_secret = crypto.encrypt(client_secret) if client_secret else None
    enc_extra = crypto.encrypt(json.dumps(extra)) if extra else None
    redirect_uri = redirect_uri or default_redirect(platform)
    now = datetime.now(timezone.utc).isoformat()
    with db.cursor() as conn:
        existing = conn.execute(
            "SELECT platform, client_secret, extra FROM platform_app WHERE platform=?",
            (platform,)).fetchone()
        # keep the previous secret/extra if the form left them blank (edit case)
        if existing:
            if enc_secret is None:
                enc_secret = existing["client_secret"]
            if enc_extra is None:
                enc_extra = existing["extra"]
            conn.execute(
                "UPDATE platform_app SET client_id=?, client_secret=?, redirect_uri=?,"
                " extra=?, updated_at=? WHERE platform=?",
                (client_id, enc_secret, redirect_uri, enc_extra, now, platform))
        else:
            conn.execute(
                "INSERT INTO platform_app(platform, client_id, client_secret, redirect_uri,"
                " extra, live, updated_at) VALUES(?,?,?,?,?,0,?)",
                (platform, client_id, enc_secret, redirect_uri, enc_extra, now))


def set_live(platform: str, live: bool) -> None:
    with db.cursor() as conn:
        conn.execute("UPDATE platform_app SET live=? WHERE platform=?",
                     (1 if live else 0, platform))


def clear(platform: str) -> None:
    with db.cursor() as conn:
        conn.execute("DELETE FROM platform_app WHERE platform=?", (platform,))


def is_live(platform: str) -> bool:
    """True when this platform should call the real API rather than demo."""
    creds = get(platform)
    return bool(creds) and creds.get("live") and bool(creds.get("client_id"))


def any_live() -> bool:
    return any(is_live(p) for p in config.PLATFORMS)


def status(platform: str) -> dict:
    """Non-secret view for the UI (never returns the client secret)."""
    creds = get(platform)
    return {
        "platform": platform,
        "configured": bool(creds.get("client_id")),
        "live": bool(creds.get("live")),
        "client_id": creds.get("client_id", ""),
        "has_secret": bool(creds.get("client_secret")),
        "redirect_uri": creds.get("redirect_uri") or default_redirect(platform),
        "source": creds.get("source"),
    }
