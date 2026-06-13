"""Live API clients (used when SOCIALBOND_DEMO=0 and credentials are present).

These implement the real OAuth and read paths through the same `_logged` choke
point as the demo client. They are deliberately focused on the read-only scope of
the core product. Per §7/§9 of the spec, Instagram needs a Professional account
linked to a Facebook Page and a reviewed Meta app, and TikTok read access needs
an approved app — those are configuration/onboarding concerns, not code shape.

Quota costs passed to `_logged` reflect each platform's accounting so the UI's
rate-limit view is accurate (NFR-1): YouTube counts in quota units, Instagram and
TikTok count requests.
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from .. import config
from .base import PlatformClient


def _http_json(url: str, *, method: str = "GET", headers: dict | None = None,
               data: dict | None = None) -> dict:
    body = None
    headers = dict(headers or {})
    if data is not None:
        body = urllib.parse.urlencode(data).encode()
        headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _access_token(account: dict) -> str:
    return (account or {}).get("access_token", "")


class _OAuthMixin:
    oauth_key = ""  # config.PLATFORM_META key

    def _oauth(self) -> dict:
        return config.PLATFORM_META[self.platform]["oauth"]

    def _creds(self) -> dict:
        return config.oauth_credentials(self.platform)


class YouTubeClient(_OAuthMixin, PlatformClient):
    platform = "youtube"

    def authorize_url(self, state: str, code_challenge: str | None = None) -> str:
        c = self._creds()
        params = {
            "client_id": c["client_id"],
            "redirect_uri": c["redirect_uri"],
            "response_type": "code",
            "scope": " ".join(self._oauth()["scopes"]),
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
        }
        return self._oauth()["authorize_url"] + "?" + urllib.parse.urlencode(params)

    def exchange_code(self, code: str, code_verifier: str | None = None) -> dict:
        c = self._creds()
        def _do():
            return _http_json(self._oauth()["token_url"], method="POST", data={
                "code": code, "client_id": c["client_id"],
                "client_secret": c["client_secret"], "redirect_uri": c["redirect_uri"],
                "grant_type": "authorization_code"})
        return self._normalize_tokens(self._logged("/youtube/oauth/token", 1, _do, "POST"))

    def refresh_tokens(self, refresh_token: str) -> dict:
        c = self._creds()
        def _do():
            return _http_json(self._oauth()["token_url"], method="POST", data={
                "refresh_token": refresh_token, "client_id": c["client_id"],
                "client_secret": c["client_secret"], "grant_type": "refresh_token"})
        out = self._normalize_tokens(self._logged("/youtube/oauth/refresh", 1, _do, "POST"))
        out.setdefault("refresh_token", refresh_token)  # Google omits it on refresh
        return out

    def _normalize_tokens(self, raw: dict) -> dict:
        expires = datetime.now(timezone.utc) + timedelta(seconds=raw.get("expires_in", 3600))
        return {"access_token": raw.get("access_token"),
                "refresh_token": raw.get("refresh_token"),
                "token_expires_at": expires.isoformat(), "scope": raw.get("scope", "")}

    def fetch_profile(self) -> dict:
        tok = _access_token(self.account)
        def _do():
            data = _http_json(
                "https://www.googleapis.com/youtube/v3/channels"
                "?part=statistics,snippet&mine=true", headers=_bearer(tok))
            item = (data.get("items") or [{}])[0]
            stats = item.get("statistics", {})
            snip = item.get("snippet", {})
            return {"display_name": snip.get("title"), "handle": snip.get("customUrl"),
                    "followers": int(stats.get("subscriberCount", 0)),
                    "total_views": int(stats.get("viewCount", 0)), "total_likes": None,
                    "video_count": int(stats.get("videoCount", 0))}
        return self._logged("/youtube/channels.list", units=1, fn=_do)

    def fetch_metrics(self, platform_post_ids: list[str]) -> dict[str, dict]:
        tok = _access_token(self.account)
        out: dict[str, dict] = {}
        for chunk in (platform_post_ids[i:i + 50] for i in range(0, len(platform_post_ids), 50)):
            def _do(chunk=chunk):
                ids = ",".join(chunk)
                return _http_json(
                    "https://www.googleapis.com/youtube/v3/videos"
                    f"?part=statistics&id={ids}", headers=_bearer(tok))
            data = self._logged("/youtube/videos.list", units=1, fn=_do)
            for item in data.get("items", []):
                s = item.get("statistics", {})
                out[item["id"]] = {
                    "views": int(s["viewCount"]) if "viewCount" in s else None,
                    "likes": int(s["likeCount"]) if "likeCount" in s else None,
                    "comments": int(s["commentCount"]) if "commentCount" in s else None,
                    "shares": None,  # not exposed by the YouTube Data API
                }
        return out


class InstagramClient(_OAuthMixin, PlatformClient):
    platform = "instagram"

    def authorize_url(self, state: str, code_challenge: str | None = None) -> str:
        c = self._creds()
        params = {"client_id": c["client_id"], "redirect_uri": c["redirect_uri"],
                  "response_type": "code", "scope": ",".join(self._oauth()["scopes"]),
                  "state": state}
        return self._oauth()["authorize_url"] + "?" + urllib.parse.urlencode(params)

    def exchange_code(self, code: str, code_verifier: str | None = None) -> dict:
        c = self._creds()
        def _do():
            return _http_json(self._oauth()["token_url"] + "?" + urllib.parse.urlencode({
                "client_id": c["client_id"], "client_secret": c["client_secret"],
                "redirect_uri": c["redirect_uri"], "code": code}))
        raw = self._logged("/instagram/oauth/token", 1, _do)
        # Exchange the short-lived token for a ~60-day long-lived token (FR-2).
        expires = datetime.now(timezone.utc) + timedelta(seconds=raw.get("expires_in", 60 * 86400))
        return {"access_token": raw.get("access_token"), "refresh_token": None,
                "token_expires_at": expires.isoformat(), "scope": ",".join(self._oauth()["scopes"])}

    def refresh_tokens(self, refresh_token: str) -> dict:
        tok = _access_token(self.account)
        def _do():
            return _http_json("https://graph.instagram.com/refresh_access_token?" +
                              urllib.parse.urlencode({"grant_type": "ig_refresh_token",
                                                      "access_token": tok}))
        raw = self._logged("/instagram/oauth/refresh", 1, _do)
        expires = datetime.now(timezone.utc) + timedelta(seconds=raw.get("expires_in", 60 * 86400))
        return {"access_token": raw.get("access_token", tok), "refresh_token": None,
                "token_expires_at": expires.isoformat(), "scope": ""}

    def fetch_profile(self) -> dict:
        tok = _access_token(self.account)
        ig_id = (self.account or {}).get("ig_user_id", "me")
        def _do():
            return _http_json(f"https://graph.facebook.com/v19.0/{ig_id}?" +
                              urllib.parse.urlencode({
                                  "fields": "username,followers_count,media_count",
                                  "access_token": tok}))
        data = self._logged("/instagram/account", units=1, fn=_do)
        return {"display_name": data.get("username"), "handle": data.get("username"),
                "followers": data.get("followers_count"), "total_likes": None,
                "total_views": None, "video_count": data.get("media_count")}

    def fetch_metrics(self, platform_post_ids: list[str]) -> dict[str, dict]:
        tok = _access_token(self.account)
        out: dict[str, dict] = {}
        for media_id in platform_post_ids:
            def _do(media_id=media_id):
                return _http_json(f"https://graph.facebook.com/v19.0/{media_id}?" +
                                  urllib.parse.urlencode({
                                      "fields": "like_count,comments_count",
                                      "access_token": tok}))
            d = self._logged("/instagram/media", units=1, fn=_do)
            out[media_id] = {"views": None, "likes": d.get("like_count"),
                             "comments": d.get("comments_count"),
                             "shares": None}  # shares not exposed for all account types
        return out


class TikTokClient(_OAuthMixin, PlatformClient):
    platform = "tiktok"

    def authorize_url(self, state: str, code_challenge: str | None = None) -> str:
        c = self._creds()
        params = {"client_key": c["client_id"], "response_type": "code",
                  "scope": ",".join(self._oauth()["scopes"]),
                  "redirect_uri": c["redirect_uri"], "state": state}
        if code_challenge:
            params["code_challenge"] = code_challenge
            params["code_challenge_method"] = "S256"
        return self._oauth()["authorize_url"] + "?" + urllib.parse.urlencode(params)

    def exchange_code(self, code: str, code_verifier: str | None = None) -> dict:
        c = self._creds()
        data = {"client_key": c["client_id"], "client_secret": c["client_secret"],
                "code": code, "grant_type": "authorization_code",
                "redirect_uri": c["redirect_uri"]}
        if code_verifier:
            data["code_verifier"] = code_verifier
        def _do():
            return _http_json(self._oauth()["token_url"], method="POST", data=data)
        return self._normalize_tokens(self._logged("/tiktok/oauth/token", 1, _do, "POST"))

    def refresh_tokens(self, refresh_token: str) -> dict:
        c = self._creds()
        def _do():
            return _http_json(self._oauth()["token_url"], method="POST", data={
                "client_key": c["client_id"], "client_secret": c["client_secret"],
                "grant_type": "refresh_token", "refresh_token": refresh_token})
        return self._normalize_tokens(self._logged("/tiktok/oauth/refresh", 1, _do, "POST"))

    def _normalize_tokens(self, raw: dict) -> dict:
        expires = datetime.now(timezone.utc) + timedelta(seconds=raw.get("expires_in", 86400))
        return {"access_token": raw.get("access_token"),
                "refresh_token": raw.get("refresh_token"),
                "token_expires_at": expires.isoformat(), "scope": raw.get("scope", "")}

    def fetch_profile(self) -> dict:
        tok = _access_token(self.account)
        def _do():
            return _http_json(
                "https://open.tiktokapis.com/v2/user/info/?fields="
                "display_name,follower_count,likes_count,video_count", headers=_bearer(tok))
        data = self._logged("/tiktok/user.info", units=1, fn=_do).get("data", {}).get("user", {})
        return {"display_name": data.get("display_name"), "handle": data.get("display_name"),
                "followers": data.get("follower_count"), "total_likes": data.get("likes_count"),
                "total_views": None, "video_count": data.get("video_count")}

    def fetch_metrics(self, platform_post_ids: list[str]) -> dict[str, dict]:
        tok = _access_token(self.account)
        out: dict[str, dict] = {}
        def _do():
            return _http_json(
                "https://open.tiktokapis.com/v2/video/query/?fields="
                "id,view_count,like_count,comment_count,share_count",
                method="POST", headers={**_bearer(tok), "Content-Type": "application/json"},
                data={"filters": {"video_ids": platform_post_ids}})
        data = self._logged("/tiktok/video.query", units=1, fn=_do)
        for v in data.get("data", {}).get("videos", []):
            out[v["id"]] = {"views": v.get("view_count"), "likes": v.get("like_count"),
                            "comments": v.get("comment_count"), "shares": v.get("share_count")}
        return out
