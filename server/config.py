"""Central configuration for SocialBond.

Everything is read from the environment so the same code runs in demo mode
(default, zero setup) and against the real platform APIs (set credentials +
SOCIALBOND_DEMO=0). No secret ever reaches the client; see crypto.py for how
OAuth tokens are encrypted at rest (NFR-3).
"""
from __future__ import annotations

import os
import secrets
import stat
import sys
from pathlib import Path

# When packaged with PyInstaller (--onefile), read-only assets are unpacked to a
# temporary dir (sys._MEIPASS); the writable database must live elsewhere.
FROZEN = getattr(sys, "frozen", False)
if FROZEN:
    RESOURCE_ROOT = Path(sys._MEIPASS)            # bundled web/ + schema.sql
    APP_ROOT = Path(sys.executable).resolve().parent
else:
    RESOURCE_ROOT = Path(__file__).resolve().parent.parent
    APP_ROOT = RESOURCE_ROOT

WEB_DIR = RESOURCE_ROOT / "web"
SCHEMA_PATH = RESOURCE_ROOT / "server" / "schema.sql"


def _default_data_dir() -> Path:
    env = os.environ.get("SOCIALBOND_DATA_DIR")
    if env:
        return Path(env)
    if FROZEN:
        # a stable, always-writable per-user location for the exe
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or str(Path.home())
        return Path(base) / "SocialBond"
    return APP_ROOT / "data"


DATA_DIR = _default_data_dir()
DB_PATH = DATA_DIR / "socialbond.db"
SECRET_PATH = DATA_DIR / ".secret"

VERSION = "1.0.0"

HOST = os.environ.get("SOCIALBOND_HOST", "127.0.0.1")
PORT = int(os.environ.get("SOCIALBOND_PORT", "8765"))

# Demo mode (default ON): the platform clients synthesise realistic data instead
# of calling TikTok / Instagram / YouTube, so the whole dashboard works with zero
# credentials. Set SOCIALBOND_DEMO=0 and supply OAuth credentials to go live.
DEMO_MODE = os.environ.get("SOCIALBOND_DEMO", "1").strip().lower() not in {"0", "false", "no"}

# Analytics cache TTL (FR-7): default 1 hour, configurable inside the 1-6h band.
CACHE_TTL_SECONDS = int(os.environ.get("SOCIALBOND_CACHE_TTL_SECONDS", str(60 * 60)))

PLATFORMS = ("tiktok", "instagram", "youtube")

# Per-platform metadata used across the app. Rate limits mirror the spec (NFR-1):
#   TikTok      6 requests / minute / token
#   Instagram   ~200 calls / hour / user
#   YouTube     10,000 quota units / day (videos.list ~ a few units each)
# Brand colours are used only as small accents in the UI (UI-3).
PLATFORM_META = {
    "tiktok": {
        "label": "TikTok",
        "color": "#25F4EE",
        "accent": "#FE2C55",
        "rate_limit": {"kind": "per_minute", "limit": 6},
        "oauth": {
            "authorize_url": "https://www.tiktok.com/v2/auth/authorize/",
            "token_url": "https://open.tiktokapis.com/v2/oauth/token/",
            "scopes": ["user.info.basic", "user.info.stats", "video.list"],
        },
        "metrics": {"views": True, "likes": True, "comments": True, "shares": True},
    },
    "instagram": {
        "label": "Instagram",
        "color": "#E1306C",
        "accent": "#F77737",
        "rate_limit": {"kind": "per_hour", "limit": 200},
        # "Instagram API with Instagram Login" (2024+): authenticates the IG
        # professional account directly — no linked Facebook Page, no Facebook
        # Login. Data calls go to graph.instagram.com.
        "oauth": {
            "authorize_url": "https://www.instagram.com/oauth/authorize",
            "token_url": "https://api.instagram.com/oauth/access_token",
            "scopes": ["instagram_business_basic"],
        },
        # Shares are not exposed for every IG account type (FR-9 / NFR-5).
        "metrics": {"views": True, "likes": True, "comments": True, "shares": False},
    },
    "youtube": {
        "label": "YouTube",
        "color": "#FF0000",
        "accent": "#FF0000",
        "rate_limit": {"kind": "per_day_units", "limit": 10000},
        "oauth": {
            "authorize_url": "https://accounts.google.com/o/oauth2/v2/auth",
            "token_url": "https://oauth2.googleapis.com/token",
            "scopes": [
                "https://www.googleapis.com/auth/youtube.readonly",
                "https://www.googleapis.com/auth/yt-analytics.readonly",
            ],
        },
        # YouTube does not surface a public per-video "shares" metric via the
        # Data API, so it is treated as unavailable (FR-9).
        "metrics": {"views": True, "likes": True, "comments": True, "shares": False},
    },
}


def oauth_credentials(platform: str) -> dict:
    """Real-mode OAuth credentials for a platform, read from the environment."""
    p = platform.upper()
    return {
        "client_id": os.environ.get(f"{p}_CLIENT_ID", ""),
        "client_secret": os.environ.get(f"{p}_CLIENT_SECRET", ""),
        "redirect_uri": os.environ.get(
            f"{p}_REDIRECT_URI", f"http://{HOST}:{PORT}/api/oauth/{platform}/callback"
        ),
    }


def ensure_data_dir() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def master_secret() -> bytes:
    """Return the master key used to derive token-encryption keys.

    Priority: SOCIALBOND_SECRET env var, else a persisted random key in
    data/.secret (created on first run, 0600). The key never leaves the server.
    """
    env = os.environ.get("SOCIALBOND_SECRET")
    if env:
        return env.encode("utf-8")
    ensure_data_dir()
    if SECRET_PATH.exists():
        return SECRET_PATH.read_bytes()
    key = secrets.token_bytes(32)
    SECRET_PATH.write_bytes(key)
    try:
        SECRET_PATH.chmod(stat.S_IRUSR | stat.S_IWUSR)  # 0600
    except OSError:
        pass
    return key
