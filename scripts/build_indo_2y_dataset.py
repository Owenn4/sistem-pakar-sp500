"""
Script Pembuat Dataset Evaluasi Historis 2 Tahun (2024-2026) Pasar Modal Indonesia
Mengambil data harga saham asli (yfinance) untuk IHSG (^JKSE) dan 6 Saham Blue Chip LQ45
(BBCA.JK, BBRI.JK, BMRI.JK, TLKM.JK, ASII.JK, ADRO.JK), memasangkannya dengan berita
ekonomi Indonesia & internasional ASLI yang di-scrape secara historis berdasarkan tanggal
publikasi (Google News RSS date-window + ekstraksi isi artikel penuh dari portal berita),
dan mengevaluasi akurasi prediksi hari ke-t terhadap pergerakan harga asli pada hari berikutnya (t+1).

Zero future leakage: setiap artikel yang dipasangkan pada hari bursa t memiliki tanggal
publikasi <= t (rentang [t-3 hari, t]) dan pemilihan artikel sama sekali tidak melihat label t+1.
"""

import argparse
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import requests
import yfinance as yf
from bs4 import BeautifulSoup
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_score
from sklearn.pipeline import FeatureUnion
from sklearn.preprocessing import StandardScaler

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

from expert_system.fuzzification import fuzzify, make_facts
from expert_system.indo_market import FEATURED_TICKERS, compute_rsi
from expert_system.inference import infer

WIB = timezone(timedelta(hours=7))
CACHE_PATH = os.path.join(BASE_DIR, "data", "real_historical_news_cache.json")
OUT_PATH = os.path.join(BASE_DIR, "data", "indo_historical_2y_dataset.json")

HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7",
}

# Sumber yang lambat/timeout, JS-only, atau ber-paywall ketat dilewati agar scraping bersih & cepat
SKIP_SOURCES = {
    "bareksa.com",
    "maybank trade id",
    "tradingview",
    "youtube",
    "instagram",
    "tiktok",
    "facebook",
    "reuters",
    "bloomberg",
    "the wall street journal",
    "financial times",
    "investing.com",
    "investing.com indonesia",
}

SKIP_DOMAINS = (
    "bareksa.com",
    "maybanktrade.co.id",
    "tradingview.com",
    "youtube.com",
    "instagram.com",
    "tiktok.com",
    "facebook.com",
    "x.com",
    "twitter.com",
    "reuters.com",
    "bloomberg.com",
    "wsj.com",
    "ft.com",
    "investing.com",
)

BAD_BODY_PHRASES = (
    "made us think you were a bot",
    "getting everything ready",
    "enable javascript",
    "enable cookies",
    "just a moment",
    "checking your browser",
    "attention required",
    "access denied",
    "cloudflare",
    "captcha",
    "verify you are a human",
    "403 forbidden",
    "page not found",
    "halaman tidak ditemukan",
    "subscribe to read",
    "berlangganan untuk membaca",
)

PREFERRED_SOURCES = (
    "cnbc indonesia",
    "kontan",
    "bloomberg technoz",
    "investor.id",
    "idnfinancials",
    "detik",
    "antara",
    "bisnis",
    "investortrust",
    "idx channel",
    "katadata",
    "kompas",
    "liputan6",
    "tempo",
    "emitennews",
    "pasardana",
    "warta ekonomi",
    "cnn indonesia",
    "kumparan",
    "sindonews",
    "okezone",
    "beritasatu",
    "media indonesia",
    "republika",
    "ajaib",
)

RSS_QUERIES: Dict[str, List[Tuple[str, str, str, str]]] = {
    "^JKSE": [
        ('IHSG OR "Bank Indonesia" OR rupiah saham', "id", "ID", "ID:id"),
        ('Indonesia stocks OR "Bank Indonesia" OR rupiah IHSG', "en-ID", "ID", "ID:en"),
    ],
    "BBCA.JK": [('BBCA OR "Bank Central Asia" saham', "id", "ID", "ID:id")],
    "BBRI.JK": [('BBRI OR "Bank Rakyat Indonesia" saham', "id", "ID", "ID:id")],
    "BMRI.JK": [('BMRI OR "Bank Mandiri" saham', "id", "ID", "ID:id")],
    "TLKM.JK": [('TLKM OR "Telkom Indonesia" saham', "id", "ID", "ID:id")],
    "ASII.JK": [('ASII OR "Astra International" saham', "id", "ID", "ID:id")],
    "ADRO.JK": [('ADRO OR "Alamtri" OR "Adaro" saham', "id", "ID", "ID:id")],
}

