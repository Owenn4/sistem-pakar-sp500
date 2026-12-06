"""
Scraper & Evaluator Benchmark Data Riil Tak Terlihat (Unseen Real-World Evaluation)
Mengumpulkan sampel hari-emiten riil yang SAMA SEKALI BARU (di luar dataset utama 2.650 sampel):
1. 6 emiten LQ45/BEI tambahan yang tidak ada di data latih:
   BBNI.JK, ANTM.JK, ICBP.JK, PTBA.JK, INDF.JK, PGAS.JK (periode 2026-06-01 s/d 2026-12-03)
2. Hari bursa terbaru pasca-dataset utama (2026-11-24 s/d 2026-12-03) untuk 7 instrumen utama.

Menggunakan:
- Harga asli yfinance (2y history) -> menghitung Trend_MA20, MA20_50, RSI14, Vol20, Next_Return
- Berita historis riil dari Google News RSS date-window + scraping isi artikel penuh (published_at <= t)
- Evaluasi beku dengan bobot CF aturan saat ini (zero training leakage)

Pemakaian:
  python -u scripts/scrape_unseen_real_benchmark.py
"""

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from typing import Any, Dict, List
import urllib.parse

import numpy as np
import pandas as pd
import yfinance as yf

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))

import build_indo_2y_dataset as bd
from expert_system.fuzzification import fuzzify, make_facts
from expert_system.indo_market import FEATURED_TICKERS, compute_rsi
from expert_system.inference import infer
from expert_system.market_hours import annotate_articles

UNSEEN_TICKERS: Dict[str, Dict[str, Any]] = {
    "BBNI.JK": {"code": "BBNI", "name": "PT Bank Negara Indonesia (Persero) Tbk", "queries": ['BBNI OR "Bank Negara Indonesia" saham'], "portal": ["BBNI", "Bank Negara Indonesia"]},
    "ANTM.JK": {"code": "ANTM", "name": "PT Aneka Tambang Tbk", "queries": ['ANTM OR Antam saham emas nikel'], "portal": ["ANTM", "Antam"]},
    "ICBP.JK": {"code": "ICBP", "name": "PT Indofood CBP Sukses Makmur Tbk", "queries": ['ICBP OR "Indofood CBP" saham'], "portal": ["ICBP", "Indofood CBP"]},
    "PTBA.JK": {"code": "PTBA", "name": "PT Bukit Asam Tbk", "queries": ['PTBA OR "Bukit Asam" saham batubara'], "portal": ["PTBA", "Bukit Asam"]},
    "INDF.JK": {"code": "INDF", "name": "PT Indofood Sukses Makmur Tbk", "queries": ['INDF OR Indofood saham'], "portal": ["INDF", "Indofood"]},
    "PGAS.JK": {"code": "PGAS", "name": "PT Perusahaan Gas Negara Tbk", "queries": ['PGAS OR PGN saham gas'], "portal": ["PGAS", "Perusahaan Gas Negara"]},
}

OUT_PATH = os.path.join(BASE_DIR, "data", "indo_unseen_real_eval.json")


def _collect_for_ticker(ticker: str, rss_q: str, portal_qs: List[str], start_dt: datetime, end_dt: datetime) -> List[Dict[str, Any]]:
    """Menggabungkan kandidat berita riil dari Kontan, Detik Finance, dan Google News RSS date-window."""
    start_str = start_dt.strftime("%Y-%m-%d")
    end_str = end_dt.strftime("%Y-%m-%d")
    items: List[Dict[str, Any]] = []
    seen = set()

    def _add(rows: List[Dict[str, Any]]):
        for it in rows:
            key = f"{it['published_at']}|{it['headline'].lower()[:60]}"
            if key not in seen:
                seen.add(key)
                items.append(it)

    for pq in portal_qs[:1]:
        _add(bd._fetch_kontan_query(ticker, pq, start_str, end_str, max_pages=8))
        _add(bd._fetch_detik_query(ticker, pq, start_str, end_str, max_pages=5))

    for d1, d2 in bd._build_monthly_windows(start_dt, end_dt):
        _add(bd._fetch_rss_window(ticker, rss_q, "id", "ID", "ID:id", d1, d2))

    return items


