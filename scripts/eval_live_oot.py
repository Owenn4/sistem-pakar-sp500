"""
Evaluasi Out-of-Time (Prospective Real-World Test) pada Hari Bursa Terbaru
setelah tanggal akhir dataset utama (2026-11-23), yaitu periode 2026-11-24 s/d 2026-12-03
(memprediksi arah close t -> t+1 hingga penutupan 2026-12-04).

Menggunakan:
- Harga asli yfinance terbaru (2y history)
- Berita historis riil Google News RSS + scraping isi artikel (causal: published_at <= t)
- Model & bobot CF saat ini pada branch Experiment
"""

import os
import sys
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed
import numpy as np

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))

import build_indo_2y_dataset as bd
from expert_system.fuzzification import fuzzify, make_facts
from expert_system.indo_market import FEATURED_TICKERS
from expert_system.inference import infer
from expert_system.market_hours import annotate_articles


def run_live_oot(start_date: str = "2026-11-24") -> None:
    print(f"Mengunduh harga yfinance terbaru dan berita riil >= {start_date}...")
    price_frames = bd._load_price_frames()

    # Cari rentang tanggal bursa baru setelah start_date yang sudah punya harga t+1
    start_dt = datetime.strptime(start_date, "%Y-%m-%d") - timedelta(days=3)
    end_dt = datetime.now() + timedelta(days=1)

    rss_by_tk = bd._collect_rss_index(start_dt, end_dt)
    for tk, items in rss_by_tk.items():
        print(f"  Kandidat RSS {tk:8s}: {len(items)} artikel")

    macro_rss = rss_by_tk["^JKSE"]
    candidate_map = {}
    unique_arts = {}

    for tk, df in price_frames.items():
        candidate_map[tk] = {}
        # Baris valid: >= start_date dan sudah punya Next_Close (t+1)
        sub_df = df[df.index >= start_date]
        sub_df = sub_df.dropna(subset=["Next_Close"])
        for dt_idx in sub_df.index:
            d_str = dt_idx.strftime("%Y-%m-%d")
            tk_hits = bd._match_candidates_for_date(rss_by_tk[tk], d_str, lookback_days=3)
            mac_hits = bd._match_candidates_for_date(macro_rss, d_str, lookback_days=2)
            bundle = tk_hits[:4] if tk == "^JKSE" else (tk_hits[:3] + mac_hits[:2])
            if len(bundle) >= 1:
                candidate_map[tk][d_str] = bundle
                for art in bundle:
                    uk = f"{art['ticker']}|{art['published_at']}|{art['headline'][:60]}"
                    unique_arts[uk] = art

    print(f"Scraping isi artikel penuh untuk {len(unique_arts)} artikel unik (periode baru)...")
    scraped = {}
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = {ex.submit(bd._decode_and_scrape_article, art): uk for uk, art in unique_arts.items()}
        for fut in as_completed(futs):
            uk = futs[fut]
            res = fut.result()
            if res is not None:
                scraped[uk] = res
    print(f"Artikel valid ter-scrape: {len(scraped)}/{len(unique_arts)}")

    records = []
    for tk in FEATURED_TICKERS:
        df = price_frames[tk]
        trading_days = [d.strftime("%Y-%m-%d") for d in df.index]
        sub_df = df[df.index >= start_date].dropna(subset=["Next_Close"])
        prev_s_full = 0.0
        prev_s_head = 0.0
        for dt_idx, row in sub_df.iterrows():
            d_str = dt_idx.strftime("%Y-%m-%d")
            bundle = candidate_map[tk].get(d_str, [])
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
            if not arts:
                continue

            ann = annotate_articles(arts, d_str, trading_days, w_fresh=1.0, w_same=0.75, decay=1.4)
            trend_t = float(row["Trend_MA20"]) if not np.isnan(row["Trend_MA20"]) else 0.0
            vol_t = float(np.clip(row["Vol20"], 0.002, 0.050))
            rsi_t = float(np.clip(row["RSI14"], 5.0, 95.0))
            next_ret = float(row["Next_Return"])
            actual = "BUY" if next_ret >= 0.0 else "SELL"

            ff = make_facts(ann, trend=trend_t, vol=vol_t, prev_sent=prev_s_full, rsi=rsi_t, ticker=tk)
            prev_s_full = ff["sent_effective"]
            dec_full, cf_full, fired_full, _ = infer(fuzzify(ff), ff)

            head_only = [dict(a, body="") for a in ann]
            fh = make_facts(head_only, trend=trend_t, vol=vol_t, prev_sent=prev_s_head, rsi=rsi_t, ticker=tk)
            prev_s_head = fh["sent_effective"]
            dec_head, _, _, _ = infer(fuzzify(fh), fh)

            records.append({
                "date": d_str,
                "ticker": tk,
                "n_art": len(ann),
                "sent_eff": ff["sent_effective"],
                "sent_head": ff["sent_headline_only"],
                "next_ret_pct": round(next_ret * 100.0, 2),
                "actual": actual,
                "pred_full": dec_full,
                "pred_head": dec_head,
                "fired": [r["id"] for r in fired_full],
                "correct_full": dec_full == actual,
                "correct_head": dec_head == actual,
            })

    if not records:
        print("Tidak ada sampel baru yang terkumpul.")
        return

    n = len(records)
    acc_full = sum(r["correct_full"] for r in records) / n
    acc_head = sum(r["correct_head"] for r in records) / n
    base_buy = sum(r["actual"] == "BUY" for r in records) / n
    fired_only = [r for r in records if r["fired"]]
    acc_fired = sum(r["correct_full"] for r in fired_only) / len(fired_only) if fired_only else 0.0

    print("\n=== HASIL OUT-OF-TIME REAL DATA (PASCA-DATASET UTAMA) ===")
    print(f"Periode Sampel Baru : {min(r['date'] for r in records)} s/d {max(r['date'] for r in records)}")
    print(f"Total Sampel        : {n} hari-emiten")
    print(f"Actual BUY Rate     : {base_buy:.1%}")
    print(f"Akurasi Headline+Isi: {acc_full:.1%} ({sum(r['correct_full'] for r in records)}/{n})")
    print(f"Akurasi Head-Only   : {acc_head:.1%} ({sum(r['correct_head'] for r in records)}/{n})")
    print(f"Gain Isi Berita     : {acc_full - acc_head:+.1%}")
    print(f"Akurasi Saat Rule Aktif ({len(fired_only)}/{n}): {acc_fired:.1%}")

    print("\nRincian per Ticker:")
    for tk in FEATURED_TICKERS:
        sub = [r for r in records if r["ticker"] == tk]
        if sub:
            af = sum(r["correct_full"] for r in sub) / len(sub)
            ah = sum(r["correct_head"] for r in sub) / len(sub)
            print(f"  {tk:8s}: n={len(sub):2d} | Full={af:.1%} | Head={ah:.1%}")


if __name__ == "__main__":
    run_live_oot()
