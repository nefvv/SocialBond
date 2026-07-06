# SocialBond

A self-hosted, single-creator dashboard that brings your **TikTok, Instagram,
and YouTube** videos into one calm view: combined analytics, per-video metrics,
and a **present/missing matrix** that shows, at a glance, which videos you posted
to one platform but never cross-posted to the others.

The core product is **read-only** (per the specification). Publishing is an
optional later extension and is intentionally out of scope.

<p align="center"><em>Overview · Videos matrix · Reconciliation · Activity — light & dark.</em></p>

---

## Quick start

```bash
cd SocialBond
python3 run.py
```

Then open **http://127.0.0.1:8765**.

That's it — **no dependencies, no build step, no credentials.** It runs on the
Python 3 standard library alone (3.10+). On first launch it seeds a realistic
demo creator so every screen is populated immediately.

> **Why no React/Node?** The spec's suggested stack (§UI-24) is explicitly
> non-binding — "the point is a maintainable, consistent design system rather
> than any specific library." This build is delivered as a zero-dependency
> Python backend + a zero-build vanilla ES-module frontend so a single-user,
> self-hosted tool stays trivial to run and has no toolchain to maintain. The
> frontend is still component-driven (a small `h()` hyperscript, design tokens,
> reusable components) — just without a bundler.

---

## Run it as a standalone app (Windows `.exe`)

For a double-click experience with **no Python required on the machine**, there's
a single packaged executable:

```
dist/SocialBond.exe
```

Double-click it. A small console window shows the URL, your browser opens to the
dashboard automatically, and your data is stored at
`%LOCALAPPDATA%\SocialBond` (the SQLite DB + encrypted token key). To stop the
app, close that console window (or press Ctrl+C in it). It's a normal local
server — only your machine can reach it.

**Rebuild it yourself** (after changing the code) with Python 3.10+ installed:

```
build_exe.bat
```

That bundles `run.py`, the `web/` assets, and the schema into a fresh
`dist/SocialBond.exe` via PyInstaller. The packaging is dependency-free apart
from the build tool, so the exe is small (~9 MB) and reliable.

---

## What you can do in demo mode

Everything is live and interactive against a local SQLite database:

- **Overview** — combined followers / views / likes across platforms, each with
  a per-platform breakdown and a 14-day trend sparkline; per-account cards;
  highlights; recent uploads.
- **Videos** — the signature present/missing matrix. Sort (recent / top views /
  A–Z), filter (all / missing ≥1 / on all 3), hover a present cell for its
  metrics, click it to open the live post, or open a video for a full per-platform
  breakdown with trends.
- **Connections** — connect / re-authorize / disconnect each platform, run the
  one-time **back-fill reconciliation** (confirm fuzzy-matched videos into
  canonical works), toggle light/dark, and demo utilities.
- **Activity** — every platform API call, quota usage per platform, and errors.

**Try the edge-case states** (all reachable from the UI):

| State | How to trigger |
|---|---|
| Re-auth required (UI-20) | Connections → **Expire** on a connected platform |
| Partial totals (UI-21) | Connections → **Disconnect** a platform; totals show "1 of 3" |
| Empty first-run (UI-19) | Connections → Demo utilities → **Reset to first-run** |
| Restore demo data | Connections → Demo utilities → **Load demo data** |

---

## Going live (real platform APIs)

**The easy way (recommended, works with the .exe):** open **Connections** in the
app → **Start fresh — clear demo data** → on a platform expand **Set up real API
access**, paste the Client ID/Secret from that platform's developer portal, then
**Connect** and **Import my videos**. Credentials are stored encrypted; each
platform switches to live independently. Step-by-step per platform (TikTok,
YouTube, Instagram) is in **[CONNECTING_ACCOUNTS.md](CONNECTING_ACCOUNTS.md)**.

**The headless way (servers/automation):** set `SOCIALBOND_DEMO=0` and provide
OAuth credentials per platform via environment variables, then run as usual. The
same client layer powers both (see [server/platforms/real.py](server/platforms/real.py)).

```bash
export SOCIALBOND_DEMO=0

# YouTube / Google
export YOUTUBE_CLIENT_ID=...        YOUTUBE_CLIENT_SECRET=...
# Instagram (Instagram API with Instagram Login — Professional account, no FB Page)
export INSTAGRAM_CLIENT_ID=...      INSTAGRAM_CLIENT_SECRET=...
# TikTok (requires an approved app for read access)
export TIKTOK_CLIENT_ID=...         TIKTOK_CLIENT_SECRET=...

python3 run.py
```

