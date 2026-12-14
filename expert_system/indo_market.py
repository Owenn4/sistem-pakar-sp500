"""
Modul Akuisisi Data Saham Indonesia (yfinance) & Multi-Source Polite News Scraper
Mendukung:
1. Request Saham BEI (IHSG ^JKSE, BBCA.JK, BBRI.JK, BMRI.JK, TLKM.JK, ASII.JK, ADRO.JK, + Custom Ticker .JK)
2. Perhitungan Indikator Teknikal Real-Time dari Harga Historis 2 Tahun (MA-20, RSI-14, Volatilitas 20 Hari)
3. Polite Multi-Source News Fetcher (CNBC Indonesia RSS, Antara Ekonomi RSS, Detik Finance RSS, & Sindikasi Reuters)
   dengan ekstraksi Isi Berita (Full Text / Lead Paragraphs) secara etis (Rate-Limited + Caching).
"""

import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from typing import Dict, List, Any, Optional, Tuple
from urllib.parse import urlparse, parse_qs, unquote
import requests
from bs4 import BeautifulSoup
import numpy as np
import pandas as pd
import yfinance as yf

# Daftar Saham Utama (Featured Tickers) dan Kamus Emiten BEI
FEATURED_TICKERS: Dict[str, Dict[str, Any]] = {
    "^JKSE": {
        "ticker": "^JKSE",
        "code": "IHSG",
        "name": "Indeks Harga Saham Gabungan (IHSG - BEI)",
        "sector": "Indeks Utama Pasar Modal Indonesia",
        "keywords": ["ihsg", "bursa efek", "bei", "idx", "indeks", "saham", "rupiah", "bank indonesia", "bi rate", "asing", "ojk"],
        "search_query": "IHSG OR \"Bursa Efek Indonesia\" saham pasar modal",
    },
    "BBCA.JK": {
        "ticker": "BBCA.JK",
        "code": "BBCA",
        "name": "PT Bank Central Asia Tbk",
        "sector": "Perbankan & Jasa Keuangan (LQ45)",
        "keywords": ["bbca", "bca", "bank central asia", "jahja", "perbankan", "kredit", "laba bca"],
        "search_query": "BBCA OR \"Bank Central Asia\" saham",
    },
    "BBRI.JK": {
        "ticker": "BBRI.JK",
        "code": "BBRI",
        "name": "PT Bank Rakyat Indonesia (Persero) Tbk",
        "sector": "Perbankan & UMKM (LQ45)",
        "keywords": ["bbri", "bri", "bank rakyat indonesia", "kur", "mikro", "sunarso", "dividen bri"],
        "search_query": "BBRI OR \"Bank Rakyat Indonesia\" saham",
    },
    "BMRI.JK": {
        "ticker": "BMRI.JK",
        "code": "BMRI",
        "name": "PT Bank Mandiri (Persero) Tbk",
        "sector": "Perbankan Korporasi (LQ45)",
        "keywords": ["bmri", "mandiri", "bank mandiri", "livin", "kopra", "darmawan"],
        "search_query": "BMRI OR \"Bank Mandiri\" saham",
    },
    "TLKM.JK": {
        "ticker": "TLKM.JK",
        "code": "TLKM",
        "name": "PT Telkom Indonesia (Persero) Tbk",
        "sector": "Telekomunikasi & Infrastruktur Digital (LQ45)",
        "keywords": ["tlkm", "telkom", "telkomsel", "indihome", "data center", "telekomunikasi"],
        "search_query": "TLKM OR \"Telkom Indonesia\" saham",
    },
    "ASII.JK": {
        "ticker": "ASII.JK",
        "code": "ASII",
        "name": "PT Astra International Tbk",
        "sector": "Otomotif, Alat Berat & Konglomerasi (LQ45)",
        "keywords": ["asii", "astra", "otomotif", "united tractors", "mobil", "motor", "gaikindo"],
        "search_query": "ASII OR \"Astra International\" saham",
    },
    "ADRO.JK": {
        "ticker": "ADRO.JK",
        "code": "ADRO",
        "name": "PT Alamtri Resources Indonesia Tbk (Adaro)",
        "sector": "Energi, Batu Bara & Mineral (LQ45)",
        "keywords": ["adro", "adaro", "alamtri", "batu bara", "batubara", "coal", "garibaldi", "dividen adro"],
        "search_query": "ADRO OR \"Adaro\" OR \"Alamtri\" saham",
    },
}

