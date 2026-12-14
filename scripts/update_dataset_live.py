"""
Incremental Live Dataset Updater (last_date + 1 s/d hari ini)
-------------------------------------------------------------
Menarik data harga yfinance & berita historis riil HANYA untuk rentang tanggal
setelah tanggal terakhir yang tersimpan, lalu mengevaluasi arah t -> t+1
menggunakan konfigurasi sistem pakar aktif pada branch Experiment.

GUARDRAIL PENTING:
- File benchmark beku `data/indo_historical_2y_dataset.json` TIDAK PERNAH
  dimodifikasi agar evaluasi UAS & pytest tetap 100% stabil.
- Seluruh record baru pasca-benchmark disimpan secara incremental di
  `data/indo_live_rolling_dataset.json` dan digabungkan saat dibaca UI Track Record.

Pemakaian CLI:
  venv/bin/python scripts/update_dataset_live.py
"""

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import yfinance as yf

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)
SCRIPTS_DIR = os.path.join(BASE_DIR, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from expert_system.fuzzification import fuzzify, make_facts
from expert_system.indo_market import FEATURED_TICKERS, compute_rsi, normalize_indo_ticker
from expert_system.inference import infer
from expert_system.market_hours import annotate_articles

BASE_DATASET_PATH = os.path.join(BASE_DIR, "data", "indo_historical_2y_dataset.json")
ROLLING_DATASET_PATH = os.path.join(BASE_DIR, "data", "indo_live_rolling_dataset.json")
_WIB_TZ = timezone(timedelta(hours=7))


def _load_json_safe(path: str) -> Dict[str, Any]:
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def get_last_known_dates() -> Tuple[str, Dict[str, str], Dict[str, float], Dict[str, float]]:
    """
    Membaca tanggal terakhir & sentimen terakhir per ticker dari dataset dasar + rolling.
    Mengembalikan: (global_last_date, last_date_by_tk, prev_sent_full_by_tk, prev_sent_head_by_tk)
    """
    base_data = _load_json_safe(BASE_DATASET_PATH)
    roll_data = _load_json_safe(ROLLING_DATASET_PATH)
    all_recs = list(base_data.get("records", [])) + list(roll_data.get("records", []))

    last_by_tk: Dict[str, str] = {}
    prev_full: Dict[str, float] = {}
    prev_head: Dict[str, float] = {}

    for r in sorted(all_recs, key=lambda x: (x.get("date", ""), x.get("ticker", ""))):
        tk = r.get("ticker")
        dt = r.get("date", "")
        if not tk or not dt:
            continue
        if dt >= last_by_tk.get(tk, ""):
            last_by_tk[tk] = dt
            prev_full[tk] = float(r.get("sent_effective", 0.0))
            prev_head[tk] = float(r.get("sent_headline_only", 0.0))

    global_last = max(last_by_tk.values()) if last_by_tk else "2026-11-23"
    return global_last, last_by_tk, prev_full, prev_head


def _load_recent_price_frames() -> Dict[str, pd.DataFrame]:
    """Mengambil harga 6 bulan terakhir (cukup untuk MA-50, MA-20, RSI-14, Vol20, Next_Return)."""
    frames: Dict[str, pd.DataFrame] = {}
    for tk in FEATURED_TICKERS:
        try:
            df = yf.Ticker(tk).history(period="6mo", auto_adjust=True)
            if df is None or df.empty:
                continue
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
            frames[tk] = df
        except Exception:
            continue
    return frames


def sync_live_rolling_dataset(
    progress_cb: Optional[Callable[[str], None]] = None,
    max_days_back: int = 45,
) -> Dict[str, Any]:
    """
    Sinkronisasi incremental dari (last_date + 1) s/d hari ini ke data/indo_live_rolling_dataset.json.
    Tidak pernah menyentuh data/indo_historical_2y_dataset.json.
    """
    def _log(msg: str) -> None:
        if progress_cb:
            progress_cb(msg)
        else:
            print(msg)

    now_wib = datetime.now(_WIB_TZ)
    now_str = now_wib.strftime("%Y-%m-%d %H:%M:%S WIB")
    global_last, last_by_tk, prev_full_map, prev_head_map = get_last_known_dates()

    existing_roll = _load_json_safe(ROLLING_DATASET_PATH)
    existing_records: List[Dict[str, Any]] = list(existing_roll.get("records", []))
    existing_keys = {(r.get("ticker"), r.get("date")) for r in existing_records}

    _log(f"Memeriksa data harga terbaru sejak > {global_last}...")
    price_frames = _load_recent_price_frames()
    if not price_frames:
        return {
            "status": "error",
            "added_records": 0,
            "total_rolling_records": len(existing_records),
            "last_date": global_last,
            "synced_at_wib": now_str,
            "message": "Gagal mengambil data harga terbaru dari Yahoo Finance.",
        }

    # Cari hari bursa baru yang sudah memiliki harga t+1 (sudah bisa dinilai benar/salahnya)
    new_dates_by_tk: Dict[str, List[str]] = {}
    all_new_dates: List[str] = []
    min_allowed_str = (now_wib - timedelta(days=max_days_back)).strftime("%Y-%m-%d")

    for tk, df in price_frames.items():
        tk_last = last_by_tk.get(tk, global_last)
        cutoff_str = max(tk_last, min_allowed_str) if not tk_last else tk_last
        dates_tk: List[str] = []
        for idx, row in df.iterrows():
            d_str = idx.strftime("%Y-%m-%d")
            if d_str <= cutoff_str:
                continue
            if (tk, d_str) in existing_keys:
                continue
            if pd.isna(row["Next_Return"]) or pd.isna(row["Trend_MA20"]):
                continue
            dates_tk.append(d_str)
            all_new_dates.append(d_str)
        if dates_tk:
            new_dates_by_tk[tk] = sorted(dates_tk)

    if not all_new_dates:
        summary = _save_rolling_file(existing_records, now_str, global_last)
        return {
            "status": "up_to_date",
            "added_records": 0,
            "total_rolling_records": len(existing_records),
            "last_date": summary["last_date"],
            "synced_at_wib": now_str,
            "message": f"Data rekam jejak sudah paling mutakhir (s/d {summary['last_date']}).",
        }

    start_new = datetime.strptime(min(all_new_dates), "%Y-%m-%d") - timedelta(days=3)
    end_new = datetime.strptime(max(all_new_dates), "%Y-%m-%d") + timedelta(days=1)
    _log(f"Menarik indeks berita riil rentang {start_new:%Y-%m-%d} s/d {end_new:%Y-%m-%d}...")

    # Import helper scraper secara lazy agar load modul tetap cepat
    from build_indo_2y_dataset import (  # type: ignore
        _collect_rss_index,
        _decode_and_scrape_article,
        _match_candidates_for_date,
    )

    rss_by_tk = _collect_rss_index(start_new, end_new)
    macro_rss = rss_by_tk.get("^JKSE", [])

    candidate_bundles: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    unique_to_scrape: Dict[str, Dict[str, Any]] = {}

    for tk, dates_tk in new_dates_by_tk.items():
        tk_rss = rss_by_tk.get(tk, [])
        for d_str in dates_tk:
            tk_hits = _match_candidates_for_date(tk_rss, d_str, lookback_days=3)[:4]
            mac_hits = _match_candidates_for_date(macro_rss, d_str, lookback_days=2)[:3]
            bundle = tk_hits[:4] if tk == "^JKSE" else (tk_hits[:3] + mac_hits[:2])
            if not bundle:
                continue
            candidate_bundles[(tk, d_str)] = bundle
            for art in bundle:
                u_key = f"{art['ticker']}|{art['published_at']}|{art['headline'][:60]}"
                unique_to_scrape[u_key] = art

    _log(f"Mengekstrak isi penuh untuk {len(unique_to_scrape)} artikel unik baru...")
    scraped_map: Dict[str, Dict[str, Any]] = {}
    if unique_to_scrape:
        with ThreadPoolExecutor(max_workers=6) as ex:
            futs = {ex.submit(_decode_and_scrape_article, art): u_key for u_key, art in unique_to_scrape.items()}
            for fut in as_completed(futs):
                u_key = futs[fut]
                try:
                    res = fut.result()
                    if res and len(res.get("body", "")) >= 120:
                        scraped_map[u_key] = res
                except Exception:
                    pass

    added_records: List[Dict[str, Any]] = []
    for tk, dates_tk in new_dates_by_tk.items():
        meta = FEATURED_TICKERS[tk]
        df = price_frames[tk]
        trading_days = [d.strftime("%Y-%m-%d") for d in df.index]
        date_to_row = {idx.strftime("%Y-%m-%d"): row for idx, row in df.iterrows()}
        prev_sent_full = prev_full_map.get(tk, 0.0)
        prev_sent_head = prev_head_map.get(tk, 0.0)

        for d_str in dates_tk:
            bundle = candidate_bundles.get((tk, d_str), [])
            day_articles: List[Dict[str, Any]] = []
            for art in bundle:
                u_key = f"{art['ticker']}|{art['published_at']}|{art['headline'][:60]}"
                sc = scraped_map.get(u_key)
                if sc:
                    day_articles.append(dict(sc))
            if not day_articles:
                continue

            row = date_to_row[d_str]
            day_articles = annotate_articles(
                day_articles,
                d_str,
                trading_days,
                w_fresh=1.0,
                w_same=0.75,
                decay=1.4,
            )

            close_t = float(row["Close"])
            close_t1 = float(row["Next_Close"])
            next_ret = float(row["Next_Return"])
            trend_t = float(row["Trend_MA20"])
            ma20_50_t = float(row["MA20_50"])
            vol_t = float(row["Vol20"])
            rsi_t = float(row["RSI14"])
            actual_label = "BUY" if next_ret >= 0.0 else "SELL"

            facts_full = make_facts(
                day_articles,
                trend=trend_t,
                vol=vol_t,
                prev_sent=prev_sent_full,
                rsi=rsi_t,
                ticker=tk,
                ma20_50=ma20_50_t,
            )
            prev_sent_full = facts_full["sent_effective"]
            lf_full = fuzzify(facts_full)
            dec_full, cf_full, fired_full, trace_full = infer(lf_full, facts_full)

            head_items = [
                {
                    "headline": a["headline"],
                    "body": "",
                    "source": a.get("source", ""),
                    "scope": a.get("scope", "MACRO_IHSG"),
                    "time_weight": a.get("time_weight", 1.0),
                    "session": a.get("session", "unknown"),
                    "absorption_lag": a.get("absorption_lag", 0),
                    "published_at_wib": a.get("published_at_wib", ""),
                }
                for a in day_articles
            ]
            facts_head = make_facts(
                head_items,
                trend=trend_t,
                vol=vol_t,
                prev_sent=prev_sent_head,
                rsi=rsi_t,
                ticker=tk,
                ma20_50=ma20_50_t,
            )
            prev_sent_head = facts_head["sent_effective"]
            dec_head, _, _, _ = infer(fuzzify(facts_head), facts_head)

            added_records.append({
                "id": f"{meta['code']}-{d_str}",
                "ticker": tk,
                "code": meta["code"],
                "name": meta["name"],
                "date": d_str,
                "close_t": round(close_t, 2),
                "close_t1": round(close_t1, 2),
                "next_return_pct": round(next_ret * 100.0, 2),
                "trend": round(trend_t, 4),
                "ma20_50": round(ma20_50_t, 4),
                "rsi14": round(rsi_t, 2),
                "volatility": round(vol_t, 4),
                "sent_effective": facts_full["sent_effective"],
                "sent_headline_only": facts_full["sent_headline_only"],
                "clickbait_count": facts_full["clickbait_count"],
                "divergent_count": facts_full["divergent_count"],
                "predicted_full": dec_full,
                "predicted_headline_only": dec_head,
                "actual_label": actual_label,
                "correct_full": dec_full == actual_label,
                "correct_headline_only": dec_head == actual_label,
                "cf_buy": round(cf_full["BUY"], 3),
                "cf_sell": round(cf_full["SELL"], 3),
                "fired_rules": [x["id"] for x in fired_full],
                "primary_reason": (
                    trace_full["primary_reasons"][0]
                    if trace_full.get("primary_reasons")
                    else trace_full.get("resolution_reason", "")
                ),
                "split": "live_rolling",
                "articles_count": len(day_articles),
                "top_headline": day_articles[0].get("headline", ""),
            })

    combined = existing_records + added_records
    summary = _save_rolling_file(combined, now_str, global_last)
    _log(f"Sinkronisasi selesai: +{len(added_records)} sampel baru (total rolling: {len(combined)}).")
    return {
        "status": "updated" if added_records else "no_news_found",
        "added_records": len(added_records),
        "total_rolling_records": len(combined),
        "last_date": summary["last_date"],
        "synced_at_wib": now_str,
        "message": (
            f"Berhasil menambahkan {len(added_records)} rekam jejak hari bursa baru (s/d {summary['last_date']})."
            if added_records
            else f"Belum ada artikel berita baru yang dapat dipasangkan setelah {global_last}."
        ),
    }


def _save_rolling_file(records: List[Dict[str, Any]], synced_at_wib: str, fallback_last: str) -> Dict[str, Any]:
    dedup: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for r in records:
        dedup[(r["ticker"], r["date"])] = r
    ordered = sorted(dedup.values(), key=lambda x: (x["date"], x["ticker"]))

    n = len(ordered)
    acc_full = round(float(np.mean([bool(r["correct_full"]) for r in ordered])), 4) if n else 0.0
    acc_head = round(float(np.mean([bool(r["correct_headline_only"]) for r in ordered])), 4) if n else 0.0
    last_date = ordered[-1]["date"] if ordered else fallback_last
    first_date = ordered[0]["date"] if ordered else fallback_last

    payload = {
        "updated_at_wib": synced_at_wib,
        "period": f"{first_date} s/d {last_date}" if n else "Belum ada tambahan pasca-benchmark",
        "last_date": last_date,
        "total_samples": n,
        "accuracy_full": acc_full,
        "accuracy_headline_only": acc_head,
        "records": ordered,
    }
    os.makedirs(os.path.dirname(ROLLING_DATASET_PATH), exist_ok=True)
    with open(ROLLING_DATASET_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return payload


def load_combined_track_record(ticker: Optional[str] = None, limit: int = 30) -> Dict[str, Any]:
    """
    Menggabungkan rekam jejak prediksi terbaru dari dataset rolling (live) + ekor dataset 2 tahun,
    diurutkan dari tanggal terbaru ke terlama untuk ditampilkan di UI pengguna.
    """
    base_data = _load_json_safe(BASE_DATASET_PATH)
    roll_data = _load_json_safe(ROLLING_DATASET_PATH)

    merged_map: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for src_tag, src_records in (
        ("benchmark", base_data.get("records", [])),
        ("live_rolling", roll_data.get("records", [])),
    ):
        for r in src_records:
            key = (r.get("ticker", ""), r.get("date", ""))
            if not key[0] or not key[1]:
                continue
            top_h = r.get("top_headline") or (
                r["articles"][0].get("headline", "") if r.get("articles") else ""
            )
            merged_map[key] = {
                "id": r.get("id", f"{key[0]}-{key[1]}"),
                "ticker": key[0],
                "code": r.get("code", key[0].replace(".JK", "").replace("^", "")),
                "name": r.get("name", key[0]),
                "date": key[1],
                "close_t": r.get("close_t"),
                "close_t1": r.get("close_t1"),
                "next_return_pct": r.get("next_return_pct", 0.0),
                "predicted_full": r.get("predicted_full", "BUY"),
                "predicted_headline_only": r.get("predicted_headline_only", "BUY"),
                "actual_label": r.get("actual_label", "BUY"),
                "correct_full": bool(r.get("correct_full")),
                "correct_headline_only": bool(r.get("correct_headline_only")),
                "cf_buy": r.get("cf_buy", 0.0),
                "cf_sell": r.get("cf_sell", 0.0),
                "clickbait_count": r.get("clickbait_count", 0),
                "top_headline": top_h,
                "source_split": src_tag,
            }

    all_items = sorted(merged_map.values(), key=lambda x: (x["date"], x["ticker"]), reverse=True)
    if ticker and ticker.upper() != "ALL":
        norm_t = normalize_indo_ticker(ticker)
        filtered = [x for x in all_items if x["ticker"] == norm_t]
    else:
        filtered = all_items

    recent = filtered[: max(1, min(limit, 100))]
    n_rec = len(recent)
    correct_rec = sum(1 for x in recent if x["correct_full"])
    correct_hl = sum(1 for x in recent if x["correct_headline_only"])
    buy_returns = [float(x["next_return_pct"]) for x in recent if x["predicted_full"] == "BUY"]

    return {
        "last_date": all_items[0]["date"] if all_items else "-",
        "rolling_samples": int(roll_data.get("total_samples", 0)),
        "rolling_updated_at_wib": roll_data.get("updated_at_wib", ""),
        "total_available": len(filtered),
        "shown_count": n_rec,
        "recent_accuracy_pct": round((correct_rec / n_rec) * 100.0, 1) if n_rec else 0.0,
        "recent_headline_accuracy_pct": round((correct_hl / n_rec) * 100.0, 1) if n_rec else 0.0,
        "recent_correct": correct_rec,
        "avg_buy_next_return_pct": round(float(np.mean(buy_returns)), 2) if buy_returns else 0.0,
        "records": recent,
    }


if __name__ == "__main__":
    res = sync_live_rolling_dataset()
    print(json.dumps(res, ensure_ascii=False, indent=2))
