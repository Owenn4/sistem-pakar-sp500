"""
Melengkapi cache berita historis riil dengan JAM publikasi (WIB).

Cache lama hanya menyimpan tanggal (YYYY-MM-DD) karena jam dari RSS pubDate dibuang.
Script ini memulihkan jam publikasi per artikel dari:
  1. Pola URL CNBC Indonesia (/YYYYMMDDHHMMSS-...), presisi detik, tanpa request jaringan.
  2. Metadata halaman artikel (article:published_time, og:published_time, JSON-LD
     datePublished, dtk:publishdate, content_PublishedDate, pubdate, dll).

Hasil ditulis kembali ke data/real_historical_news_cache.json sebagai field:
  - published_at_wib : "YYYY-MM-DD HH:MM:SS" (WIB) atau "" bila jam tidak dapat dipulihkan
  - time_source      : "url_pattern" | "html_meta" | "unknown"

Validasi: jam yang dipulihkan hanya diterima jika tanggalnya sama dengan published_at
(toleransi 1 hari karena konversi zona waktu RSS), agar tidak salah memasangkan artikel.
"""

import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple

import requests
from bs4 import BeautifulSoup
from dateutil import parser as dtparser

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_PATH = os.path.join(BASE_DIR, "data", "real_historical_news_cache.json")
WIB = timezone(timedelta(hours=7))

HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7",
}

CNBC_URL_RE = re.compile(r"cnbcindonesia\.com/.+?/(\d{14})-")

META_KEYS = (
    "article:published_time",
    "og:published_time",
    "og:article:published_time",
    "dtk:publishdate",
    "content_publisheddate",
    "publishdate",
    "publish-date",
    "pubdate",
    "datepublished",
    "date",
    "dc.date.issued",
    "parsely-pub-date",
    "sailthru.date",
)


def _to_wib(raw: str) -> Optional[datetime]:
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        dt = dtparser.parse(raw)
    except Exception:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=WIB)  # portal Indonesia menulis waktu lokal tanpa zona
    dt = dt.astimezone(WIB)
    # Tanggal tanpa komponen jam tidak berguna untuk klasifikasi sesi bursa
    if (dt.hour, dt.minute, dt.second) == (0, 0, 0) and not re.search(r"\d{1,2}:\d{2}", raw):
        return None
    return dt


def _from_url(url: str) -> Optional[datetime]:
    m = CNBC_URL_RE.search(url or "")
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1), "%Y%m%d%H%M%S").replace(tzinfo=WIB)
    except ValueError:
        return None


def _from_html(url: str) -> Optional[datetime]:
    try:
        r = requests.get(url, headers=HTTP_HEADERS, timeout=8)
        if r.status_code != 200 or not r.text:
            return None
    except Exception:
        return None
    soup = BeautifulSoup(r.text, "html.parser")

    for meta in soup.find_all("meta"):
        key = (meta.get("property") or meta.get("name") or meta.get("itemprop") or "").strip().lower()
        if key in META_KEYS:
            dt = _to_wib(meta.get("content", ""))
            if dt:
                return dt

    for script in soup.find_all("script", type="application/ld+json"):
        m = re.search(r'"datePublished"\s*:\s*"([^"]+)"', script.string or script.get_text() or "")
        if m:
            dt = _to_wib(m.group(1))
            if dt:
                return dt

    t = soup.find("time", attrs={"datetime": True})
    if t:
        dt = _to_wib(t.get("datetime", ""))
        if dt:
            return dt
    return None


def _resolve(url: str, pub_date: str) -> Tuple[str, str]:
    for source, fn in (("url_pattern", _from_url), ("html_meta", _from_html)):
        dt = fn(url)
        if dt is None:
            continue
        try:
            gap = abs((dt.date() - datetime.strptime(pub_date, "%Y-%m-%d").date()).days)
        except ValueError:
            gap = 99
        if gap <= 1:
            return dt.strftime("%Y-%m-%d %H:%M:%S"), source
    return "", "unknown"


def main(force: bool = False) -> None:
    with open(CACHE_PATH, "r", encoding="utf-8") as f:
        cache = json.load(f)

    todo = {}
    for dmap in cache["by_ticker_date"].values():
        for arts in dmap.values():
            for a in arts:
                if force or "time_source" not in a:
                    todo[a["url"]] = a["published_at"]

    print(f"Memulihkan jam publikasi untuk {len(todo)} URL unik...")
    resolved = {}
    with ThreadPoolExecutor(max_workers=16) as ex:
        futs = {ex.submit(_resolve, u, d): u for u, d in todo.items()}
        for i, fut in enumerate(as_completed(futs), 1):
            resolved[futs[fut]] = fut.result()
            if i % 100 == 0:
                print(f"  {i}/{len(todo)}")

    counts = {"url_pattern": 0, "html_meta": 0, "unknown": 0}
    for dmap in cache["by_ticker_date"].values():
        for arts in dmap.values():
            for a in arts:
                if a["url"] in resolved:
                    a["published_at_wib"], a["time_source"] = resolved[a["url"]]
                counts[a.get("time_source", "unknown")] += 1

    with open(CACHE_PATH, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=2)
    print(f"Selesai. Sumber jam (per artikel-slot): {counts}")


if __name__ == "__main__":
    main(force="--force" in sys.argv)