def build_unseen_benchmark(start_unseen_tk: str = "2026-06-01", start_recent_orig: str = "2026-11-24") -> Dict[str, Any]:
    all_tickers = list(UNSEEN_TICKERS.keys()) + list(FEATURED_TICKERS.keys())
    print(f"Mengunduh harga yfinance 2 tahun untuk {len(all_tickers)} instrumen BEI...")
    price_frames: Dict[str, pd.DataFrame] = {}
    for tk in all_tickers:
        df = yf.Ticker(tk).history(period="2y", auto_adjust=True)
        df = df.dropna(subset=["Close"]).copy()
        df["Return"] = df["Close"].pct_change().fillna(0.0)
        df["MA20"] = df["Close"].rolling(20, min_periods=5).mean()
        df["MA50"] = df["Close"].rolling(50, min_periods=10).mean()
        df["Trend_MA20"] = (df["Close"] - df["MA20"]) / df["MA20"]
        df["MA20_50"] = ((df["MA20"] - df["MA50"]) / df["MA50"]).fillna(0.0)
        df["Vol20"] = df["Return"].rolling(20, min_periods=5).std().fillna(0.010)
        df["RSI14"] = compute_rsi(df["Close"], 14)
        df["Next_Close"] = df["Close"].shift(-1)
        df["Next_Return"] = (df["Next_Close"] - df["Close"]) / df["Close"]
        price_frames[tk] = df

    # Kumpulkan indeks RSS & portal untuk 6 ticker baru (Jun-Des 2026) & makro ^JKSE (Jun-Des 2026)
    s_dt = datetime.strptime(start_unseen_tk, "%Y-%m-%d") - timedelta(days=3)
    e_dt = datetime.now() + timedelta(days=1)

    print(f"Mengumpulkan kandidat berita riil portal & Google News ({s_dt:%Y-%m-%d} s/d {e_dt:%Y-%m-%d})...", flush=True)
    # Gunakan kembali cache makro IHSG jika tersedia untuk mempercepat
    macro_rss = _collect_for_ticker("^JKSE", 'IHSG OR "Bank Indonesia" OR rupiah saham', bd.PORTAL_QUERIES["^JKSE"], s_dt, e_dt)
    print(f"  Makro ^JKSE: {len(macro_rss)} kandidat", flush=True)

    rss_by_tk: Dict[str, List[Dict[str, Any]]] = {"^JKSE": macro_rss}
    for tk, meta in UNSEEN_TICKERS.items():
        rss_by_tk[tk] = _collect_for_ticker(tk, meta["queries"][0], meta["portal"], s_dt, e_dt)
        print(f"  {tk:8s}: {len(rss_by_tk[tk])} kandidat", flush=True)

    # Untuk 7 ticker utama pada periode terbaru >= 2026-11-24
    s_rec_dt = datetime.strptime(start_recent_orig, "%Y-%m-%d") - timedelta(days=3)
    for tk in FEATURED_TICKERS:
        if tk == "^JKSE":
            continue
        q_str = bd.RSS_QUERIES[tk][0][0]
        p_qs = bd.PORTAL_QUERIES.get(tk, [FEATURED_TICKERS[tk]["code"]])
        rss_by_tk[tk] = _collect_for_ticker(tk, q_str, p_qs, s_rec_dt, e_dt)
        print(f"  {tk:8s} (>= {start_recent_orig}): {len(rss_by_tk[tk])} kandidat", flush=True)

    # Pasangkan tanggal dengan kandidat berita
    candidate_map: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
    unique_arts: Dict[str, Dict[str, Any]] = {}

    for tk in all_tickers:
        df = price_frames[tk]
        min_d = start_unseen_tk if tk in UNSEEN_TICKERS else start_recent_orig
        sub_df = df[df.index >= min_d].dropna(subset=["Next_Close"])
        candidate_map[tk] = {}
        for dt_idx in sub_df.index:
            d_str = dt_idx.strftime("%Y-%m-%d")
            tk_hits = bd._match_candidates_for_date(rss_by_tk[tk], d_str, lookback_days=3)
            mac_hits = bd._match_candidates_for_date(macro_rss, d_str, lookback_days=2)
            bundle = tk_hits[:4] if tk == "^JKSE" else (tk_hits[:3] + mac_hits[:2])
            if (tk == "^JKSE" and len(bundle) >= 2) or (tk != "^JKSE" and len(tk_hits) >= 1 and len(bundle) >= 2):
                candidate_map[tk][d_str] = bundle
                for art in bundle:
                    uk = f"{art['ticker']}|{art['published_at']}|{art['headline'][:60]}"
                    unique_arts[uk] = art

    print(f"Scraping isi artikel penuh untuk {len(unique_arts)} artikel unik...")
    scraped: Dict[str, Dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = {ex.submit(bd._decode_and_scrape_article, art): uk for uk, art in unique_arts.items()}
        done = 0
        for fut in as_completed(futs):
            done += 1
            uk = futs[fut]
            res = fut.result()
            if res is not None:
                scraped[uk] = res
            if done % 100 == 0:
                print(f"  Progres scrape: {done}/{len(unique_arts)} (valid: {len(scraped)})")
    print(f"Selesai scrape: {len(scraped)}/{len(unique_arts)} artikel valid.")

    # Evaluasi semua sampel unseen
    records: List[Dict[str, Any]] = []
    for tk in all_tickers:
        df = price_frames[tk]
        trading_days = [d.strftime("%Y-%m-%d") for d in df.index]
        min_d = start_unseen_tk if tk in UNSEEN_TICKERS else start_recent_orig
        sub_df = df[df.index >= min_d].dropna(subset=["Next_Close"])
        meta_name = UNSEEN_TICKERS[tk]["name"] if tk in UNSEEN_TICKERS else FEATURED_TICKERS[tk]["name"]
        meta_code = UNSEEN_TICKERS[tk]["code"] if tk in UNSEEN_TICKERS else FEATURED_TICKERS[tk]["code"]
        prev_s_full = 0.0
        prev_s_head = 0.0

        for dt_idx, row in sub_df.iterrows():
            d_str = dt_idx.strftime("%Y-%m-%d")
            bundle = candidate_map[tk].get(d_str, [])
            if not bundle:
                continue
            arts = []
            seen_h = set()
            for art in bundle:
                uk = f"{art['ticker']}|{art['published_at']}|{art['headline'][:60]}"
                sc = scraped.get(uk)
                if not sc:
                    continue
                hk = sc["headline"].lower()[:55]
                if hk in seen_h:
                    continue
                seen_h.add(hk)
                arts.append(sc)
            if len(arts) < 1:
                continue

            ann = annotate_articles(arts, d_str, trading_days, w_fresh=1.0, w_same=0.75, decay=1.4)
            trend_t = float(row["Trend_MA20"]) if not np.isnan(row["Trend_MA20"]) else 0.0
            ma20_50_t = float(row["MA20_50"]) if not np.isnan(row["MA20_50"]) else 0.0
            vol_t = float(np.clip(row["Vol20"], 0.002, 0.050))
            rsi_t = float(np.clip(row["RSI14"], 5.0, 95.0))
            next_ret = float(row["Next_Return"])
            actual = "BUY" if next_ret >= 0.0 else "SELL"

            ff = make_facts(ann, trend=trend_t, vol=vol_t, prev_sent=prev_s_full, rsi=rsi_t, ticker=tk, ma20_50=ma20_50_t)
            prev_s_full = ff["sent_effective"]
            lf = fuzzify(ff)
            dec_full, cf_full, fired_full, trace_full = infer(lf, ff)

            head_only = [dict(a, body="") for a in ann]
            fh = make_facts(head_only, trend=trend_t, vol=vol_t, prev_sent=prev_s_head, rsi=rsi_t, ticker=tk, ma20_50=ma20_50_t)
            prev_s_head = fh["sent_effective"]
            dec_head, _, _, _ = infer(fuzzify(fh), fh)

            records.append({
                "id": f"{meta_code}-{d_str}",
                "date": d_str,
                "ticker": tk,
                "code": meta_code,
                "cohort": "unseen_ticker" if tk in UNSEEN_TICKERS else "post_nov23_oot",
                "regime": lf["regime"],
                "n_art": len(ann),
                "next_return_pct": round(next_ret * 100.0, 2),
                "actual_label": actual,
                "predicted_full": dec_full,
                "predicted_headline_only": dec_head,
                "fired_rules": [r["id"] for r in fired_full],
                "correct_full": dec_full == actual,
                "correct_headline_only": dec_head == actual,
            })

    records.sort(key=lambda r: (r["date"], r["ticker"]))
    n = len(records)
    acc_f = sum(r["correct_full"] for r in records) / n if n else 0.0
    acc_h = sum(r["correct_headline_only"] for r in records) / n if n else 0.0

    by_regime = {}
    for reg in ("bull_trend", "sideways", "bear_trend"):
        sub = [r for r in records if r["regime"] == reg]
        if sub:
            by_regime[reg] = {
                "n": len(sub),
                "accuracy_full": round(sum(r["correct_full"] for r in sub) / len(sub), 4),
                "accuracy_headline_only": round(sum(r["correct_headline_only"] for r in sub) / len(sub), 4),
            }

    by_cohort = {}
    for coh in ("unseen_ticker", "post_nov23_oot"):
        sub = [r for r in records if r["cohort"] == coh]
        if sub:
            by_cohort[coh] = {
                "n": len(sub),
                "accuracy_full": round(sum(r["correct_full"] for r in sub) / len(sub), 4),
                "accuracy_headline_only": round(sum(r["correct_headline_only"] for r in sub) / len(sub), 4),
            }

    out = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "total_samples": n,
        "total_articles_scraped": len(scraped),
        "accuracy_full": round(acc_f, 4),
        "accuracy_headline_only": round(acc_h, 4),
        "headline_body_gain": round(acc_f - acc_h, 4),
        "by_cohort": by_cohort,
        "by_regime": by_regime,
        "records": records,
    }
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    print(f"\n=== HASIL BENCHMARK UNSEEN REAL DATA ({OUT_PATH}) ===")
    print(f"Total Sampel Unseen : {n} hari-emiten ({len(scraped)} artikel unik ter-scrape)")
    print(f"Akurasi Headline+Isi: {acc_f:.1%} | Headline-Only: {acc_h:.1%} | Gain: {acc_f - acc_h:+.1%}")
    print("Per Cohort :", json.dumps(by_cohort, indent=2))
    print("Per Regime :", json.dumps(by_regime, indent=2))
    return out


if __name__ == "__main__":
    build_unseen_benchmark()
