"""HTTP server, router, and static file serving.

A tiny dependency-free router (method + regex -> handler) over the stdlib
ThreadingHTTPServer. Handlers return plain Python objects (serialised to JSON),
an (status, obj) tuple, or a Redirect; ApiError maps to a JSON error response.
Anything not under /api is served from web/ (single-page app).
"""
from __future__ import annotations

import json
import mimetypes
import os
import re
import threading
import traceback
import webbrowser
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import config, credentials, db
from .platforms import demo_data
from .services import accounts as accounts_svc
from .services import activity as activity_svc
from .services import analytics as analytics_svc
from .services import ig_export as ig_export_svc
from .services import ingest as ingest_svc
from .services import reconcile as reconcile_svc
from .services import videos as videos_svc


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass
class Redirect:
    location: str
    status: int = 302


@dataclass
class Request:
    method: str
    path: str
    params: dict
    query: dict
    body: dict


ROUTES: list[tuple] = []


def route(method: str, pattern: str):
    compiled = re.compile("^" + pattern + "$")

    def deco(fn):
        ROUTES.append((method.upper(), compiled, fn))
        return fn

    return deco


# ---------------------------------------------------------------------------
# API handlers
# ---------------------------------------------------------------------------
@route("GET", r"/api/health")
def _health(req: Request):
    return {
        "ok": True,
        "version": config.VERSION,
        "demo_mode": config.DEMO_MODE,
        "platforms": [config.PLATFORM_META[p] | {"platform": p} for p in config.PLATFORMS],
        "cache_ttl_seconds": config.CACHE_TTL_SECONDS,
    }


@route("GET", r"/api/accounts")
def _accounts(req: Request):
    return {"accounts": accounts_svc.list_accounts()}


def _platform_or_400(platform: str) -> str:
    if platform not in config.PLATFORMS:
        raise ApiError(404, f"unknown platform: {platform}")
    return platform


@route("POST", r"/api/accounts/(?P<platform>[a-z]+)/connect")
def _connect(req: Request):
    return accounts_svc.begin_connect(_platform_or_400(req.params["platform"]))


@route("POST", r"/api/accounts/(?P<platform>[a-z]+)/reauth")
def _reauth(req: Request):
    return accounts_svc.reauthorize(_platform_or_400(req.params["platform"]))


@route("POST", r"/api/accounts/(?P<platform>[a-z]+)/disconnect")
def _disconnect(req: Request):
    return accounts_svc.disconnect(_platform_or_400(req.params["platform"]))


@route("POST", r"/api/accounts/(?P<platform>[a-z]+)/simulate-expiry")
def _expire(req: Request):
    if not config.DEMO_MODE:
        raise ApiError(403, "only available in demo mode")
    return accounts_svc.simulate_expiry(_platform_or_400(req.params["platform"]))


@route("GET", r"/api/credentials")
def _credentials_all(req: Request):
    with db.cursor() as conn:
        data_mode = db.get_setting(conn, "data_mode", "demo")
    return {"credentials": [credentials.status(p) for p in config.PLATFORMS],
            "redirect_base": f"http://{config.HOST}:{config.PORT}",
            "data_mode": data_mode}


@route("POST", r"/api/accounts/(?P<platform>[a-z]+)/credentials")
def _save_credentials(req: Request):
    platform = _platform_or_400(req.params["platform"])
    body = req.body or {}
    client_id = (body.get("client_id") or "").strip()
    if not client_id:
        raise ApiError(400, "Client ID is required")
    credentials.save(platform, client_id, (body.get("client_secret") or "").strip(),
                     body.get("redirect_uri"), body.get("extra"))
    credentials.set_live(platform, True)
    return credentials.status(platform)


@route("POST", r"/api/accounts/(?P<platform>[a-z]+)/credentials/clear")
def _clear_credentials(req: Request):
    platform = _platform_or_400(req.params["platform"])
    accounts_svc.disconnect(platform)
    credentials.clear(platform)
    return {"ok": True, "platform": platform}


@route("GET", r"/api/accounts/(?P<platform>[a-z]+)/diagnose")
def _diagnose(req: Request):
    return accounts_svc.diagnose(_platform_or_400(req.params["platform"]))


@route("POST", r"/api/accounts/(?P<platform>[a-z]+)/import")
def _import_videos(req: Request):
    platform = _platform_or_400(req.params["platform"])
    try:
        return ingest_svc.import_videos(platform)
    except ValueError as e:
        raise ApiError(400, str(e))


@route("POST", r"/api/accounts/instagram/import-export")
def _import_ig_export(req: Request):
    files = (req.body or {}).get("files") or []
    if not files:
        raise ApiError(400, "No files received — choose posts_1.json and/or "
                            "reels.json from your Instagram data export.")
    try:
        return ig_export_svc.import_export(files)
    except ValueError as e:
        raise ApiError(400, str(e))