EXTRA_TICKERS_INFO: Dict[str, str] = {
    "BBNI.JK": "PT Bank Negara Indonesia (Persero) Tbk",
    "ANTM.JK": "PT Aneka Tambang Tbk (Antam)",
    "GOTO.JK": "PT GoTo Gojek Tokopedia Tbk",
    "UNVR.JK": "PT Unilever Indonesia Tbk",
    "ICBP.JK": "PT Indofood CBP Sukses Makmur Tbk",
    "INDF.JK": "PT Indofood Sukses Makmur Tbk",
    "PGAS.JK": "PT Perusahaan Gas Negara Tbk",
    "PTBA.JK": "PT Bukit Asam Tbk",
    "ITMG.JK": "PT Indo Tambangraya Megah Tbk",
    "KLBF.JK": "PT Kalbe Farma Tbk",
    "BREN.JK": "PT Barito Renewables Energy Tbk",
    "AMMN.JK": "PT Amman Mineral Internasional Tbk",
}

# In-memory cache untuk mencegah spam request ke server berita & yfinance
_PRICE_CACHE: Dict[str, Dict[str, Any]] = {}
_NEWS_CACHE: Dict[str, Dict[str, Any]] = {}
_ARTICLE_BODY_CACHE: Dict[str, str] = {}
CACHE_TTL_SECONDS = 600  # 10 menit

HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "id-ID,id;q=0.9,en-US;q=0.8,en;q=0.7",
}


def normalize_indo_ticker(raw_ticker: str) -> str:
    """Normalisasi input kode saham user menjadi format Yahoo Finance Bursa Efek Indonesia (.JK atau ^JKSE)."""
    t = (raw_ticker or "^JKSE").strip().upper()
    if t in ("IHSG", "JKSE", "^JKSE", "IDX", "COMPOSITE"):
        return "^JKSE"
    if not t.endswith(".JK") and not t.startswith("^"):
        t = f"{t}.JK"
    return t


def get_ticker_metadata(ticker: str) -> Dict[str, Any]:
    """Mengambil metadata saham (Nama Perusahaan, Kode, Kata Kunci Pencarian)."""
    norm = normalize_indo_ticker(ticker)
    if norm in FEATURED_TICKERS:
        return FEATURED_TICKERS[norm]
    code = norm.replace(".JK", "").replace("^", "")
    name = EXTRA_TICKERS_INFO.get(norm, f"Emiten Bursa Efek Indonesia ({code})")
    return {
        "ticker": norm,
        "code": code,
        "name": name,
        "sector": "Emiten Bursa Efek Indonesia (IDX)",
        "keywords": [code.lower(), name.lower().replace("pt ", "").replace(" tbk", "")],
        "search_query": f"{code} saham BEI Indonesia",
    }


def compute_rsi(series: pd.Series, period: int = 14) -> pd.Series:
    """Menghitung Relative Strength Index (RSI-14) standar Wilder."""
    delta = series.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    return rsi.fillna(50.0)


