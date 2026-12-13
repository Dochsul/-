"""Trend Intelligence from legal data only.

Sources:
1. The owner's own YouTube Studio export (Advanced mode -> Export -> CSV "Table data.csv"): no keys, no scraping.
2. Public statistics through the official YouTube Data API v3 with the OWNER's API key (AINA_YOUTUBE_API_KEY).
   Free quota 10,000 units/day; search costs 100 units, video details 1 unit per 50 videos.
   Without a key the function says so instead of guessing.

The report describes patterns (length, title, posting hour, topics) with the numbers they came from.
It never copies content and never invents figures: every metric carries `n` (how many videos it is based on).
"""

from __future__ import annotations

import csv
import json
import os
import re
import statistics
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

API = "https://www.googleapis.com/youtube/v3"
STOP = set("и в на с по для как что это не из к от о об у а the a an of to in on for and with how what why is are "
           "my your you i we de la le les des et en un une pour".split())

# column names in YouTube Studio exports (RU and EN interfaces)
COLS = {
    "title": ["Video title", "Название видео", "Content", "Контент"],
    "published": ["Video publish time", "Время публикации видео"],
    "views": ["Views", "Просмотры"],
    "duration": ["Duration", "Продолжительность"],
    "avg_pct": ["Average percentage viewed (%)", "Средний процент просмотра (%)"],
    "ctr": ["Impressions click-through rate (%)", "CTR для значков видео (%)"],
    "subs": ["Subscribers", "Подписчики"],
}


def _num(x) -> float | None:
    if x is None:
        return None
    x = str(x).replace(" ", "").replace(" ", "").replace(",", ".").strip()
    try:
        return float(x)
    except ValueError:
        return None


def _col(row: dict, key: str):
    for c in COLS[key]:
        if c in row and row[c] not in ("", None):
            return row[c]
    return None


def load_studio_csv(path: str | Path) -> list[dict]:
    rows = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            title = _col(r, "title")
            if not title or title.lower() in ("total", "итого"):
                continue
            rows.append({"title": title, "published": _col(r, "published") or "",
                         "views": _num(_col(r, "views")) or 0.0, "duration_s": _num(_col(r, "duration")),
                         "avg_pct": _num(_col(r, "avg_pct")), "ctr": _num(_col(r, "ctr")),
                         "subs": _num(_col(r, "subs"))})
    return rows


def _iso_duration(s: str) -> float | None:
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", s or "")
    if not m:
        return None
    d, h, mi, se = (int(x or 0) for x in m.groups())
    return float(d * 86400 + h * 3600 + mi * 60 + se)


def fetch_public(query: str, max_results: int = 50, region: str = "RU", lang: str = "ru",
                 key: str | None = None) -> list[dict]:
    """Official YouTube Data API v3 search + statistics. Needs the owner's key; ~101 quota units per call."""
    key = key or os.environ.get("AINA_YOUTUBE_API_KEY")
    if not key:
        raise RuntimeError("AINA_YOUTUBE_API_KEY is not set: create a free key in Google Cloud Console "
                           "(YouTube Data API v3) with your own account; nothing is fetched without it.")

    def get(endpoint: str, **params):
        url = f"{API}/{endpoint}?" + urllib.parse.urlencode({**params, "key": key})
        with urllib.request.urlopen(url, timeout=30) as r:
            return json.load(r)

    s = get("search", part="snippet", q=query, type="video", maxResults=min(50, max_results), order="viewCount",
            regionCode=region, relevanceLanguage=lang, publishedAfter=os.environ.get("AINA_TRENDS_SINCE",
                                                                                      "2026-01-01T00:00:00Z"))
    ids = [i["id"]["videoId"] for i in s.get("items", [])]
    if not ids:
        return []
    v = get("videos", part="snippet,statistics,contentDetails", id=",".join(ids))
    rows = []
    for it in v.get("items", []):
        st, sn = it.get("statistics", {}), it["snippet"]
        rows.append({"title": sn["title"], "channel": sn["channelTitle"], "published": sn["publishedAt"],
                     "views": float(st.get("viewCount", 0)), "likes": _num(st.get("likeCount")),
                     "comments": _num(st.get("commentCount")),
                     "duration_s": _iso_duration(it["contentDetails"].get("duration", "")),
                     "url": f"https://www.youtube.com/watch?v={it['id']}"})
    return rows