@route("POST", r"/api/demo/start-fresh")
def _start_fresh(req: Request):
    return accounts_svc.start_fresh()


def _log_oauth(platform: str, ok: bool, message: str) -> None:
    import datetime
    try:
        with db.cursor() as conn:
            conn.execute(
                "INSERT INTO api_log(ts, platform, endpoint, method, ok, status, units_cost,"
                " latency_ms, message) VALUES(?,?,?,?,?,?,?,?,?)",
                (datetime.datetime.now(datetime.timezone.utc).isoformat(), platform,
                 f"/{platform}/oauth/callback", "GET", 1 if ok else 0,
                 200 if ok else 400, 0, 0, message))
    except Exception:
        pass


@route("GET", r"/api/oauth/(?P<platform>[a-z]+)/callback")
def _oauth_callback(req: Request):
    from urllib.parse import quote
    platform = _platform_or_400(req.params["platform"])
    provider_error = req.query.get("error") or req.query.get("error_description")
    code = req.query.get("code")
    state = req.query.get("state")
    if provider_error:
        _log_oauth(platform, False, f"provider error: {provider_error}")
        return Redirect(f"/#/connections?oauth_error={quote(str(provider_error)[:160])}")
    if not code or not state:
        _log_oauth(platform, False, "callback hit but missing code/state")
        return Redirect("/#/connections?oauth_error=missing_code_or_state")
    try:
        accounts_svc.complete_oauth(platform, code, state)
        _log_oauth(platform, True, "real token stored")
        return Redirect("/#/connections?oauth=ok")
    except Exception as e:  # noqa: BLE001 — surface to the UI, never a blank 500
        _log_oauth(platform, False, f"{type(e).__name__}: {e}")
        return Redirect(f"/#/connections?oauth_error={quote(str(e)[:160])}")


@route("GET", r"/api/analytics")
def _analytics(req: Request):
    return analytics_svc.get_analytics()


@route("POST", r"/api/analytics/refresh")
def _analytics_refresh(req: Request):
    return analytics_svc.refresh(force=True)


@route("POST", r"/api/refresh")
def _refresh_all(req: Request):
    analytics = analytics_svc.refresh(force=True)
    videos = videos_svc.refresh_metrics()
    return {"analytics": analytics, "videos": videos,
            "last_refreshed_at": analytics.get("last_refreshed_at")}


@route("GET", r"/api/videos")
def _videos(req: Request):
    return videos_svc.list_works(
        sort=req.query.get("sort", "date"), filt=req.query.get("filter", "all"),
        platform=req.query.get("platform", ""), fmt=req.query.get("format", "all"))


@route("GET", r"/api/videos/(?P<work_id>\d+)")
def _video_detail(req: Request):
    item = videos_svc.get_work(int(req.params["work_id"]))
    if not item:
        raise ApiError(404, "work not found")
    return item


@route("GET", r"/api/reconcile")
def _reconcile(req: Request):
    return reconcile_svc.get_reconciliation()


@route("POST", r"/api/reconcile/proposals/(?P<pid>\d+)/confirm")
def _reconcile_confirm(req: Request):
    try:
        return reconcile_svc.confirm_proposal(int(req.params["pid"]))
    except ValueError as e:
        raise ApiError(400, str(e))


@route("POST", r"/api/reconcile/proposals/(?P<pid>\d+)/reject")
def _reconcile_reject(req: Request):
    return reconcile_svc.reject_proposal(int(req.params["pid"]))


@route("POST", r"/api/reconcile/candidates/(?P<cid>\d+)/create-work")
def _reconcile_create(req: Request):
    try:
        return reconcile_svc.create_work_from_candidate(int(req.params["cid"]))
    except ValueError as e:
        raise ApiError(400, str(e))


@route("POST", r"/api/reconcile/candidates/(?P<cid>\d+)/dismiss")
def _reconcile_dismiss(req: Request):
    return reconcile_svc.dismiss_candidate(int(req.params["cid"]))


@route("GET", r"/api/activity")
def _activity(req: Request):
    limit = int(req.query.get("limit", "60") or "60")
    return activity_svc.list_activity(limit=limit, platform=req.query.get("platform"))


@route("GET", r"/api/rate-limits")
def _rate_limits(req: Request):
    return activity_svc.rate_limits()


@route("POST", r"/api/demo/reset")
def _demo_reset(req: Request):
    if not config.DEMO_MODE:
        raise ApiError(403, "only available in demo mode")
    return accounts_svc.reset_demo()


@route("POST", r"/api/demo/seed")
def _demo_seed(req: Request):
    if not config.DEMO_MODE:
        raise ApiError(403, "only available in demo mode")
    seed_if_empty(force=True)
    return {"seeded": True}