def fetch_stock_indicators(ticker: str = "^JKSE", period: str = "2y") -> Dict[str, Any]:
    """
    Mengambil data harga historis 2 tahun terakhir dari yfinance untuk ticker BEI (.JK / ^JKSE)
    dan menghitung indikator teknikal (Harga Penutupan, Return Harian, Tren vs MA-20, RSI-14, Volatilitas 20 Hari).
    """
    norm = normalize_indo_ticker(ticker)
    now = time.time()
    cache_key = f"{norm}_{period}"
    if cache_key in _PRICE_CACHE and (now - _PRICE_CACHE[cache_key]["ts"] < CACHE_TTL_SECONDS):
        return _PRICE_CACHE[cache_key]["data"]

    meta = get_ticker_metadata(norm)
    try:
        tk = yf.Ticker(norm)
        df = tk.history(period=period, auto_adjust=True)
        if df is None or df.empty or len(df) < 22:
            raise ValueError(f"Data harga {norm} tidak ditemukan atau kurang dari 22 hari bursa.")

        df = df.dropna(subset=["Close"]).copy()
        df["Return"] = df["Close"].pct_change().fillna(0.0)
        df["MA20"] = df["Close"].rolling(20, min_periods=5).mean()
        df["MA50"] = df["Close"].rolling(50, min_periods=10).mean()
        df["Trend_MA20"] = (df["Close"] - df["MA20"]) / df["MA20"]
        df["MA20_50"] = ((df["MA20"] - df["MA50"]) / df["MA50"]).fillna(0.0)
        df["Vol20"] = df["Return"].rolling(20, min_periods=5).std().fillna(0.010)
        df["RSI14"] = compute_rsi(df["Close"], 14)

        last_row = df.iloc[-1]
        prev_row = df.iloc[-2] if len(df) >= 2 else last_row

        last_close = float(last_row["Close"])
        prev_close = float(prev_row["Close"])
        daily_ret = float((last_close - prev_close) / prev_close) if prev_close else 0.0
        ma20 = float(last_row["MA20"])
        trend = float(last_row["Trend_MA20"])
        ma20_50 = float(last_row["MA20_50"])
        vol20 = float(np.clip(last_row["Vol20"], 0.002, 0.050))
        rsi14 = float(np.clip(last_row["RSI14"], 5.0, 95.0))
        last_date = df.index[-1].strftime("%Y-%m-%d")
        start_date_2y = df.index[0].strftime("%Y-%m-%d")

        # Siapkan 250 hari (1 tahun) dan 60 hari (3 bulan) untuk grafik interaktif di UI
        tail_1y = df.tail(250)
        history_1y = []
        for idx, r in tail_1y.iterrows():
            history_1y.append({
                "date": idx.strftime("%Y-%m-%d"),
                "close": round(float(r["Close"]), 2),
                "ma20": round(float(r["MA20"]), 2) if not pd.isna(r["MA20"]) else round(float(r["Close"]), 2),
                "return_pct": round(float(r["Return"] * 100.0), 2),
                "rsi14": round(float(r["RSI14"]), 1),
            })
        history_series = history_1y[-60:]

        high_60d = round(float(tail_1y.tail(60)["Close"].max()), 2) if len(tail_1y) else round(last_close, 2)
        low_60d = round(float(tail_1y.tail(60)["Close"].min()), 2) if len(tail_1y) else round(last_close, 2)
        price_change = round(last_close - prev_close, 2)

        result = {
            "status": "ok",
            "ticker": norm,
            "code": meta["code"],
            "name": meta["name"],
            "sector": meta["sector"],
            "last_date": last_date,
            "start_date_2y": start_date_2y,
            "total_trading_days_2y": len(df),
            "last_close": round(last_close, 2),
            "prev_close": round(prev_close, 2),
            "price_change": price_change,
            "high_60d": high_60d,
            "low_60d": low_60d,
            "daily_return_pct": round(daily_ret * 100.0, 2),
            "ma20": round(ma20, 2),
            "trend": round(trend, 4),
            "trend_pct": round(trend * 100.0, 2),
            "ma20_50": round(ma20_50, 4),
            "rsi14": round(rsi14, 1),
            "volatility": round(vol20, 4),
            "history_60d": history_series,
            "history_1y": history_1y,
        }
        _PRICE_CACHE[cache_key] = {"ts": now, "data": result}
        return result
    except Exception as exc:
        # Fallback jika ticker tidak valid atau koneksi terputus
        return {
            "status": "fallback",
            "error": str(exc),
            "ticker": norm,
            "code": meta["code"],
            "name": meta["name"],
            "sector": meta["sector"],
            "last_date": "2026-11-19",
            "start_date_2y": "2024-11-19",
            "total_trading_days_2y": 485,
            "last_close": 7150.0 if norm == "^JKSE" else 8500.0,
            "prev_close": 7120.0 if norm == "^JKSE" else 8450.0,
            "price_change": 30.0 if norm == "^JKSE" else 50.0,
            "high_60d": 7350.0 if norm == "^JKSE" else 8900.0,
            "low_60d": 6950.0 if norm == "^JKSE" else 8100.0,
            "daily_return_pct": 0.42,
            "ma20": 7180.0 if norm == "^JKSE" else 8550.0,
            "trend": -0.0042,
            "trend_pct": -0.42,
            "ma20_50": 0.0,
            "rsi14": 48.5,
            "volatility": 0.011,
            "history_60d": [],
            "history_1y": [],
        }


