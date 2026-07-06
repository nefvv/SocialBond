"""Import videos from Instagram's official data export — no API needed.

Instagram app/web → Accounts Center → "Download your information" → JSON gives
an archive containing `your_instagram_activity/media/posts_1.json` (and
`reels.json`). The user picks those JSON files in the Connections page and this
service turns each video into a Work + PlatformPost, exactly like the live
importer.

Duplicate safety works in both directions through the same
`ingest.find_existing_post` matcher (publish time + title): an export import
skips posts a previous API import already added, and a later API import
"claims" export rows in place rather than doubling them (ingest.upsert_videos).

Honest limitations of the export (NFR-5): it carries no like/view counts, no
permalink and no media id — those stay empty ("—" in the UI) until an API
import fills them in.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from . import ingest

# Keys under which Meta's export nests post lists (varies by file/era).
_ENTRY_KEYS = ("ig_reels_media", "ig_other_media", "ig_archived_post_media")
_VIDEO_EXTS = (".mp4", ".mov", ".m4v", ".webm")


def _fix_mojibake(s):
    """Meta's JSON exports encode non-ASCII text as UTF-8 bytes read back as
    latin-1 ("â\x80\x99" instead of "'"). Reverse it when possible."""
    if not isinstance(s, str) or not s:
        return s
    try:
        return s.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return s


def _entries(data) -> list:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        out = []
        for key in _ENTRY_KEYS:
            val = data.get(key)
            if isinstance(val, list):
                out.extend(val)
        return out
    return []


def _is_video(medium: dict) -> bool:
    uri = (medium.get("uri") or "").lower()
    if uri.endswith(_VIDEO_EXTS):
        return True
    meta = medium.get("media_metadata") or {}
    return "video_metadata" in meta


def _videos_from(data) -> list[dict]:
    out = []
    for entry in _entries(data):
        if not isinstance(entry, dict):
            continue
        media = entry.get("media") or []
        vids = [m for m in media if isinstance(m, dict) and _is_video(m)]
        if not vids:
            continue  # photo-only post (or unrecognised entry)
        first = vids[0]
        ts = entry.get("creation_timestamp") or first.get("creation_timestamp")
        try:
            ts = int(ts)
        except (TypeError, ValueError):
            continue
        caption = _fix_mojibake(entry.get("title")) or _fix_mojibake(first.get("title")) or ""
        caption = caption.strip()
        title = (caption.splitlines()[0].strip() if caption else "")[:120] or "Untitled"
        out.append({
            "platform_post_id": f"{ingest.EXPORT_ID_PREFIX}{ts}",
            "platform_url": None,        # the export carries no permalink
            "title": title,
            "caption": caption or None,
            "published_at": datetime.fromtimestamp(ts, tz=timezone.utc).isoformat(),
            "duration_seconds": None,
            "views": None, "likes": None, "comments": None, "shares": None,
        })
    return out


def import_export(files: list[dict]) -> dict:
    """`files` is [{name, text}] — the raw JSON file contents from the browser.

    Returns {imported, skipped, updated, total, files_unreadable}.
    """
    videos, unreadable = [], []
    for f in files or []:
        name = (f or {}).get("name") or "file"
        try:
            data = json.loads((f or {}).get("text") or "")
        except (json.JSONDecodeError, TypeError):
            unreadable.append(name)
            continue
        videos.extend(_videos_from(data))
    if not videos and unreadable and len(unreadable) == len(files):
        raise ValueError("none of the selected files could be read as JSON — "
                         "pick posts_1.json / reels.json from the export")

    # a reel can appear in both posts_1.json and reels.json — keep one
    seen, unique = set(), []
    for v in sorted(videos, key=lambda v: v["published_at"]):
        if v["platform_post_id"] in seen:
            continue
        seen.add(v["platform_post_id"])
        unique.append(v)

    result = ingest.upsert_videos("instagram", unique, from_export=True)
    result["files_unreadable"] = unreadable
    return result