# ---------------------------------------------------------------------------
# Bootstrap / seeding
# ---------------------------------------------------------------------------
def seed_if_empty(force: bool = False) -> None:
    with db.cursor() as conn:
        mode = db.get_setting(conn, "data_mode")
        count = conn.execute("SELECT COUNT(*) c FROM account").fetchone()["c"]
        work_count = conn.execute("SELECT COUNT(*) c FROM work").fetchone()["c"]
    # never auto-repopulate demo data once the user has switched to live data
    if not force and mode == "live":
        return
    if force:
        with db.cursor() as conn:
            db.set_setting(conn, "data_mode", "demo")
    if count == 0 and work_count == 0:
        with db.cursor() as conn:
            demo_data.seed(conn)


def bootstrap() -> None:
    db.init_db()
    if config.DEMO_MODE:
        seed_if_empty()


# ---------------------------------------------------------------------------
# HTTP plumbing
# ---------------------------------------------------------------------------
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")


class Handler(BaseHTTPRequestHandler):
    server_version = "SocialBond/" + config.VERSION
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # quieter console
        pass

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    # -- core ---------------------------------------------------------------
    def _dispatch(self, method: str):
        parsed = urlparse(self.path)
        path = parsed.path
        if path.startswith("/api/"):
            return self._handle_api(method, path, parsed.query)
        if method == "GET":
            return self._serve_static(path)
        self._send_json(405, {"error": "method not allowed"})

    def _handle_api(self, method: str, path: str, raw_query: str):
        for rmethod, pattern, fn in ROUTES:
            if rmethod != method:
                continue
            m = pattern.match(path)
            if not m:
                continue
            try:
                req = Request(method=method, path=path, params=m.groupdict(),
                              query=_flatten_query(raw_query), body=self._read_body())
                result = fn(req)
            except ApiError as e:
                return self._send_json(e.status, {"error": e.message})
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                return self._send_json(500, {"error": f"{type(e).__name__}: {e}"})
            if isinstance(result, Redirect):
                return self._send_redirect(result)
            if isinstance(result, tuple):
                status, payload = result
                return self._send_json(status, payload)
            return self._send_json(200, result)
        self._send_json(404, {"error": "not found"})

    def _read_body(self) -> dict:
        length = int(self.headers.get("Content-Length", 0) or 0)
        if not length:
            return {}
        raw = self.rfile.read(length)
        ctype = self.headers.get("Content-Type", "")
        if "application/json" in ctype and raw:
            try:
                return json.loads(raw.decode("utf-8"))
            except json.JSONDecodeError:
                raise ApiError(400, "invalid JSON body")
        return {}

    def _serve_static(self, path: str):
        rel = path.lstrip("/") or "index.html"
        target = (config.WEB_DIR / rel).resolve()
        try:
            target.relative_to(config.WEB_DIR.resolve())
        except ValueError:
            return self._send_json(403, {"error": "forbidden"})
        if not target.is_file():
            target = config.WEB_DIR / "index.html"  # SPA fallback
        if not target.is_file():
            return self._send_json(404, {"error": "not found"})
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        data = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        # Never cache: assets load instantly from localhost, and stale cached JS
        # after an app update is worse than a re-fetch.
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.end_headers()
        self.wfile.write(data)

    def _send_json(self, status: int, payload):
        data = json.dumps(payload, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_redirect(self, redirect: Redirect):
        self.send_response(redirect.status)
        self.send_header("Location", redirect.location)
        self.send_header("Content-Length", "0")
        self.end_headers()


def _flatten_query(raw_query: str) -> dict:
    return {k: v[0] for k, v in parse_qs(raw_query).items()}


class _ExclusiveServer(ThreadingHTTPServer):
    # On Windows, SO_REUSEADDR lets a SECOND instance bind the same port and
    # the two then split requests unpredictably — after an update, the browser
    # may keep hitting the old exe's stale UI. Bind exclusively and fail loudly.
    allow_reuse_address = os.name != "nt"


def run() -> None:
    bootstrap()
    mode = "DEMO" if config.DEMO_MODE else "LIVE"
    url = f"http://{config.HOST}:{config.PORT}"
    try:
        httpd = _ExclusiveServer((config.HOST, config.PORT), Handler)
    except OSError:
        print(f"\n  SocialBond is already running — port {config.PORT} is in use.")
        print(f"  Close the other SocialBond window first (or just use {url}).")
        if config.FROZEN:
            input("  Press Enter to close this window.")
        return
    print(f"\n  SocialBond v{config.VERSION}  [{mode} mode]")
    print(f"  Dashboard:  {url}")
    print(f"  Data dir:   {config.DATA_DIR}")
    print("  Press Ctrl+C to stop.\n", flush=True)
    # Open the browser automatically when launched as the packaged exe.
    if config.FROZEN or os.environ.get("SOCIALBOND_OPEN_BROWSER"):
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n  Shutting down.")
        httpd.shutdown()


if __name__ == "__main__":
    run()