BOILERPLATE_SUBSTRINGS = (
    "baca juga:",
    "baca juga :",
    "advertisement",
    "scroll to continue",
    "copyright",
    "dapatkan update",
    "ikuti berita",
    "simak berita",
    "download aplikasi",
    "halaman selanjutnya",
    "artikel ini telah tayang",
    "simak juga video",
    "saksikan live",
    "pilihan editor",
    "berita terkait",
    "tag terkait",
    "komentar anda",
    "daftar sekarang",
    "berlangganan",
    "cookie",
    "privacy policy",
)


def _source_priority(source_name: str) -> int:
    s = (source_name or "").lower()
    for idx, pref in enumerate(PREFERRED_SOURCES):
        if pref in s:
            return idx
    return len(PREFERRED_SOURCES) + 1


def _should_skip_source(source_name: str) -> bool:
    s = (source_name or "").strip().lower()
    return any(bad == s or bad in s for bad in SKIP_SOURCES)


def _build_monthly_windows(start_dt: datetime, end_dt: datetime) -> List[Tuple[str, str]]:
    windows: List[Tuple[str, str]] = []
    cur = start_dt
    while cur < end_dt:
        nxt = min(cur + timedelta(days=28), end_dt)
        windows.append((cur.strftime("%Y-%m-%d"), nxt.strftime("%Y-%m-%d")))
        cur = nxt
    return windows


def _fetch_rss_window(
    ticker: str,
    q_base: str,
    hl: str,
    gl: str,
    ceid: str,
    d1: str,
    d2: str,
) -> List[Dict[str, Any]]:
    q = f"{q_base} after:{d1} before:{d2}"
    url = (
        f"https://news.google.com/rss/search?q={requests.utils.quote(q)}"
        f"&hl={hl}&gl={gl}&ceid={ceid}"
    )
    try:
        r = requests.get(url, headers=HTTP_HEADERS, timeout=10)
        if r.status_code != 200:
            return []
        soup = BeautifulSoup(r.content, "xml")
        out: List[Dict[str, Any]] = []
        for it in soup.find_all("item"):
            title = it.title.text.strip() if it.title else ""
            link = it.link.text.strip() if it.link else ""
            pub = it.pubDate.text.strip() if it.pubDate else ""
            src = it.source.text.strip() if it.source else ""
            if not title or not link or not pub or _should_skip_source(src):
                continue
            try:
                dt = parsedate_to_datetime(pub).astimezone(WIB)
                pub_date = dt.strftime("%Y-%m-%d")
            except Exception:
                continue
            if src and title.endswith(f" - {src}"):
                title = title[: -len(f" - {src}")].strip()
            if len(title) < 18:
                continue
            out.append(
                {
                    "ticker": ticker,
                    "headline": re.sub(r"\s+", " ", title).strip(),
                    "gnews_link": link,
                    "published_at": pub_date,
                    "source": src or "Media Pasar Modal ID",
                    "scope": "MACRO_IHSG" if ticker == "^JKSE" else "TICKER_SPECIFIC",
                }
            )
        return out
    except Exception:
        return []


def _decode_gnews_url(source_url: str) -> Optional[str]:
    if not source_url:
        return None
    if "news.google.com" not in source_url:
        return source_url
    try:
        r = requests.get(source_url, headers=HTTP_HEADERS, timeout=8)
        if r.status_code != 200:
            return None
        if "news.google.com" not in r.url:
            return r.url
        soup = BeautifulSoup(r.text, "html.parser")
        c_wiz = soup.select_one("c-wiz[data-p]")
        if not c_wiz:
            return None
        data_p = c_wiz.get("data-p")
        if not data_p:
            return None
        obj = json.loads(data_p.replace("%.@.", '["garturlreq",'))
        payload = {
            "f.req": json.dumps([[["Fbv4je", json.dumps(obj[:-6] + obj[-2:]), "null", "generic"]]])
        }
        r2 = requests.post(
            "https://news.google.com/_/DotsSplashUi/data/batchexecute",
            headers={
                "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
                "User-Agent": HTTP_HEADERS["User-Agent"],
            },
            data=payload,
            timeout=8,
        )
        cleaned = r2.text.replace('\\"', '"')
        m = re.search(r'\["garturlres","(https?://[^"]+)"', cleaned)
        if m:
            return m.group(1)
    except Exception:
        return None
    return None