def _bucket(sec: float | None) -> str | None:
    if sec is None:
        return None
    for lim, name in [(60, "≤1 мин (Shorts)"), (180, "1–3 мин"), (480, "3–8 мин"), (1200, "8–20 мин")]:
        if sec <= lim:
            return name
    return ">20 мин"


def _median_by(rows, keyf, metric="views"):
    groups = defaultdict(list)
    for r in rows:
        k = keyf(r)
        if k is not None and r.get(metric) is not None:
            groups[k].append(r[metric])
    return sorted(({"group": k, "median": round(statistics.median(v), 1), "n": len(v)} for k, v in groups.items()),
                  key=lambda x: -x["median"])


def _hour(r):
    m = re.search(r"T(\d{2}):", r.get("published", "")) or re.search(r" (\d{1,2}):\d{2}", r.get("published", ""))
    return f"{int(m.group(1)):02d}:00 UTC" if m else None


def _title_len(r):
    n = len(r["title"])
    return "короткое (≤40)" if n <= 40 else "среднее (41–70)" if n <= 70 else "длинное (>70)"


def report(rows: list[dict], source: str) -> dict:
    """Patterns with the evidence they rest on. Groups with n < 3 are reported but marked as weak."""
    if not rows:
        return {"source": source, "videos": 0, "note": "нет данных"}
    words = Counter()
    top = sorted(rows, key=lambda r: -r["views"])[: max(3, len(rows) // 5)]
    for r in top:
        words.update(w for w in re.findall(r"[\wёЁ]+", r["title"].lower()) if len(w) > 2 and w not in STOP)
    rep = {
        "source": source,
        "videos": len(rows),
        "median_views": round(statistics.median(r["views"] for r in rows), 1),
        "by_duration": _median_by(rows, lambda r: _bucket(r.get("duration_s"))),
        "by_title_length": _median_by(rows, _title_len),
        "by_publish_hour": _median_by(rows, _hour),
        "top_title_words": [{"word": w, "count": c} for w, c in words.most_common(12)],
        "top_videos": [{k: r.get(k) for k in ("title", "views", "duration_s", "url", "avg_pct")} for r in top[:10]],
    }
    if any(r.get("avg_pct") is not None for r in rows):
        rep["retention_by_duration"] = _median_by(rows, lambda r: _bucket(r.get("duration_s")), "avg_pct")
    for k in ("by_duration", "by_title_length", "by_publish_hour", "retention_by_duration"):
        for g in rep.get(k, []):
            g["weak"] = g["n"] < 3
    return rep


def to_markdown(rep: dict) -> str:
    out = [f"# Тренды: {rep['source']}", "", f"Видео в выборке: {rep['videos']}, медиана просмотров: "
           f"{rep.get('median_views')}", ""]
    names = {"by_duration": "Длительность → медиана просмотров", "by_title_length": "Длина названия",
             "by_publish_hour": "Час публикации", "retention_by_duration": "Длительность → средний % просмотра"}
    for k, name in names.items():
        if rep.get(k):
            out += [f"## {name}", "", "| Группа | Медиана | n |", "|---|---|---|"]
            out += [f"| {g['group']} | {g['median']} | {g['n']}{' (мало данных)' if g['weak'] else ''} |"
                    for g in rep[k]]
            out.append("")
    if rep.get("top_title_words"):
        out += ["## Частые слова в названиях лидеров", "",
                ", ".join(f"{w['word']} ({w['count']})" for w in rep["top_title_words"]), ""]
    out += ["Выводы — закономерности выборки, а не гарантия результата. Контент лидеров не копируется."]
    return "\n".join(out)
