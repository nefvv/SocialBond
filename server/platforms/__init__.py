"""Platform client factory.

`get_client(platform)` returns a DemoClient by default, or the live client when
SOCIALBOND_DEMO=0. Callers never branch on mode — they just ask for a client.
"""
from __future__ import annotations

from .. import config, credentials
from .base import PlatformClient
from .demo import DemoClient
from .real import InstagramClient, TikTokClient, YouTubeClient

_REAL = {
    "youtube": YouTubeClient,
    "instagram": InstagramClient,
    "tiktok": TikTokClient,
}


def get_client(platform: str, account: dict | None = None) -> PlatformClient:
    """Real client when this platform is configured + live, else the demo client.

    The decision is per-platform, so you can connect one real account while the
    others stay in demo.
    """
    if platform not in config.PLATFORMS:
        raise ValueError(f"unknown platform: {platform}")
    if credentials.is_live(platform):
        return _REAL[platform](account)
    return DemoClient(platform, account)