def _clean_html_text(raw_html: str) -> str:
    """Membersihkan tag HTML dari deskripsi RSS."""
    if not raw_html:
        return ""
    if "<" not in raw_html and ">" not in raw_html:
        return re.sub(r"\s+", " ", raw_html).strip()
    soup = BeautifulSoup(raw_html, "html.parser")
    text = soup.get_text(" ", strip=True)
    return re.sub(r"\s+", " ", text).strip()


def _unwrap_news_url(url: str) -> str:
    """Mengambil URL portal berita asli dari tautan redirect Bing News (apiclick.aspx?url=...)."""
    if not url:
        return ""
    if "bing.com/news/apiclick" in url:
        try:
            qs = parse_qs(urlparse(url).query)
            if "url" in qs and qs["url"]:
                return unquote(qs["url"][0])
        except Exception:
            pass
    return url


def _fetch_article_full_body_polite(url: str, fallback_desc: str = "") -> str:
    """
    Mengambil paragraf isi berita dari portal berita terbuka Indonesia
    secara sopan (polite timeout & caching). Tidak memaksa masuk ke situs ber-paywall seperti reuters.com.
    """
    real_url = _unwrap_news_url(url)
    if not real_url or "bing.com/news/apiclick" in real_url or "news.google.com" in real_url or "reuters.com" in real_url:
        return fallback_desc

    if real_url in _ARTICLE_BODY_CACHE:
        return _ARTICLE_BODY_CACHE[real_url]

    allowed_domains = (
        "cnbcindonesia.com", "detik.com", "antaranews.com", "kontan.co.id",
        "bisnis.com", "investor.id", "katadata.co.id", "kompas.com",
        "liputan6.com", "sindonews.com", "okezone.com", "tempo.co", "idxchannel.com",
    )
    if not any(dom in real_url for dom in allowed_domains):
        return fallback_desc

    try:
        res = requests.get(real_url, headers=HTTP_HEADERS, timeout=3.8)
        if res.status_code != 200:
            return fallback_desc
        soup = BeautifulSoup(res.text, "html.parser")
        paragraphs = []
        for p in soup.find_all("p"):
            txt = p.get_text(" ", strip=True)
            low = txt.lower()
            if (
                len(txt) >= 50
                and not any(
                    skip in low
                    for skip in (
                        "baca juga", "simak juga", "lihat juga", "advertisement",
                        "scroll to continue", "copyright", "pewarta", "editor:",
                        "artikel ini telah tayang", "dapatkan informasi",
                    )
                )
            ):
                paragraphs.append(txt)
            if len(paragraphs) >= 6:
                break
        if paragraphs:
            full_text = " ".join(paragraphs)
            _ARTICLE_BODY_CACHE[real_url] = full_text
            return full_text
    except Exception:
        pass
    return fallback_desc


_WIB_TZ = timezone(timedelta(hours=7))


def _parse_pubdate_wib(raw_pubdate: str) -> Tuple[Optional[datetime], str, str]:
    """Mengonversi pubDate RSS ke waktu WIB (UTC+7): (dt_wib, 'YYYY-MM-DD HH:MM:SS', label_ui)."""
    if not raw_pubdate or raw_pubdate in ("Terbaru", "Hari Ini"):
        now_wib = datetime.now(_WIB_TZ)
        return now_wib, now_wib.strftime("%Y-%m-%d %H:%M:%S"), "Terbaru"
    try:
        dt = parsedate_to_datetime(raw_pubdate.strip())
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        dt_wib = dt.astimezone(_WIB_TZ)
        return dt_wib, dt_wib.strftime("%Y-%m-%d %H:%M:%S"), dt_wib.strftime("%d %b %Y, %H:%M WIB")
    except Exception:
        now_wib = datetime.now(_WIB_TZ)
        return None, "", str(raw_pubdate)[:16]