def _clean_article_body(html_text: str) -> str:
    soup = BeautifulSoup(html_text, "html.parser")
    for tag in soup(["script", "style", "noscript", "header", "footer", "nav", "aside"]):
        tag.decompose()

    paragraphs: List[str] = []
    seen_p = set()
    for p in soup.find_all("p"):
        txt = re.sub(r"\s+", " ", p.get_text(" ", strip=True)).strip()
        low = txt.lower()
        if len(txt) < 45:
            continue
        if any(bad in low for bad in BOILERPLATE_SUBSTRINGS):
            continue
        if low.startswith(("reporter:", "editor:", "penulis:", "pewarta:")):
            continue
        key = low[:60]
        if key in seen_p:
            continue
        seen_p.add(key)
        paragraphs.append(txt)
        if len(paragraphs) >= 6 or sum(len(x) for x in paragraphs) >= 1100:
            break

    body = " ".join(paragraphs).strip()
    # Bersihkan prefix dateline umum seperti "Jakarta, CNBC Indonesia - "
    body = re.sub(r"^(?:Jakarta|JAKARTA)\s*,\s*[^-–—]{2,35}[-–—]\s*", "", body)
    return body[:1400].strip()


def _decode_and_scrape_article(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    decoded_url = _decode_gnews_url(item["gnews_link"])
    if not decoded_url:
        return None
    low_url = decoded_url.lower()
    if any(dom in low_url for dom in SKIP_DOMAINS):
        return None
    try:
        res = requests.get(decoded_url, headers=HTTP_HEADERS, timeout=6)
        if res.status_code != 200 or not res.text:
            return None
        body = _clean_article_body(res.text)
        if len(body) < 150:
            return None
        # Pastikan bukan halaman blokir/captcha/bot-wall
        low_body = body.lower()
        if any(blk in low_body for blk in BAD_BODY_PHRASES):
            return None
        return {
            "ticker": item["ticker"],
            "headline": item["headline"],
            "body": body,
            "source": item["source"],
            "url": decoded_url,
            "published_at": item["published_at"],
            "scope": item["scope"],
        }
    except Exception:
        return None


def _collect_rss_index(start_dt: datetime, end_dt: datetime) -> Dict[str, List[Dict[str, Any]]]:
    windows = _build_monthly_windows(start_dt, end_dt)
    raw_by_tk: Dict[str, List[Dict[str, Any]]] = {tk: [] for tk in FEATURED_TICKERS}
    with ThreadPoolExecutor(max_workers=10) as ex:
        futs = []
        for tk, q_list in RSS_QUERIES.items():
            for q_base, hl, gl, ceid in q_list:
                for d1, d2 in windows:
                    futs.append(ex.submit(_fetch_rss_window, tk, q_base, hl, gl, ceid, d1, d2))
        for fut in as_completed(futs):
            for art in fut.result():
                raw_by_tk[art["ticker"]].append(art)

    # Deduplikasi per ticker berdasarkan headline
    dedup_by_tk: Dict[str, List[Dict[str, Any]]] = {}
    for tk, items in raw_by_tk.items():
        seen = set()
        cleaned = []
        items.sort(key=lambda x: (x["published_at"], _source_priority(x["source"])))
        for it in items:
            key = (it["published_at"], it["headline"].lower()[:60])
            if key in seen:
                continue
            seen.add(key)
            cleaned.append(it)
        dedup_by_tk[tk] = cleaned
    return dedup_by_tk


def _match_candidates_for_date(
    articles: List[Dict[str, Any]],
    target_date: str,
    lookback_days: int = 3,
) -> List[Dict[str, Any]]:
    t_dt = datetime.strptime(target_date, "%Y-%m-%d")
    min_dt = t_dt - timedelta(days=lookback_days)
    matched = []
    for art in articles:
        p_dt = datetime.strptime(art["published_at"], "%Y-%m-%d")
        if min_dt <= p_dt <= t_dt:
            day_gap = (t_dt - p_dt).days
            matched.append((day_gap, _source_priority(art["source"]), art))
    matched.sort(key=lambda x: (x[0], x[1]))
    return [x[2] for x in matched]


def _load_or_scrape_real_news(
    price_frames: Dict[str, pd.DataFrame],
    refresh: bool = False,
    target_per_ticker: int = 32,
) -> Dict[str, Dict[str, List[Dict[str, Any]]]]:
    """
    Mengembalikan mapping: ticker -> {date_str: [scraped_articles...]}
    dengan cache lokal di data/real_historical_news_cache.json.
    """
    if not refresh and os.path.exists(CACHE_PATH):
        with open(CACHE_PATH, "r", encoding="utf-8") as f:
            cached = json.load(f)
        if cached.get("by_ticker_date"):
            print(f"Memuat cache berita historis riil dari {CACHE_PATH}")
            cleaned_cache: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
            for tk, dmap in cached["by_ticker_date"].items():
                cleaned_cache[tk] = {}
                for d_str, arts in dmap.items():
                    good = [
                        a for a in arts
                        if not _should_skip_source(a.get("source", ""))
                        and not any(dom in a.get("url", "").lower() for dom in SKIP_DOMAINS)
                        and not any(blk in a.get("body", "").lower() for blk in BAD_BODY_PHRASES)
                        and len(a.get("body", "")) >= 150
                    ]
                    has_tk = any(a.get("scope") == "TICKER_SPECIFIC" for a in good)
                    if len(good) >= 2 and (tk == "^JKSE" or has_tk):
                        cleaned_cache[tk][d_str] = good
            return cleaned_cache

    all_dates = [df.index[0].to_pydatetime().replace(tzinfo=None) for df in price_frames.values()]
    end_dates = [df.index[-1].to_pydatetime().replace(tzinfo=None) for df in price_frames.values()]
    start_dt = min(all_dates) - timedelta(days=3)
    end_dt = max(end_dates) + timedelta(days=1)

    print(f"Mengumpulkan indeks Google News RSS historis ({start_dt:%Y-%m-%d} s/d {end_dt:%Y-%m-%d})...")
    t0 = time.time()
    rss_by_tk = _collect_rss_index(start_dt, end_dt)
    for tk, items in rss_by_tk.items():
        print(f"  RSS {tk}: {len(items)} kandidat artikel unik")
    print(f"Indeks RSS selesai dalam {time.time() - t0:.1f}s")

    # Pilih kandidat hari bursa yang memiliki berita RSS (ambil ~56 hari merata per ticker agar setelah filter body >= 32 hari valid)
    candidate_items_map: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
    unique_to_scrape: Dict[str, Dict[str, Any]] = {}

    macro_rss = rss_by_tk["^JKSE"]
    for tk, df in price_frames.items():
        valid_df = df.iloc[22:-4]
        tk_rss = rss_by_tk[tk]
        eligible_dates: List[str] = []
        for dt_idx in valid_df.index:
            d_str = dt_idx.strftime("%Y-%m-%d")
            tk_hits = _match_candidates_for_date(tk_rss, d_str, lookback_days=3)
            mac_hits = _match_candidates_for_date(macro_rss, d_str, lookback_days=2)
            if tk == "^JKSE":
                if len(mac_hits) >= 2:
                    eligible_dates.append(d_str)
            else:
                if len(tk_hits) >= 1 and (len(tk_hits) + len(mac_hits)) >= 2:
                    eligible_dates.append(d_str)

        # Ambil tanggal merata sebagai kandidat scrape.
        # Scrape lebih banyak kandidat daripada target karena sebagian tanggal akan
        # gugur (RSS kosong untuk tanggal lama, portal nge-block, isi artikel < 150 char).
        n_cand = min(len(eligible_dates), max(int(target_per_ticker * 2.0) + 40, 300))
        if n_cand == 0:
            candidate_items_map[tk] = {}
            continue
        idxs = np.linspace(0, len(eligible_dates) - 1, n_cand, dtype=int)
        chosen_dates = [eligible_dates[i] for i in sorted(set(idxs))]
        candidate_items_map[tk] = {}
        for d_str in chosen_dates:
            tk_hits = _match_candidates_for_date(tk_rss, d_str, lookback_days=3)[:4]
            mac_hits = _match_candidates_for_date(macro_rss, d_str, lookback_days=2)[:3]
            bundle = tk_hits if tk == "^JKSE" else (tk_hits[:3] + mac_hits[:2])
            candidate_items_map[tk][d_str] = bundle
            for art in bundle:
                u_key = f"{art['ticker']}|{art['published_at']}|{art['headline'][:60]}"
                unique_to_scrape[u_key] = art

    print(f"Mendekode URL & mengekstrak isi artikel penuh untuk {len(unique_to_scrape)} artikel unik...")
    t1 = time.time()
    scraped_map: Dict[str, Dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=12) as ex:
        fut_to_key = {
            ex.submit(_decode_and_scrape_article, art): u_key
            for u_key, art in unique_to_scrape.items()
        }
        done_cnt = 0
        for fut in as_completed(fut_to_key):
            done_cnt += 1
            u_key = fut_to_key[fut]
            res = fut.result()
            if res is not None:
                scraped_map[u_key] = res
            if done_cnt % 150 == 0:
                print(f"  Progres scrape: {done_cnt}/{len(unique_to_scrape)} (berhasil: {len(scraped_map)})")

    print(f"Ekstraksi isi artikel selesai dalam {time.time() - t1:.1f}s: {len(scraped_map)}/{len(unique_to_scrape)} artikel valid")

    by_ticker_date: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
    for tk, date_dict in candidate_items_map.items():
        by_ticker_date[tk] = {}
        for d_str, bundle in date_dict.items():
            valid_arts: List[Dict[str, Any]] = []
            seen_h = set()
            for art in bundle:
                u_key = f"{art['ticker']}|{art['published_at']}|{art['headline'][:60]}"
                sc = scraped_map.get(u_key)
                if not sc:
                    continue
                h_key = sc["headline"].lower()[:55]
                if h_key in seen_h:
                    continue
                seen_h.add(h_key)
                valid_arts.append(
                    {
                        "headline": sc["headline"],
                        "body": sc["body"],
                        "source": sc["source"],
                        "url": sc["url"],
                        "published_at": sc["published_at"],
                        "scope": sc["scope"],
                    }
                )
            # Pastikan minimal 2 artikel riil (dan untuk saham individu minimal 1 ticker-specific)
            has_tk = any(a["scope"] == "TICKER_SPECIFIC" for a in valid_arts)
            if len(valid_arts) >= 2 and (tk == "^JKSE" or has_tk):
                by_ticker_date[tk][d_str] = valid_arts[:4]

    os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
    with open(CACHE_PATH, "w", encoding="utf-8") as f:
        json.dump(
            {
                "scraped_at": datetime.now(WIB).strftime("%Y-%m-%d %H:%M:%S WIB"),
                "total_scraped_articles": len(scraped_map),
                "by_ticker_date": by_ticker_date,
            },
            f,
            ensure_ascii=False,
            indent=2,
        )
    return by_ticker_date


def _load_price_frames() -> Dict[str, pd.DataFrame]:
    frames: Dict[str, pd.DataFrame] = {}
    for tk in FEATURED_TICKERS:
        df = yf.Ticker(tk).history(period="2y", auto_adjust=True)
        df = df.dropna(subset=["Close"]).copy()
        df["Return"] = df["Close"].pct_change().fillna(0.0)
        df["MA20"] = df["Close"].rolling(20, min_periods=5).mean()
        df["Trend_MA20"] = (df["Close"] - df["MA20"]) / df["MA20"]
        df["Vol20"] = df["Return"].rolling(20, min_periods=5).std().fillna(0.010)
        df["RSI14"] = compute_rsi(df["Close"], 14)
        df["Next_Close"] = df["Close"].shift(-1)
        df["Next_Return"] = (df["Next_Close"] - df["Close"]) / df["Close"]
        df["Next3_Close"] = df["Close"].shift(-3)
        df["Next3_Return"] = (df["Next3_Close"] - df["Close"]) / df["Close"]
        frames[tk] = df
    return frames


def build_2y_evaluation(refresh: bool = False, target_per_ticker: int = 32) -> Dict[str, Any]:
    price_frames = _load_price_frames()
    news_by_tk_date = _load_or_scrape_real_news(
        price_frames, refresh=refresh, target_per_ticker=target_per_ticker
    )

    all_records: List[Dict[str, Any]] = []
    per_ticker_summary: List[Dict[str, Any]] = []

    min_date_seen = None
    max_date_seen = None

    for tk, meta in FEATURED_TICKERS.items():
        df = price_frames[tk]
        valid_df = df.iloc[22:-4].copy()
        date_to_row = {idx.strftime("%Y-%m-%d"): row for idx, row in valid_df.iterrows()}

        avail_dates = sorted(d for d in news_by_tk_date.get(tk, {}) if d in date_to_row)
        if len(avail_dates) > target_per_ticker:
            idxs = np.linspace(0, len(avail_dates) - 1, target_per_ticker, dtype=int)
            chosen_dates = [avail_dates[i] for i in idxs]
        else:
            chosen_dates = avail_dates

        print(f"  {tk}: {len(chosen_dates)} hari bursa dengan berita riil terverifikasi")

        prev_sent_full = 0.0
        prev_sent_head = 0.0
        for date_str in chosen_dates:
            row = date_to_row[date_str]
            day_articles = news_by_tk_date[tk][date_str]

            close_t = float(row["Close"])
            close_t1 = float(row["Next_Close"])
            next_ret = float(row["Next_Return"])
            next3_ret = float(row["Next3_Return"])
            trend_t = float(row["Trend_MA20"])
            vol_t = float(row["Vol20"])
            rsi_t = float(row["RSI14"])

            actual_label = "BUY" if next_ret >= 0.0 else "SELL"

            if min_date_seen is None or date_str < min_date_seen:
                min_date_seen = date_str
            if max_date_seen is None or date_str > max_date_seen:
                max_date_seen = date_str

            # 1. Sistem Pakar Penuh (Headline + Verifikasi Isi Berita)
            facts_full = make_facts(
                day_articles,
                trend=trend_t,
                vol=vol_t,
                prev_sent=prev_sent_full,
                rsi=rsi_t,
                ticker=tk,
            )
            prev_sent_full = facts_full["sent_effective"]
            lf_full = fuzzify(facts_full)
            dec_full, cf_full, fired_full, trace_full = infer(lf_full, facts_full)

            # 2. Baseline Sistem Pakar Headline-Only (Tanpa membaca Isi Berita)
            headline_only_items = [
                {
                    "headline": a["headline"],
                    "body": "",
                    "source": a["source"],
                    "scope": a["scope"],
                }
                for a in day_articles
            ]
            facts_head = make_facts(
                headline_only_items,
                trend=trend_t,
                vol=vol_t,
                prev_sent=prev_sent_head,
                rsi=rsi_t,
                ticker=tk,
            )
            prev_sent_head = facts_head["sent_effective"]
            lf_head = fuzzify(facts_head)
            dec_head, _, _, _ = infer(lf_head, facts_head)

            all_records.append(
                {
                    "id": f"{meta['code']}-{date_str}",
                    "date": date_str,
                    "ticker": tk,
                    "code": meta["code"],
                    "name": meta["name"],
                    "close_t": round(close_t, 2),
                    "close_t1": round(close_t1, 2),
                    "next_return_pct": round(next_ret * 100.0, 2),
                    "next3_return_pct": round(next3_ret * 100.0, 2),
                    "trend": round(trend_t, 4),
                    "rsi14": round(rsi_t, 1),
                    "volatility": round(vol_t, 4),
                    "sent_headline_only": facts_full["sent_headline_only"],
                    "sent_effective": facts_full["sent_effective"],
                    "clickbait_count": facts_full["clickbait_count"],
                    "divergent_count": facts_full["divergent_count"],
                    "actual_label": actual_label,
                    "predicted_full": dec_full,
                    "predicted_headline_only": dec_head,
                    "cf_buy": round(cf_full["BUY"], 3),
                    "cf_sell": round(cf_full["SELL"], 3),
                    "fired_rules": [r["id"] for r in fired_full],
                    "primary_reason": (
                        trace_full["primary_reasons"][0]
                        if trace_full["primary_reasons"]
                        else trace_full["resolution_reason"]
                    ),
                    "correct_full": (dec_full == actual_label),
                    "correct_headline_only": (dec_head == actual_label),
                    "articles": day_articles,
                }
            )

    # Urutkan kronologis untuk evaluasi out-of-sample yang jujur (tanpa kebocoran masa depan)
    all_records.sort(key=lambda r: (r["date"], r["ticker"]))

    split_idx = int(len(all_records) * 0.70)
    train_recs = all_records[:split_idx]
    test_recs = all_records[split_idx:]

    for idx, r in enumerate(all_records):
        r["split"] = "train" if idx < split_idx else "test"

    # Evaluasi out-of-sample pada test split (30% kronologis terakhir)
    y_test = [1 if r["actual_label"] == "BUY" else 0 for r in test_recs]
    y_test_full = [1 if r["predicted_full"] == "BUY" else 0 for r in test_recs]
    y_test_head = [1 if r["predicted_headline_only"] == "BUY" else 0 for r in test_recs]

    # Evaluasi keseluruhan (seluruh sampel)
    y_all = [1 if r["actual_label"] == "BUY" else 0 for r in all_records]
    y_all_full = [1 if r["predicted_full"] == "BUY" else 0 for r in all_records]
    y_all_head = [1 if r["predicted_headline_only"] == "BUY" else 0 for r in all_records]

    # Latih Logistic Regression & Random Forest pada fitur numerik + TF-IDF teks berita (hanya pada train split!)
    def _doc_text(rec: Dict[str, Any]) -> str:
        return " ".join(f"{a['headline']} {a['body']}" for a in rec["articles"])

    train_texts = [_doc_text(r) for r in train_recs]
    test_texts = [_doc_text(r) for r in test_recs]

    tfidf = TfidfVectorizer(max_features=120, ngram_range=(1, 2), min_df=2)
    X_train_txt = tfidf.fit_transform(train_texts).toarray()
    X_test_txt = tfidf.transform(test_texts).toarray()

    scaler = StandardScaler()
    X_train_num = scaler.fit_transform(
        np.array(
            [
                [r["sent_effective"], r["sent_headline_only"], r["trend"], r["rsi14"] / 100.0, r["volatility"]]
                for r in train_recs
            ]
        )
    )
    X_test_num = scaler.transform(
        np.array(
            [
                [r["sent_effective"], r["sent_headline_only"], r["trend"], r["rsi14"] / 100.0, r["volatility"]]
                for r in test_recs
            ]
        )
    )

    X_train = np.hstack([X_train_num, X_train_txt])
    X_test = np.hstack([X_test_num, X_test_txt])
    y_train_arr = np.array([1 if r["actual_label"] == "BUY" else 0 for r in train_recs])

    lr = LogisticRegression(max_iter=1000, C=0.5, random_state=42)
    rf = RandomForestClassifier(n_estimators=150, max_depth=4, random_state=42)
    lr.fit(X_train, y_train_arr)
    rf.fit(X_train, y_train_arr)
    y_test_lr = lr.predict(X_test).tolist()
    y_test_rf = rf.predict(X_test).tolist()

    acc_full_all = float(accuracy_score(y_all, y_all_full))
    f1_full_all = float(f1_score(y_all, y_all_full, average="macro"))
    prec_buy_all = float(precision_score(y_all, y_all_full, pos_label=1, zero_division=0))
    prec_sell_all = float(precision_score(y_all, y_all_full, pos_label=0, zero_division=0))
    cm_all = confusion_matrix(y_all, y_all_full, labels=[1, 0]).tolist()

    acc_head_all = float(accuracy_score(y_all, y_all_head))
    f1_head_all = float(f1_score(y_all, y_all_head, average="macro"))

    acc_full_test = float(accuracy_score(y_test, y_test_full))
    f1_full_test = float(f1_score(y_test, y_test_full, average="macro"))
    prec_buy_test = float(precision_score(y_test, y_test_full, pos_label=1, zero_division=0))
    prec_sell_test = float(precision_score(y_test, y_test_full, pos_label=0, zero_division=0))
    cm_test = confusion_matrix(y_test, y_test_full, labels=[1, 0]).tolist()
    acc_head_test = float(accuracy_score(y_test, y_test_head))
    f1_head_test = float(f1_score(y_test, y_test_head, average="macro"))
    acc_lr_test = float(accuracy_score(y_test, y_test_lr))
    f1_lr_test = float(f1_score(y_test, y_test_lr, average="macro"))
    acc_rf_test = float(accuracy_score(y_test, y_test_rf))
    f1_rf_test = float(f1_score(y_test, y_test_rf, average="macro"))

    for tk, meta in FEATURED_TICKERS.items():
        tk_recs = [r for r in all_records if r["ticker"] == tk]
        tk_acc_full = float(np.mean([1.0 if r["correct_full"] else 0.0 for r in tk_recs])) if tk_recs else 0.0
        tk_acc_head = float(np.mean([1.0 if r["correct_headline_only"] else 0.0 for r in tk_recs])) if tk_recs else 0.0
        buy_rets = [r["next_return_pct"] for r in tk_recs if r["predicted_full"] == "BUY"]
        sell_rets = [r["next_return_pct"] for r in tk_recs if r["predicted_full"] == "SELL"]
        per_ticker_summary.append(
            {
                "ticker": tk,
                "code": meta["code"],
                "name": meta["name"],
                "samples": len(tk_recs),
                "accuracy_full": round(tk_acc_full, 4),
                "accuracy_headline_only": round(tk_acc_head, 4),
                "improvement_pct": round((tk_acc_full - tk_acc_head) * 100.0, 1),
                "avg_next_return_on_buy": f"{np.mean(buy_rets):+.2f}%" if buy_rets else "0.00%",
                "avg_next_return_on_sell": f"{np.mean(sell_rets):+.2f}%" if sell_rets else "0.00%",
            }
        )

    output_data = {
        "period": f"{min_date_seen} s/d {max_date_seen} (2 Tahun Terakhir)",
        "is_synthetic_news": False,
        "news_provenance": (
            "Berita historis riil pasar modal Indonesia & internasional yang di-scrape berdasarkan "
            "tanggal publikasi (Google News RSS date-window + ekstraksi isi artikel penuh dari portal "
            "berita terbuka Indonesia), dipasangkan secara kronologis (published_at <= t) dengan "
            "data harga historis yfinance."
        ),
        "total_samples": len(all_records),
        "train_samples": len(train_recs),
        "test_samples": len(test_recs),
        "total_articles_analyzed": sum(len(r["articles"]) for r in all_records),
        "overall_metrics": {
            "accuracy_full": round(acc_full_all, 4),
            "macro_f1_full": round(f1_full_all, 4),
            "precision_buy": round(prec_buy_all, 4),
            "precision_sell": round(prec_sell_all, 4),
            "accuracy_headline_only": round(acc_head_all, 4),
            "macro_f1_headline_only": round(f1_head_all, 4),
            "test_accuracy_full": round(acc_full_test, 4),
            "test_macro_f1_full": round(f1_full_test, 4),
            "test_precision_buy": round(prec_buy_test, 4),
            "test_precision_sell": round(prec_sell_test, 4),
            "test_accuracy_headline_only": round(acc_head_test, 4),
            "test_macro_f1_headline_only": round(f1_head_test, 4),
            "confusion_matrix": {
                "pred_buy_actual_buy": cm_all[0][0],
                "pred_sell_actual_buy": cm_all[0][1],
                "pred_buy_actual_sell": cm_all[1][0],
                "pred_sell_actual_sell": cm_all[1][1],
            },
            "test_confusion_matrix": {
                "pred_buy_actual_buy": cm_test[0][0],
                "pred_sell_actual_buy": cm_test[0][1],
                "pred_buy_actual_sell": cm_test[1][0],
                "pred_sell_actual_sell": cm_test[1][1],
            },
        },
        "model_comparison": [
            {
                "model": "Baseline: Sistem Pakar (Hanya Headline)",
                "accuracy": round(acc_head_test, 3),
                "macro_f1": round(f1_head_test, 3),
                "type": "Tanpa Verifikasi Isi Berita (Out-of-Sample Test)",
                "explainable": True,
                "description": "Hanya membaca judul berita pada split uji kronologis (30% terakhir).",
            },
            {
                "model": "Sistem Pakar Baru (Headline vs Isi Berita + MYCIN CF)",
                "accuracy": round(acc_full_test, 3),
                "macro_f1": round(f1_full_test, 3),
                "type": "Expert System (FiGAS + Discrepancy + MYCIN, Out-of-Sample Test)",
                "explainable": True,
                "description": "14 Aturan IF-THEN Ber-Referensi + Verifikasi Headline vs Isi Berita pada split uji kronologis.",
            },
            {
                "model": "Logistic Regression (TF-IDF + Teknikal)",
                "accuracy": round(acc_lr_test, 3),
                "macro_f1": round(f1_lr_test, 3),
                "type": "Machine Learning Linear (Out-of-Sample Test)",
                "explainable": False,
                "description": "Klasifikasi biner linear dilatih pada 70% data awal dan diuji pada 30% data akhir.",
            },
            {
                "model": "Random Forest (150 Trees, TF-IDF + Teknikal)",
                "accuracy": round(acc_rf_test, 3),
                "macro_f1": round(f1_rf_test, 3),
                "type": "Machine Learning Ensemble (Out-of-Sample Test)",
                "explainable": False,
                "description": "Ensemble pohon keputusan non-linear dilatih pada 70% data awal dan diuji pada 30% data akhir.",
            },
        ],
        "per_ticker_summary": per_ticker_summary,
        "records": all_records,
    }

    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(output_data, f, ensure_ascii=False, indent=2)

    print(f"\nDataset riil berhasil disimpan ke: {OUT_PATH}")
    print(f"Total Titik Evaluasi (t vs Harga Asli t+1): {len(all_records)} hari bursa (Train: {len(train_recs)}, Test: {len(test_recs)})")
    print(f"Total Artikel Berita Riil (Headline + Isi): {output_data['total_articles_analyzed']}")
    print(f"[ALL]  Headline-Only: {acc_head_all*100:.1f}% (F1 {f1_head_all:.3f}) | Full: {acc_full_all*100:.1f}% (F1 {f1_full_all:.3f})")
    print(f"[TEST] Headline-Only: {acc_head_test*100:.1f}% (F1 {f1_head_test:.3f}) | Full: {acc_full_test*100:.1f}% (F1 {f1_full_test:.3f}) | LR: {acc_lr_test*100:.1f}% | RF: {acc_rf_test*100:.1f}%")
    return output_data


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--refresh", action="store_true", help="Scrape ulang berita historis dari Google News RSS")
    parser.add_argument("--per-ticker", type=int, default=143, help="Jumlah hari bursa per ticker (7 ticker x 143 = ~1000 sampel)")
    args = parser.parse_args()
    build_2y_evaluation(refresh=args.refresh, target_per_ticker=args.per_ticker)
