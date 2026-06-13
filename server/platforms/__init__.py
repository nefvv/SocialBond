"""Platform client factory.

`get_client(platform)` returns a DemoClient by default, or the live client when
SOCIALBOND_DEMO=0. Callers never branch on mode — they just ask for a client.
"""
from __future__ import annotations

from .. import config
from .base import PlatformClient
from .demo import DemoClient
from .real import InstagramClient, TikTokClient, YouTubeClient

_REAL = {
    "youtube": YouTubeClient,
    "instagram": InstagramClient,
    "tiktok": TikTokClient,
}


def get_client(platform: str, account: dict | None = None) -> PlatformClient:
    if platform not in config.PLATFORMS:
        raise ValueError(f"unknown platform: {platform}")
    if config.DEMO_MODE:
        return DemoClient(platform, account)
    return _REAL[platform](account)
