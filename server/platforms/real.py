"""Live API clients (used when SOCIALBOND_DEMO=0 and credentials are present).

These implement the real OAuth and read paths through the same `_logged` choke
point as the demo client. They are deliberately focused on the read-only scope of
the core product. Instagram uses the "Instagram API with Instagram Login"
(Professional account required, but no Facebook Page link and no app review for
reading your own account); TikTok read access needs an app with Login Kit and
yourself as a sandbox target user — configuration/onboarding concerns, not code
shape.

Quota costs passed to `_logged` reflect each platform's accounting so the UI's
rate-limit view is accurate (NFR-1): YouTube counts in quota units, Instagram and
TikTok count requests.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from .. import config, credentials
from .base import PlatformClient


def _http_json(url: str, *, method: str = "GET", headers: dict | None = None,
               data: dict | None = None, json_body: dict | None = None) -> dict:
    body = None
    headers = dict(headers or {})
    if json_body is not None:
        body = json.dumps(json_body).encode()
        headers.setdefault("Content-Type", "application/json")
    elif data is not None:
        body = urllib.parse.urlencode(data).encode()
        headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        # Surface the platform's actual error body (e.g. why a token was rejected)
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")
        except Exception:
            pass
        msg = detail
        try:
            j = json.loads(detail)
            err = j.get("error")
            if isinstance(err, dict):  # TikTok / Google style
                msg = err.get("message") or err.get("code") or err.get("status") or detail
            elif err:  # OAuth style {"error":"..","error_description":".."}
                msg = f"{err} {j.get('error_description', '')}".strip()
        except Exception:
            pass
        endpoint = url.split("?")[0]
        raise RuntimeError(f"{method} {endpoint} -> HTTP {e.code}: {msg[:400]}") from None


def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _access_token(account: dict) -> str:
    return (account or {}).get("access_token", "")


def _iso_from_unix(ts) -> str | None:
    try:
        return datetime.fromtimestamp(int(ts), tz=timezone.utc).isoformat()
    except (TypeError, ValueError, OSError):
        return None


def _parse_iso8601_duration(s: str | None) -> int | None:
    """'PT1M5S' -> 65 seconds (YouTube contentDetails.duration)."""
    if not s:
        return None
    import re
    m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", s)
    if not m:
        return None
    h, mi, se = (int(x) if x else 0 for x in m.groups())
    return h * 3600 + mi * 60 + se


class _OAuthMixin:
    oauth_key = ""  # config.PLATFORM_META key

    def _oauth(self) -> dict:
        return config.PLATFORM_META[self.platform]["oauth"]

    def _creds(self) -> dict:
        # credentials stored in-app (encrypted), falling back to env vars
        c = credentials.get(self.platform)
        return {"client_id": c.get("client_id", ""),
                "client_secret": c.get("client_secret", ""),
                "redirect_uri": c.get("redirect_uri") or credentials.default_redirect(self.platform)}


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

    def fetch_videos(self) -> list[dict]:
        tok = _access_token(self.account)
        ch = self._logged("/youtube/channels.list", 1, lambda: _http_json(
            "https://www.googleapis.com/youtube/v3/channels"
            "?part=contentDetails&mine=true", headers=_bearer(tok)))
        items = ch.get("items") or []
        if not items:
            return []
        uploads = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
        video_ids, snippets, page = [], {}, None
        while True:
            def _pl(page=page):
                url = ("https://www.googleapis.com/youtube/v3/playlistItems"
                       "?part=contentDetails,snippet&maxResults=50&playlistId=" + uploads)
                if page:
                    url += "&pageToken=" + page
                return _http_json(url, headers=_bearer(tok))
            data = self._logged("/youtube/playlistItems.list", units=1, fn=_pl)
            for it in data.get("items", []):
                vid = it["contentDetails"]["videoId"]
                video_ids.append(vid)
                snippets[vid] = it.get("snippet", {})
            page = data.get("nextPageToken")
            if not page or len(video_ids) >= 200:
                break
        out = []
        for chunk in (video_ids[i:i + 50] for i in range(0, len(video_ids), 50)):
            def _v(chunk=chunk):
                return _http_json(
                    "https://www.googleapis.com/youtube/v3/videos"
                    "?part=contentDetails,statistics,snippet,status&id=" + ",".join(chunk),
                    headers=_bearer(tok))
            data = self._logged("/youtube/videos.list", units=1, fn=_v)
            for it in data.get("items", []):
                # The owner's uploads playlist includes private/unlisted videos;
                # only public ones belong in the cross-posting matrix.
                if (it.get("status") or {}).get("privacyStatus") != "public":
                    continue
                s, sn, cd = it.get("statistics", {}), it.get("snippet", {}), it.get("contentDetails", {})
                out.append({
                    "platform_post_id": it["id"],
                    "platform_url": f"https://youtube.com/watch?v={it['id']}",
                    "title": sn.get("title"), "caption": sn.get("description"),
                    "published_at": sn.get("publishedAt"),
                    "duration_seconds": _parse_iso8601_duration(cd.get("duration")),
                    "views": int(s["viewCount"]) if "viewCount" in s else None,
                    "likes": int(s["likeCount"]) if "likeCount" in s else None,
                    "comments": int(s["commentCount"]) if "commentCount" in s else None,
                    "shares": None})
        return out


class InstagramClient(_OAuthMixin, PlatformClient):
    """Instagram via the "Instagram API with Instagram Login" (Meta, 2024+).

    Authenticates the Instagram professional account directly — no Facebook
    Page link, no Facebook Login, no app review for reading your own account.
    Requirements that remain: the IG account must be Professional (Business or
    Creator), the redirect URI must be https (the TikTok bridge page covers
    this), and while the Meta app is in development mode the account must be
    added as an Instagram Tester.
    """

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
            return _http_json(self._oauth()["token_url"], method="POST", data={
                "client_id": c["client_id"], "client_secret": c["client_secret"],
                "grant_type": "authorization_code",
                "redirect_uri": c["redirect_uri"], "code": code})
        raw = self._logged("/instagram/oauth/token", 1, _do)
        if isinstance(raw.get("data"), list) and raw["data"]:  # documented wrapper
            raw = raw["data"][0]
        short = raw.get("access_token", "")
        # Exchange the short-lived (~1h) token for a ~60-day long-lived one (FR-2).
        def _long():
            return _http_json("https://graph.instagram.com/access_token?" +
                              urllib.parse.urlencode({
                                  "grant_type": "ig_exchange_token",
                                  "client_secret": c["client_secret"],
                                  "access_token": short}))
        try:
            ll = self._logged("/instagram/oauth/long_lived", 1, _long)
        except Exception:
            ll = {"access_token": short, "expires_in": 3600}
        expires = datetime.now(timezone.utc) + timedelta(seconds=ll.get("expires_in", 60 * 86400))
        return {"access_token": ll.get("access_token") or short, "refresh_token": None,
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
        def _do():
            return _http_json("https://graph.instagram.com/v23.0/me?" +
                              urllib.parse.urlencode({
                                  "fields": "username,name,followers_count,media_count",
                                  "access_token": tok}))
        data = self._logged("/instagram/account", units=1, fn=_do)
        return {"display_name": data.get("name") or data.get("username"),
                "handle": data.get("username"),
                "followers": data.get("followers_count"), "total_likes": None,
                "total_views": None, "video_count": data.get("media_count")}

    def fetch_metrics(self, platform_post_ids: list[str]) -> dict[str, dict]:
        tok = _access_token(self.account)
        out: dict[str, dict] = {}
        for media_id in platform_post_ids:
            def _do(media_id=media_id):
                return _http_json(f"https://graph.instagram.com/v23.0/{media_id}?" +
                                  urllib.parse.urlencode({
                                      "fields": "like_count,comments_count",
                                      "access_token": tok}))
            d = self._logged("/instagram/media", units=1, fn=_do)
            out[media_id] = {"views": None, "likes": d.get("like_count"),
                             "comments": d.get("comments_count"),
                             "shares": None}  # shares not exposed for all account types
        return out

    def fetch_videos(self) -> list[dict]:
        tok = _access_token(self.account)
        fields = ("id,caption,media_type,media_product_type,permalink,timestamp,"
                  "like_count,comments_count")
        out, after = [], None
        while True:
            def _do(after=after):
                params = {"fields": fields, "limit": 50, "access_token": tok}
                if after:
                    params["after"] = after
                return _http_json("https://graph.instagram.com/v23.0/me/media?"
                                  + urllib.parse.urlencode(params))
            data = self._logged("/instagram/media.list", units=1, fn=_do)
            for m in data.get("data", []):
                if m.get("media_type") not in ("VIDEO", "REELS") and \
                        m.get("media_product_type") != "REELS":
                    continue
                out.append({
                    "platform_post_id": m.get("id"),
                    "platform_url": m.get("permalink"),
                    "title": (m.get("caption") or "Untitled")[:120],
                    "caption": m.get("caption"),
                    "published_at": m.get("timestamp"),
                    "duration_seconds": None,
                    "views": None, "likes": m.get("like_count"),
                    "comments": m.get("comments_count"), "shares": None})
            cursors = (data.get("paging", {}) or {}).get("cursors", {}) or {}
            after = cursors.get("after")
            if not (data.get("paging", {}) or {}).get("next") or len(out) >= 200:
                break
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
        # /v2/video/query/ accepts at most 20 video_ids per request
        for chunk in (platform_post_ids[i:i + 20]
                      for i in range(0, len(platform_post_ids), 20)):
            def _do(chunk=chunk):
                return _http_json(
                    "https://open.tiktokapis.com/v2/video/query/?fields="
                    "id,view_count,like_count,comment_count,share_count",
                    method="POST", headers=_bearer(tok),
                    json_body={"filters": {"video_ids": chunk}})
            data = self._logged("/tiktok/video.query", units=1, fn=_do)
            for v in data.get("data", {}).get("videos", []):
                out[v["id"]] = {"views": v.get("view_count"), "likes": v.get("like_count"),
                                "comments": v.get("comment_count"), "shares": v.get("share_count")}
        return out

    def fetch_videos(self) -> list[dict]:
        tok = _access_token(self.account)
        fields = ("id,title,video_description,duration,create_time,share_url,"
                  "view_count,like_count,comment_count,share_count")
        out, cursor = [], None
        while True:
            def _do(cursor=cursor):
                body = {"max_count": 20}
                if cursor:
                    body["cursor"] = cursor
                return _http_json(
                    "https://open.tiktokapis.com/v2/video/list/?fields=" + fields,
                    method="POST", headers=_bearer(tok), json_body=body)
            data = self._logged("/tiktok/video.list", units=1, fn=_do).get("data", {})
            for v in data.get("videos", []):
                out.append({
                    "platform_post_id": v.get("id"),
                    "platform_url": v.get("share_url"),
                    "title": v.get("title") or v.get("video_description") or "Untitled",
                    "caption": v.get("video_description"),
                    "published_at": _iso_from_unix(v.get("create_time")),
                    "duration_seconds": v.get("duration"),
                    "views": v.get("view_count"), "likes": v.get("like_count"),
                    "comments": v.get("comment_count"), "shares": v.get("share_count")})
            cursor = data.get("cursor")
            if not data.get("has_more") or len(out) >= 200:
                break
        return out
