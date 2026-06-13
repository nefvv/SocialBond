"""Fuzzy matching for one-time back-fill reconciliation (§4).

Used ONLY when ingesting videos that existed before the tool — never in
day-to-day use, where missing-detection is exact from canonical records (FR-11).

Title similarity alone is too weak, so we combine independent signals into a
confidence score and bucket the result:
    high -> auto-suggest a match (the user still confirms)
    mid  -> "possible match" for manual review
    low  -> treat as distinct (no proposal)
The user always confirms; nothing is ever merged silently (§4).
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from difflib import SequenceMatcher

# Signal weights. Title carries the most signal; duration is a strong
# corroborator; date proximity is a weak prior. A perceptual/audio fingerprint
# (§4.4) is the strongest when present — here it is an optional input slot.
WEIGHTS = {"title": 0.50, "duration": 0.25, "date": 0.15, "fingerprint": 0.10}

HIGH_BAND = 0.78
MID_BAND = 0.55

_EMOJI = re.compile(
    "[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF✀-➿]",
    flags=re.UNICODE,
)
_HASHTAG = re.compile(r"[#@]\w+")
_PUNCT = re.compile(r"[^\w\s]")
_WS = re.compile(r"\s+")


def normalize_title(text: str) -> str:
    """Lowercase, strip emojis/hashtags/punctuation, collapse whitespace (§4.1)."""
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text).lower()
    text = _HASHTAG.sub(" ", text)
    text = _EMOJI.sub(" ", text)
    text = _PUNCT.sub(" ", text)
    return _WS.sub(" ", text).strip()


def _ratio(a: str, b: str) -> float:
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def token_set_ratio(a: str, b: str) -> float:
    """Order-independent token-set ratio in [0,1] (RapidFuzz-style, §4.1).

    Split both strings into token sets; compare the shared tokens against each
    side's full token string and take the best ratio. Robust to reordering and
    minor additions/removals.
    """
    ta, tb = set(normalize_title(a).split()), set(normalize_title(b).split())
    if not ta and not tb:
        return 1.0
    if not ta or not tb:
        return 0.0
    inter = sorted(ta & tb)
    rest_a = sorted(ta - tb)
    rest_b = sorted(tb - ta)
    s_inter = " ".join(inter)
    s_a = " ".join(inter + rest_a)
    s_b = " ".join(inter + rest_b)
    return max(_ratio(s_inter, s_a), _ratio(s_inter, s_b), _ratio(s_a, s_b))


def duration_score(a: int | None, b: int | None) -> float:
    """1.0 within ±2s, decaying to 0 by ~15s difference (§4.2)."""
    if a is None or b is None:
        return 0.0
    diff = abs(a - b)
    if diff <= 2:
        return 1.0
    if diff >= 15:
        return 0.0
    return 1.0 - (diff - 2) / 13.0


def _parse(dt: str | None) -> datetime | None:
    if not dt:
        return None
    try:
        return datetime.fromisoformat(dt.replace("Z", "+00:00"))
    except ValueError:
        return None


def date_score(a: str | None, b: str | None) -> float:
    """1.0 same day, decaying over ~10 days; cross-posts land close (§4.3)."""
    da, db = _parse(a), _parse(b)
    if not da or not db:
        return 0.0
    days = abs((da - db).total_seconds()) / 86400.0
    if days <= 1:
        return 1.0
    if days >= 10:
        return 0.0
    return 1.0 - (days - 1) / 9.0


def score_pair(a: dict, b: dict) -> dict:
    """Score two candidate videos. Returns component scores + weighted total.

    `fingerprint` (perceptual/audio hash similarity, §4.4) is used when both
    candidates carry one; otherwise its weight is redistributed across the
    available signals so a missing fingerprint never penalises a true match.
    """
    title = token_set_ratio(a.get("title", ""), b.get("title", ""))
    dur = duration_score(a.get("duration_seconds"), b.get("duration_seconds"))
    date = date_score(a.get("published_at"), b.get("published_at"))

    weights = dict(WEIGHTS)
    fp = None
    if a.get("fingerprint") and b.get("fingerprint"):
        fp = _ratio(a["fingerprint"], b["fingerprint"])
    else:
        # redistribute the fingerprint weight across the other signals
        extra = weights.pop("fingerprint")
        total = sum(weights.values())
        for k in weights:
            weights[k] += extra * weights[k] / total

    total = title * weights["title"] + dur * weights["duration"] + date * weights["date"]
    if fp is not None:
        total += fp * weights["fingerprint"]

    return {
        "score": round(total, 4),
        "title_score": round(title, 4),
        "duration_score": round(dur, 4),
        "date_score": round(date, 4),
        "fingerprint_score": round(fp, 4) if fp is not None else None,
        "band": band(total),
    }


def band(score: float) -> str:
    if score >= HIGH_BAND:
        return "high"
    if score >= MID_BAND:
        return "mid"
    return "low"


class _UnionFind:
    def __init__(self, items):
        self.parent = {i: i for i in items}

    def find(self, x):
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def cluster_candidates(candidates: list[dict]) -> list[dict]:
    """Cluster candidates into proposed works and score each cluster.

    Only pairs scoring at/above the mid band and on *different* platforms are
    linked (you cannot cross-post a work to the same platform twice as one work).
    Returns one proposal dict per multi-candidate cluster, with member ids, the
    aggregate band, and the component scores from the weakest pairing (so the
    band is conservative).
    """
    by_id = {c["id"]: c for c in candidates}
    uf = _UnionFind(by_id.keys())
    pair_scores: dict[tuple, dict] = {}

    ids = list(by_id)
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            a, b = by_id[ids[i]], by_id[ids[j]]
            if a["platform"] == b["platform"]:
                continue
            res = score_pair(a, b)
            if res["score"] >= MID_BAND:
                uf.union(ids[i], ids[j])
                pair_scores[(ids[i], ids[j])] = res

    groups: dict[int, list[int]] = {}
    for cid in ids:
        groups.setdefault(uf.find(cid), []).append(cid)

    proposals = []
    for members in groups.values():
        if len(members) < 2:
            continue
        member_set = set(members)
        relevant = [
            res for (x, y), res in pair_scores.items()
            if x in member_set and y in member_set
        ]
        if not relevant:
            continue
        weakest = min(relevant, key=lambda r: r["score"])
        proposals.append({
            "member_ids": sorted(members),
            "score": weakest["score"],
            "title_score": weakest["title_score"],
            "duration_score": weakest["duration_score"],
            "date_score": weakest["date_score"],
            "fingerprint_score": weakest["fingerprint_score"],
            "band": band(weakest["score"]),
        })
    return proposals