def _is_recent_pubdate(raw_pubdate: str, max_age_days: int = 7) -> bool:
    """Memastikan artikel RSS berasal dari rentang waktu segar (<= max_age_days)."""
    if not raw_pubdate or raw_pubdate in ("Terbaru", "Hari Ini"):
        return True
    try:
        dt = parsedate_to_datetime(raw_pubdate.strip())
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        cutoff = datetime.now(timezone.utc) - timedelta(days=max_age_days)
        return dt >= cutoff
    except Exception:
        return True


_DEDUP_STOPWORDS = {
    "dan", "di", "ke", "dari", "yang", "untuk", "pada", "dengan", "atau", "ini",
    "itu", "akan", "dalam", "bisa", "ada", "jadi", "karena", "agar", "saham",
    "ihsg", "hari", "ini", "berita", "hari", "the", "of", "in", "to", "for", "and",
    "on", "at", "as", "is", "are", "with", "by", "simak", "intip", "berikut",
}


def _event_tokens(headline: str) -> set:
    toks = set(re.findall(r"[a-z0-9]+", (headline or "").lower()))
    return {t for t in toks if len(t) >= 3 and t not in _DEDUP_STOPWORDS}


def deduplicate_cross_media_articles(articles: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Mengelompokkan berita peristiwa yang sama yang diliput beberapa portal media pada hari berdekatan (±1 hari),
    sehingga 1 kejadian tidak dihitung berulang kali di model, sambil mencatat daftar media peliput lain.
    """
    if len(articles) <= 1:
        return articles

    # Urutkan kandidat terbaik dahulu: isi panjang + sumber kredibel + terbaru
    def _rank_key(a: Dict[str, Any]) -> Tuple[int, float, str]:
        has_full = 1 if len(a.get("body", "")) > max(120, len(a.get("headline", "")) + 40) else 0
        src = (a.get("source") or "").lower()
        src_prio = 2.0 if "reuters" in src else 1.5 if any(s in src for s in ("kontan", "cnbc", "detik", "antara", "bisnis")) else 1.0
        return (has_full, src_prio, a.get("published_at_wib", ""))

    ordered = sorted(articles, key=_rank_key, reverse=True)
    kept: List[Dict[str, Any]] = []
    kept_toks: List[set] = []

    for art in ordered:
        toks = _event_tokens(art.get("headline", ""))
        d_art = (art.get("published_at_wib") or "")[:10]
        matched_idx: Optional[int] = None

        for idx, base in enumerate(kept):
            d_base = (base.get("published_at_wib") or "")[:10]
            # Hanya gabungkan jika terbit pada tanggal berdekatan (±1 hari kalender)
            if d_art and d_base:
                try:
                    delta_days = abs((datetime.strptime(d_art, "%Y-%m-%d") - datetime.strptime(d_base, "%Y-%m-%d")).days)
                    if delta_days > 1:
                        continue
                except ValueError:
                    pass
            base_t = kept_toks[idx]
            if not toks or not base_t:
                continue
            inter = len(toks & base_t)
            union = len(toks | base_t)
            jaccard = inter / union if union else 0.0
            if jaccard >= 0.42 or (inter >= 4 and inter / min(len(toks), len(base_t)) >= 0.65):
                matched_idx = idx
                break

        if matched_idx is not None:
            src_other = art.get("source") or "Media Lain"
            others = kept[matched_idx].setdefault("also_covered_by", [])
            if src_other not in others and src_other != kept[matched_idx].get("source"):
                others.append(src_other)
            kept[matched_idx]["cluster_size"] = 1 + len(others)
        else:
            item = dict(art)
            item.setdefault("also_covered_by", [])
            item.setdefault("cluster_size", 1)
            kept.append(item)
            kept_toks.append(toks)

    return kept


def _has_market_keyword(text: str, keywords: List[str]) -> bool:
    """Pencocokan kata kunci dengan batas kata agar substring seperti 'asing' di 'masing-masing' tidak lolos."""
    low = (text or "").lower()
    for kw in keywords:
        pat = rf"\b{re.escape(kw.lower())}\b"
        if re.search(pat, low):
            return True
    return False


_MACRO_FINANCE_KEYWORDS = [
    "ihsg", "rupiah", "bi rate", "suku bunga", "saham", "dividen",
    "bursa", "bei", "idx", "emiten", "investasi", "obligasi", "sbn",
    "inflasi", "ekonomi", "bank indonesia", "ojk", "laba", "perbankan",
    "asing", "net buy", "net sell", "the fed", "kurs", "dolar",
]


def fetch_live_news_for_ticker(ticker: str = "^JKSE", max_articles: int = 14) -> List[Dict[str, Any]]:
    """
    Mengambil berita terbaru (Headline + Isi Berita Penuh + waktu WIB) untuk saham yang di-request + Makro IHSG.
    Meliputi: unwrap tautan Bing, fetch isi penuh paralel, klasterisasi duplikat lintas media,
    serta filter relevansi ketat untuk berita spesifik emiten.
    """
    norm = normalize_indo_ticker(ticker)
    now = time.time()
    if norm in _NEWS_CACHE and (now - _NEWS_CACHE[norm]["ts"] < CACHE_TTL_SECONDS):
        return _NEWS_CACHE[norm]["articles"][:max_articles]

    meta = get_ticker_metadata(norm)
    raw_pool: List[Dict[str, Any]] = []
    seen_titles = set()

    def _add_candidate(title: str, body: str, source: str, url: str, raw_pub_date: str, scope: str):
        real_url = _unwrap_news_url(url)
        if "advertorial" in real_url.lower():
            return
        clean_t = re.sub(r"\s+", " ", (title or "")).strip()
        if not clean_t or len(clean_t) < 15:
            return
        if scope == "MACRO_IHSG":
            in_title = _has_market_keyword(clean_t, _MACRO_FINANCE_KEYWORDS)
            body_hits = sum(1 for kw in _MACRO_FINANCE_KEYWORDS if re.search(rf"\b{re.escape(kw)}\b", (clean_t + " " + (body or "")[:500]).lower()))
            if not in_title and body_hits < 2:
                return
        t_key = clean_t.lower()[:65]
        if t_key in seen_titles:
            return
        seen_titles.add(t_key)
        real_url = _unwrap_news_url(url)
        _, wib_str, ui_date = _parse_pubdate_wib(raw_pub_date)
        clean_b = _clean_html_text(body)
        if clean_b.lower().startswith(clean_t.lower()[:40]):
            clean_b = clean_b[len(clean_t):].strip(" -–—:")
        raw_pool.append({
            "headline": clean_t,
            "body": clean_b if len(clean_b) >= 25 else clean_t,
            "source": source,
            "url": real_url,
            "published_at": ui_date or "Terbaru",
            "published_at_wib": wib_str,
            "raw_pub_date": raw_pub_date,
            "scope": scope,
        })

    # 1. Ambil Berita Spesifik Emiten via Bing News RSS (tanpa kata generik 'saham'/'ihsg')
    if norm != "^JKSE":
        try:
            q_ticker = requests.utils.quote(f"{meta['code']} \"{meta['name'].replace('PT ', '').replace(' Tbk', '')}\" saham")
            r_bing = requests.get(f"https://www.bing.com/news/search?q={q_ticker}&format=rss", headers=HTTP_HEADERS, timeout=5)
            if r_bing.status_code == 200:
                soup_b = BeautifulSoup(r_bing.content, "xml")
                for item in soup_b.find_all("item")[:12]:
                    t_text = item.title.text if item.title else ""
                    d_text = item.description.text if item.description else ""
                    l_text = item.link.text if item.link else ""
                    raw_p = item.pubDate.text if item.pubDate else ""
                    comb_b = t_text + " " + d_text
                    if _has_market_keyword(comb_b, meta["keywords"]):
                        sc_b = "TICKER_SPECIFIC"
                    elif _has_market_keyword(comb_b, _MACRO_FINANCE_KEYWORDS):
                        sc_b = "MACRO_IHSG"
                    else:
                        continue
                    src_tag = item.find("News:Source") or item.find("source")
                    src_name = src_tag.text if src_tag else "Media Pasar Modal ID"
                    _add_candidate(t_text, d_text, src_name, l_text, raw_p, sc_b)
        except Exception:
            pass

    # 2. Ambil Berita Reuters tentang Ekonomi, Rupiah, BI Rate, dan Saham Indonesia
    try:
        q_reuters = "Reuters+Indonesia+economy+OR+rupiah+OR+stocks+OR+Bank+Indonesia"
        r_reu = requests.get(f"https://www.bing.com/news/search?q={q_reuters}&format=rss", headers=HTTP_HEADERS, timeout=5)
        if r_reu.status_code == 200:
            soup_r = BeautifulSoup(r_reu.content, "xml")
            for item in soup_r.find_all("item")[:6]:
                t_text = item.title.text if item.title else ""
                d_text = item.description.text if item.description else ""
                l_text = item.link.text if item.link else ""
                raw_p = item.pubDate.text if item.pubDate else ""
                tk_kws = [k for k in meta["keywords"] if k not in ("ihsg", "saham")]
                scope_type = "TICKER_SPECIFIC" if (norm != "^JKSE" and _has_market_keyword(t_text + " " + d_text, tk_kws)) else "MACRO_IHSG"
                if scope_type == "MACRO_IHSG" and not _has_market_keyword(t_text + " " + d_text, ["indonesia", "rupiah", "jakarta", "ihsg", "bank indonesia", "stocks", "economy"]):
                    continue
                _add_candidate(t_text, d_text, "Reuters (International Financial Wire)", l_text, raw_p, scope_type)
    except Exception:
        pass

    # 3. Ambil Berita RSS Portal Lokal Langsung (CNBC, Antara, Detik, Bisnis/Kontan)
    direct_feeds = [
        ("CNBC Indonesia Market", "https://www.cnbcindonesia.com/market/rss"),
        ("Antara News Ekonomi", "https://www.antaranews.com/rss/ekonomi-finansial.xml"),
        ("Detik Finance", "https://finance.detik.com/rss"),
    ]
    for feed_name, feed_url in direct_feeds:
        try:
            r_fd = requests.get(feed_url, headers=HTTP_HEADERS, timeout=4.5)
            if r_fd.status_code == 200:
                soup_f = BeautifulSoup(r_fd.content, "xml")
                for it in soup_f.find_all("item")[:20]:
                    t_text = it.title.text if it.title else ""
                    d_text = _clean_html_text(it.description.text if it.description else "")
                    l_text = it.link.text.strip() if it.link else ""
                    raw_p = it.pubDate.text if it.pubDate else ""
                    comb = t_text + " " + d_text
                    if norm != "^JKSE" and _has_market_keyword(comb, meta["keywords"]):
                        _add_candidate(t_text, d_text, feed_name, l_text, raw_p, "TICKER_SPECIFIC")
                    elif _has_market_keyword(comb, _MACRO_FINANCE_KEYWORDS):
                        _add_candidate(t_text, d_text, feed_name, l_text, raw_p, "MACRO_IHSG")
        except Exception:
            pass

    # Prioritaskan jendela 7 hari terakhir; fallback ke 14 hari jika terlalu sepi (< 3 berita)
    recent_7d = [a for a in raw_pool if _is_recent_pubdate(a.get("raw_pub_date", ""), max_age_days=7)]
    selected_pool = recent_7d if len(recent_7d) >= 3 else [
        a for a in raw_pool if _is_recent_pubdate(a.get("raw_pub_date", ""), max_age_days=14)
    ]

    # Urutkan sementara: spesifik ticker & terbaru lebih dulu sebelum mengambil isi penuh
    selected_pool.sort(
        key=lambda a: (1 if a["scope"] == "TICKER_SPECIFIC" else 0, a.get("published_at_wib", "")),
        reverse=True,
    )
    selected_pool = selected_pool[: max_articles + 6]

    # 4. Ambil isi artikel penuh secara paralel untuk artikel dengan deskripsi singkat (< 260 karakter)
    need_body = [
        (i, a) for i, a in enumerate(selected_pool)
        if a.get("url") and len(a.get("body", "")) < 260
    ][:12]
    if need_body:
        with ThreadPoolExecutor(max_workers=4) as pool:
            futs = {
                pool.submit(_fetch_article_full_body_polite, a["url"], a["body"]): i
                for i, a in need_body
            }
            for fut in as_completed(futs):
                idx = futs[fut]
                try:
                    full_txt = fut.result()
                    if full_txt and len(full_txt) > len(selected_pool[idx]["body"]):
                        selected_pool[idx]["body"] = full_txt
                except Exception:
                    pass

    # 5. Klasterisasi duplikat peristiwa lintas media agar 1 kejadian tidak terhitung 4 kali
    deduped = deduplicate_cross_media_articles(selected_pool)
    for a in deduped:
        a.pop("raw_pub_date", None)

    # Jaga keseimbangan: untuk emiten spesifik, dahulukan hingga separuh slot utk berita TICKER_SPECIFIC terbaru
    if norm != "^JKSE":
        tk_list = sorted(
            [a for a in deduped if a.get("scope") == "TICKER_SPECIFIC"],
            key=lambda a: a.get("published_at_wib", ""),
            reverse=True,
        )
        mc_list = sorted(
            [a for a in deduped if a.get("scope") != "TICKER_SPECIFIC"],
            key=lambda a: a.get("published_at_wib", ""),
            reverse=True,
        )
        tk_keep = tk_list[: max(4, max_articles // 2)]
        mc_keep = mc_list[: max(0, max_articles - len(tk_keep))]
        final_list = tk_keep + mc_keep
        if len(final_list) < max_articles:
            used_ids = {id(x) for x in final_list}
            final_list.extend([x for x in tk_list + mc_list if id(x) not in used_ids][: max_articles - len(final_list)])
        deduped = final_list

    deduped.sort(key=lambda a: (1 if a.get("scope") == "TICKER_SPECIFIC" else 0, a.get("published_at_wib", "")), reverse=True)
    _NEWS_CACHE[norm] = {"ts": now, "articles": deduped}
    return deduped[:max_articles]


def fetch_market_pulse() -> Dict[str, Any]:
    """Mengambil ringkasan cepat IHSG dan kurs USD/IDR untuk strip pasar di header."""
    now = time.time()
    cache_key = "__MARKET_PULSE__"
    if cache_key in _PRICE_CACHE and (now - _PRICE_CACHE[cache_key]["ts"] < CACHE_TTL_SECONDS):
        return _PRICE_CACHE[cache_key]["data"]

    ihsg = fetch_stock_indicators("^JKSE", period="2y")
    usd_price = 16000.0
    usd_pct = 0.0
    try:
        df_fx = yf.Ticker("USDIDR=X").history(period="5d")
        if df_fx is not None and not df_fx.empty:
            closes = df_fx["Close"].dropna()
            if len(closes) >= 1:
                usd_price = round(float(closes.iloc[-1]), 0)
            if len(closes) >= 2 and float(closes.iloc[-2]) > 0:
                usd_pct = round(float((closes.iloc[-1] - closes.iloc[-2]) / closes.iloc[-2] * 100.0), 2)
    except Exception:
        pass

    pulse = {
        "ihsg": {
            "price": ihsg.get("last_close", 0.0),
            "return_pct": ihsg.get("daily_return_pct", 0.0),
            "date": ihsg.get("last_date", ""),
        },
        "usdidr": {
            "price": usd_price,
            "return_pct": usd_pct,
        },
    }
    _PRICE_CACHE[cache_key] = {"ts": now, "data": pulse}
    return pulse
