# Connecting your real accounts

SocialBond ships in **demo mode** (synthesised data). To use your own accounts you
create a small "developer app" on each platform, paste its credentials into the
app, and authorize. This is the unavoidable part — it's how the platforms gate
API access — but the app walks you through it.

## The flow (same for every platform)

1. Open **SocialBond.exe** → go to **Connections**.
2. Click **“Start fresh — clear demo data”** (top card). This removes the demo
   creator so your real data isn't mixed in. *(You can reload demo data later
   from Settings → Demo utilities.)*
3. On the platform's card, expand **“Set up real API access”**.
4. **Copy the Redirect URL** shown there — you'll paste it into the developer
   portal. It must match **exactly**.
5. Create the developer app (steps per platform below), then paste the
   **Client ID/Key** and **Client Secret** back into SocialBond → **Save**.
6. Click **“Connect (real)”** → approve in the browser → you're redirected back.
7. Click **“Import my videos”** to pull your catalogue into the dashboard.

> Keep SocialBond.exe **running** while you click Connect — the platform redirects
> back to it at `http://127.0.0.1:8765`.

---

## TikTok

⚠️ **TikTok does not allow `localhost` redirect URIs** (Google does; TikTok
doesn't — and neither does Instagram). You need a public **https** URL on a
domain you control that *forwards* the sign-in back to the app. We do this with
a tiny "bridge" page — **the same hosted page serves both TikTok and Instagram**
(it reads the platform from the OAuth `state` parameter).

### Step A — host the bridge page (one time)

1. Take the file **[tools/oauth-bridge.html](tools/oauth-bridge.html)**
   and upload it to your own website over **https**, e.g. at
   `https://yourdomain.com/sb-callback.html` (any path is fine).
   *(If you run SocialBond on a non-default port, edit the `PORT` value near the
   bottom of the file first. Default is 8765.)*
2. Note the final public URL — that's your **redirect URL** for TikTok *and*
   Instagram.

### Step B — create the TikTok app

1. Go to **https://developers.tiktok.com/** and log in. Register as a developer
   if prompted.
2. **Manage apps → Create an app** (e.g. "My SocialBond").
3. Add the **Login Kit** product.
4. Under **Scopes**, add: `user.info.basic`, `user.info.stats`, `video.list`.
5. Under **Login Kit → Redirect URI**, paste your **bridge URL** from Step A
   (e.g. `https://yourdomain.com/sb-callback.html`). Save.
6. Copy the app's **Client Key** and **Client Secret**.
7. **Sandbox / Target users:** while the app is unaudited, add **yourself** as a
   target user so you can authorize and read your own data. *(Reading your own
   videos works in sandbox; public posting is a separate audited capability
   SocialBond doesn't use.)*

### Step C — connect in SocialBond

1. **Connections → TikTok → Set up real API access.**
2. In the **Redirect URI** field, replace the localhost default with your
   **bridge URL** (it must match TikTok exactly).
3. Paste the **Client Key** and **Client Secret** → **Save & enable live**.
4. Make sure **SocialBond.exe is running**, then click **Connect (real)**.
   TikTok sends you to your bridge page, which bounces you back into the app.
5. Click **Import my videos**.

**If `video.list` returns nothing:** confirm the scope is approved and you're a
sandbox target user. **If TikTok rejects the redirect:** the URL in TikTok and in
SocialBond must be byte-for-byte identical, and your site must be https.

---

## YouTube  (easiest — good second step)

**Redirect URL to register:** `http://127.0.0.1:8765/api/oauth/youtube/callback`

1. Go to **https://console.cloud.google.com/** → create a **new project**.
2. **APIs & Services → Library →** enable **“YouTube Data API v3”**.
3. **APIs & Services → OAuth consent screen:** choose **External**, fill the
   basics, and under **Test users** add your own Google address. (Staying in
   "Testing" is fine for personal use.)
4. **APIs & Services → Credentials → Create credentials → OAuth client ID →**
   type **Web application**. Under **Authorized redirect URIs** add the redirect
   URL above. Create.
5. Copy the **Client ID** and **Client Secret** into SocialBond → **Save &
   enable live → Connect (real) → Import my videos**.

---

## Instagram

Uses the **“Instagram API with Instagram Login”** — you log in with Instagram
directly. **No Facebook Page link and no app review** are needed to read your
own account. Two things are still required:

- Your Instagram account must be a **Professional** account (Business or
  Creator) — free to switch: IG app → Settings → Account type.
- The redirect URL must be **https**, so Instagram reuses the **same bridge
  page URL** you already host for TikTok (Step A above).

1. Go to **https://developers.facebook.com/apps/ → Create app**. When asked for
   a use case, pick **“Instagram”** (this creates the app with Instagram API
   with Instagram Login).
2. In the app: **Instagram → API setup with Instagram business login**. Note the
   **Instagram App ID** and **Instagram App Secret** shown there (these are what
   SocialBond needs — *not* the Meta app ID on the dashboard).
3. Under **Business login settings → OAuth redirect URIs**, add your **bridge
   URL** (e.g. `https://yourdomain.com/sb-callback.html`). Save.
4. While the app is in development mode, add your Instagram account as an
   **Instagram Tester**: App roles → Roles → Add people → Instagram Tester,
   then accept the invite in the Instagram app (Settings → Website permissions
   → Apps and websites → Tester invites).
5. In SocialBond: **Connections → Instagram → Set up real API access** → set the
   **Redirect URI** field to your bridge URL → paste the **Instagram App ID**
   and **App Secret** → **Save & enable live**.
6. **Connect (real)** → approve in the browser → **Import my videos**.

### Instagram without the API — import your data export

If you'd rather skip the Meta developer setup entirely, you can fill the matrix
from Instagram's official data download instead:

1. Instagram app or web → **Accounts Center → Your information and permissions
   → Download your information** → *Some of your information* → pick
   **Posts** (and Reels if listed) → format **JSON** → request the download.
2. When the archive arrives (usually within minutes for posts only), unzip it
   and find `your_instagram_activity/media/posts_1.json` (and `reels.json` if
   you have reels).
3. In SocialBond: **Connections → Instagram → Import data export…** → select
   those JSON file(s).

What you get: every video appears in the matrix and counts for present/missing
detection. What you don't get: like/view counts and links to the posts (the
export doesn't contain them — they show as "—").

**Mixing both is safe, in either order.** Videos are matched by their publish
time, so an export import never re-adds videos the API already imported, and a
later API import upgrades export-imported rows in place (adding the real link
and metrics) instead of duplicating them. Re-importing the same export file is
also harmless.

---

## Troubleshooting

- **“redirect_uri mismatch” / invalid redirect:** the value in the portal must be
  byte-for-byte the one SocialBond shows (scheme `http`, host `127.0.0.1`, port
  `8765`, path, no trailing slash). Use the **Copy** button.
- **Nothing imports:** make sure the read scope (`video.list` / YouTube Data API /
  Instagram media) is enabled and you're a test/sandbox user on the app.
- **Token expired:** Connections shows “Re-auth required” with a one-click
  re-authorize.
- **Want the demo back:** Settings → Demo utilities → **Load demo data**.
- Your data and tokens live encrypted at `%LOCALAPPDATA%\SocialBond`. Deleting
  that folder resets everything.
