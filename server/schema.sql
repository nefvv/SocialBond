-- SocialBond schema. Core entities follow §3 of the spec (Work, PlatformPost,
-- Metrics, Account); the rest support trends, observability, OAuth and back-fill.

PRAGMA foreign_keys = ON;

-- A connected platform account (§3 Account). Tokens are stored encrypted.
CREATE TABLE IF NOT EXISTS account (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    platform          TEXT NOT NULL UNIQUE,           -- tiktok | instagram | youtube
    display_name      TEXT,
    handle            TEXT,
    status            TEXT NOT NULL DEFAULT 'disconnected', -- connected|expired|disconnected
    oauth_tokens      TEXT,                            -- encrypted JSON {access,refresh,...}
    token_expires_at  TEXT,
    connected_at      TEXT,
    last_refreshed_at TEXT
);

-- The canonical work — the heart of missing-detection (§3).
CREATE TABLE IF NOT EXISTS work (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    canonical_title  TEXT NOT NULL,
    description      TEXT,
    duration_seconds INTEGER,
    accent           TEXT,                             -- thumbnail accent colour (demo)
    created_at       TEXT NOT NULL
);

-- One row per (work, platform) the work was actually posted to (§3 PlatformPost).
-- A work with no row for a platform == "missing on that platform" (FR-10/11).
CREATE TABLE IF NOT EXISTS platform_post (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    work_id          INTEGER NOT NULL REFERENCES work(id) ON DELETE CASCADE,
    platform         TEXT NOT NULL,
    platform_post_id TEXT NOT NULL,
    platform_url     TEXT,
    title            TEXT,
    caption          TEXT,
    published_at     TEXT,
    UNIQUE (platform, platform_post_id)
);

-- Latest metrics snapshot per platform post (§3 Metrics). NULL == metric not
-- available for this platform/account type (FR-9) — never shown as a zero.
CREATE TABLE IF NOT EXISTS metrics (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    platform_post_id INTEGER NOT NULL UNIQUE REFERENCES platform_post(id) ON DELETE CASCADE,
    views            INTEGER,
    likes            INTEGER,
    shares           INTEGER,
    comments         INTEGER,
    fetched_at       TEXT NOT NULL
);

-- Daily history per platform post, used for the small trend sparklines (UI-16).
CREATE TABLE IF NOT EXISTS metric_history (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    platform_post_id INTEGER NOT NULL REFERENCES platform_post(id) ON DELETE CASCADE,
    snapshot_date    TEXT NOT NULL,
    views            INTEGER,
    likes            INTEGER,
    shares           INTEGER,
    comments         INTEGER,
    UNIQUE (platform_post_id, snapshot_date)
);

-- Daily per-account history for the Overview hero sparklines.
CREATE TABLE IF NOT EXISTS account_snapshot (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id    INTEGER NOT NULL REFERENCES account(id) ON DELETE CASCADE,
    snapshot_date TEXT NOT NULL,
    followers     INTEGER,
    total_likes   INTEGER,
    total_views   INTEGER,
    video_count   INTEGER,
    UNIQUE (account_id, snapshot_date)
);

-- Every platform API call and its outcome (NFR-4: observability).
CREATE TABLE IF NOT EXISTS api_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT NOT NULL,
    platform    TEXT NOT NULL,
    endpoint    TEXT NOT NULL,
    method      TEXT,
    ok          INTEGER NOT NULL,                      -- 1 success, 0 failure
    status      INTEGER,
    units_cost  INTEGER DEFAULT 0,                     -- quota units / call weight
    latency_ms  INTEGER,
    message     TEXT
);

-- Short-lived OAuth state + PKCE verifier for the real authorization flow.
CREATE TABLE IF NOT EXISTS oauth_state (
    state         TEXT PRIMARY KEY,
    platform      TEXT NOT NULL,
    code_verifier TEXT,
    created_at    TEXT NOT NULL
);

-- A pre-existing platform video discovered during one-time back-fill (FR-12).
CREATE TABLE IF NOT EXISTS recon_candidate (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    platform         TEXT NOT NULL,
    platform_post_id TEXT NOT NULL,
    platform_url     TEXT,
    title            TEXT,
    caption          TEXT,
    duration_seconds INTEGER,
    published_at     TEXT,
    accent           TEXT,
    status           TEXT NOT NULL DEFAULT 'pending',  -- pending|confirmed|rejected
    UNIQUE (platform, platform_post_id)
);

-- A proposed match between two candidates, scored by the fuzzy matcher (§4).
CREATE TABLE IF NOT EXISTS recon_proposal (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    group_key         TEXT NOT NULL,                   -- groups candidates of one proposed work
    band              TEXT NOT NULL,                   -- high|mid|low
    score             REAL NOT NULL,
    title_score       REAL,
    duration_score    REAL,
    date_score        REAL,
    fingerprint_score REAL,
    status            TEXT NOT NULL DEFAULT 'pending'   -- pending|confirmed|rejected
);

CREATE TABLE IF NOT EXISTS recon_proposal_member (
    proposal_id  INTEGER NOT NULL REFERENCES recon_proposal(id) ON DELETE CASCADE,
    candidate_id INTEGER NOT NULL REFERENCES recon_candidate(id) ON DELETE CASCADE,
    PRIMARY KEY (proposal_id, candidate_id)
);

CREATE TABLE IF NOT EXISTS setting (
    key   TEXT PRIMARY KEY,
    value TEXT
);

-- Developer-app OAuth credentials the user pastes in to connect a real account.
-- client_secret is encrypted at rest (same scheme as tokens). `live=1` switches
-- that platform from synthesised demo data to the real API.
CREATE TABLE IF NOT EXISTS platform_app (
    platform      TEXT PRIMARY KEY,           -- tiktok | instagram | youtube
    client_id     TEXT,
    client_secret TEXT,                        -- encrypted
    redirect_uri  TEXT,
    extra         TEXT,                        -- encrypted JSON, platform-specific
    live          INTEGER NOT NULL DEFAULT 0,
    updated_at    TEXT
);

CREATE INDEX IF NOT EXISTS idx_post_work ON platform_post(work_id);
CREATE INDEX IF NOT EXISTS idx_hist_post ON metric_history(platform_post_id);
CREATE INDEX IF NOT EXISTS idx_snap_acct ON account_snapshot(account_id);
CREATE INDEX IF NOT EXISTS idx_log_ts ON api_log(ts);