Each platform's redirect URI defaults to
`http://127.0.0.1:8765/api/oauth/<platform>/callback` (override with
`<PLATFORM>_REDIRECT_URI`).

### All environment variables

| Variable | Default | Purpose |
|---|---|---|
| `SOCIALBOND_DEMO` | `1` | `0` to use real APIs |
| `SOCIALBOND_HOST` / `SOCIALBOND_PORT` | `127.0.0.1` / `8765` | Bind address |
| `SOCIALBOND_SECRET` | auto-generated → `data/.secret` | Master key for token encryption |
| `SOCIALBOND_CACHE_TTL_SECONDS` | `3600` | Analytics cache TTL (1–6 h band) |
| `SOCIALBOND_DATA_DIR` | `./data` | DB + secret location |
| `<PLATFORM>_CLIENT_ID/SECRET/REDIRECT_URI` | — | OAuth credentials (live mode) |

---

## Architecture

```
run.py                     # launcher (python3 run.py)
server/
  app.py                   # HTTP server, router, static serving, bootstrap
  config.py                # env-driven config + platform metadata
  crypto.py                # token encryption at rest (stdlib AEAD)
  db.py / schema.sql       # SQLite access + schema (the §3 data model)
  ratelimit.py             # per-platform quota tracker (NFR-1)
  matching.py              # fuzzy matcher for back-fill (§4)
  platforms/
    base.py                # PlatformClient — the single call choke point
    demo.py                # synthesises data + simulates OAuth (default)
    real.py                # live YouTube / Instagram / TikTok clients
    demo_data.py           # first-run seed
  services/                # accounts, analytics, videos, reconcile, activity
web/
  index.html
  css/  tokens.css, app.css      # design tokens + components (light/dark)
  js/   dom, api, store, router, theme, components, sparkline, ui, icons
        pages/ overview, videos, connections, activity
```

**Data model** (`schema.sql`, mirrors spec §3): a canonical **`work`** has zero
or more **`platform_post`** rows; a work with no post for a platform *is* "missing
there" (exact, never title-matched at read time). **`metrics`** holds the latest
per-post numbers, with daily **`metric_history`** for sparklines.

**Cross-cutting requirements** are centralized: every platform call (real *or*
demo) flows through `PlatformClient._logged`, which reserves rate-limit quota
(NFR-1) and writes to the `api_log` (NFR-4). One platform's failure is caught and
surfaced without breaking the others (NFR-2).

### Security notes

- OAuth tokens are **encrypted at rest** (NFR-3). The standard library ships no
  AES, and this project is dependency-free, so `crypto.py` builds an authenticated
  cipher from stdlib primitives: HKDF-SHA256 key derivation + an HMAC-SHA256
  keystream (CTR) + Encrypt-then-MAC. Swap in AES-GCM if you later add the
  `cryptography` package — callers don't change.
- The master key comes from `SOCIALBOND_SECRET`, else a random key persisted to
  `data/.secret` (mode `0600`). Secrets never reach the client.
- The server binds to `127.0.0.1` by default.

---

## Requirements coverage

| Area | Where |
|---|---|
| OAuth connect / refresh / status / graceful degradation (FR-1–4) | `services/accounts.py`, `platforms/*` |
| Per-account + combined analytics, breakdown, caching (FR-5–7) | `services/analytics.py`, Overview |
| Per-video combined metrics, honest gaps as "—" (FR-8–9) | `services/videos.py`, detail drawer |
| Present/missing detection from canonical records (FR-10–11) | `services/videos.py`, the matrix |
| Back-fill reconciliation with user confirmation (FR-12) | `services/reconcile.py`, Connections |
| Fuzzy matching: title/duration/date, confidence bands (§4) | `matching.py` |
| Rate-limit aware / resilient / secure / observable / honest (NFR-1–5) | `ratelimit.py`, `base.py`, `crypto.py`, Activity |
| Modern UI, light/dark, matrix, all states, responsive, a11y (§5) | `web/` |

**Optional publishing (§7):** intentionally not built — the data model already
supports it (a `work` can gain a `platform_post` on any platform), so it can be
added later without rework.

## Limitations (per spec §9)

- Read-only by design; publishing is the optional extension and is out of scope.
- Live Instagram access needs a Professional (Business/Creator) account and a
  Meta app with Instagram Login (no Facebook Page and no review for your own
  data); TikTok and Instagram both require an https redirect — the bundled
  bridge page (`tools/oauth-bridge.html`) serves both.
- Some metrics (e.g. shares on Instagram/YouTube) aren't exposed uniformly and
  show as "—", never a fabricated zero.
