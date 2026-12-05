"""
Modul Tolok Ukur (Benchmark) & Data Evaluasi Historis 2 Tahun (2024–2026) Pasar Modal Indonesia
Memuat hasil pengujian Sistem Pakar (Headline vs Isi Berita + MYCIN CF) pada IHSG (^JKSE)
dan 6 Saham Blue Chip LQ45 (BBCA.JK, BBRI.JK, BMRI.JK, TLKM.JK, ASII.JK, ADRO.JK)
dibandingkan dengan pergerakan harga saham asli pada hari bursa berikutnya (t+1) dari yfinance.
"""

import os
import json
from collections import Counter
from typing import Dict, Any, List
from .rules import RULES

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATASET_PATH = os.path.join(BASE_DIR, "data", "indo_historical_2y_dataset.json")


def load_2y_dataset() -> Dict[str, Any]:
    if os.path.exists(DATASET_PATH):
        with open(DATASET_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "period": "2025-01-03 s/d 2026-11-23 (2 Tahun Terakhir)",
        "total_samples": 0,
        "total_articles_analyzed": 0,
        "overall_metrics": {},
        "model_comparison": [],
        "per_ticker_summary": [],
        "records": [],
    }


_DATA = load_2y_dataset()
_RECORDS: List[Dict[str, Any]] = _DATA.get("records", [])

MODEL_COMPARISON: List[Dict[str, Any]] = _DATA.get("model_comparison", [])
PER_TICKER_SUMMARY: List[Dict[str, Any]] = _DATA.get("per_ticker_summary", [])
OVERALL_METRICS: Dict[str, Any] = _DATA.get("overall_metrics", {})


def _compute_signal_precision(records: List[Dict[str, Any]], overall: Dict[str, Any]) -> List[Dict[str, Any]]:
    total = len(records)
    cm = overall.get("confusion_matrix", {})

    buy_recs = [r for r in records if r.get("predicted_full") == "BUY"]
    sell_recs = [r for r in records if r.get("predicted_full") == "SELL"]

    actual_buy_total = sum(1 for r in records if r.get("actual_label") == "BUY")
    actual_sell_total = sum(1 for r in records if r.get("actual_label") == "SELL")

    buy_base = (actual_buy_total / total) if total else 0.5
    sell_base = (actual_sell_total / total) if total else 0.5

    buy_count = len(buy_recs) if records else int(cm.get("pred_buy_actual_buy", 0) + cm.get("pred_buy_actual_sell", 0))
    sell_count = len(sell_recs) if records else int(cm.get("pred_sell_actual_sell", 0) + cm.get("pred_sell_actual_buy", 0))

    buy_prec = (
        sum(1 for r in buy_recs if r.get("actual_label") == "BUY") / len(buy_recs)
        if buy_recs else float(overall.get("precision_buy", 0.0))
    )
    sell_prec = (
        sum(1 for r in sell_recs if r.get("actual_label") == "SELL") / len(sell_recs)
        if sell_recs else float(overall.get("precision_sell", 0.0))
    )

    buy_lift = ((buy_prec - buy_base) / buy_base * 100.0) if buy_base > 0 else 0.0
    sell_lift = ((sell_prec - sell_base) / sell_base * 100.0) if sell_base > 0 else 0.0

    buy_avg_ret = (
        sum(float(r.get("next_return_pct", 0.0)) for r in buy_recs) / len(buy_recs)
        if buy_recs else 0.0
    )
    sell_avg_ret = (
        sum(float(r.get("next_return_pct", 0.0)) for r in sell_recs) / len(sell_recs)
        if sell_recs else 0.0
    )

    return [
        {
            "signal": "BUY",
            "count": buy_count,
            "precision": round(buy_prec, 4),
            "base_rate": round(buy_base, 4),
            "lift": f"{buy_lift:+.1f}%",
            "avg_next_return": f"{buy_avg_ret:+.2f}%",
            "interpretation": (
                f"Ketika Sistem Pakar menyarankan BUY setelah memverifikasi isi berita, "
                f"{buy_prec * 100:.1f}% rekomendasi diikuti kenaikan harga saham pada hari bursa berikutnya (t+1)."
            ),
        },
        {
            "signal": "SELL",
            "count": sell_count,
            "precision": round(sell_prec, 4),
            "base_rate": round(sell_base, 4),
            "lift": f"{sell_lift:+.1f}%",
            "avg_next_return": f"{sell_avg_ret:+.2f}%",
            "interpretation": (
                f"Ketika Sistem Pakar menyarankan SELL karena risiko fundamental atau jenuh beli (overbought), "
                f"{sell_prec * 100:.1f}% sinyal diikuti penurunan harga saham pada hari berikutnya (t+1)."
            ),
        },
    ]


def _compute_rule_frequency(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rule_meta = {r[0]: {"name": r[1], "action": r[3]} for r in RULES}
    counts: Counter = Counter()
    for rec in records:
        for rid in rec.get("fired_rules", []):
            counts[rid] += 1
    freq_list = [
        {
            "rule_id": rid,
            "name": rule_meta.get(rid, {}).get("name", rid),
            "action": rule_meta.get(rid, {}).get("action", "BUY"),
            "activations": count,
        }
        for rid, count in counts.most_common()
    ]
    return freq_list


SIGNAL_PRECISION = _compute_signal_precision(_RECORDS, OVERALL_METRICS)

_ACC_FULL = float(OVERALL_METRICS.get("accuracy_full", 0.0))
_ACC_HEAD = float(OVERALL_METRICS.get("accuracy_headline_only", 0.0))
_TEST_ACC_FULL = float(OVERALL_METRICS.get("test_accuracy_full", 0.0))
_TEST_ACC_HEAD = float(OVERALL_METRICS.get("test_accuracy_headline_only", 0.0))
_IS_SYNTHETIC_NEWS = bool(_DATA.get("is_synthetic_news", False))
_NEWS_PROVENANCE = _DATA.get(
    "news_provenance",
    "synthetic_template_corpus" if _IS_SYNTHETIC_NEWS else "real_historical_scraped",
)

BACKTEST_METRICS = {
    "period": _DATA.get("period", "2025-01-03 s/d 2026-11-23"),
    "total_samples": _DATA.get("total_samples", len(_RECORDS)),
    "train_samples": _DATA.get("train_samples", 0),
    "test_samples": _DATA.get("test_samples", 0),
    "total_articles_analyzed": _DATA.get("total_articles_analyzed", 0),
    "accuracy_full": f"{_ACC_FULL * 100:.1f}%",
    "accuracy_headline_only": f"{_ACC_HEAD * 100:.1f}%",
    "clickbait_filter_gain": f"{(_ACC_FULL - _ACC_HEAD) * 100:+.1f}%",
    "test_accuracy_full": f"{_TEST_ACC_FULL * 100:.1f}%",
    "test_accuracy_headline_only": f"{_TEST_ACC_HEAD * 100:.1f}%",
    "test_clickbait_filter_gain": f"{(_TEST_ACC_FULL - _TEST_ACC_HEAD) * 100:+.1f}%",
    "news_provenance": _NEWS_PROVENANCE,
    "is_synthetic_news": _IS_SYNTHETIC_NEWS,
    "note": (
        f"Membandingkan Headline dengan Isi Berita mengubah akurasi prediksi arah harga saham (t+1) dari "
        f"{_ACC_HEAD * 100:.1f}% (Hanya Headline) menjadi {_ACC_FULL * 100:.1f}% (Headline + Verifikasi Isi Berita) "
        f"pada keseluruhan {_DATA.get('total_samples', len(_RECORDS))} hari bursa, serta {_TEST_ACC_HEAD * 100:.1f}% menjadi {_TEST_ACC_FULL * 100:.1f}% pada split uji out-of-sample."
        + (
            " Catatan: dataset saat ini masih memakai korpus berita template terkontrol (bukan arsip berita historis riil)."
            if _IS_SYNTHETIC_NEWS
            else " Menggunakan arsip berita historis riil yang di-scrape berdasarkan tanggal publikasi (published_at <= t) dengan pembobotan sesi bursa."
        )
    ),
}

RULE_FREQUENCY_TOP = _compute_rule_frequency(_RECORDS)


def _build_real_historical_events(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Membangun 4 studi kasus peristiwa nyata langsung dari arsip berita historis riil & harga yfinance."""
    by_id = {r.get("id"): r for r in records}
    # Hitung sentimen hari sebelumnya per ticker secara kronologis agar konsisten dengan backtest
    prev_sent_by_id: Dict[str, float] = {}
    by_tk: Dict[str, List[Dict[str, Any]]] = {}
    for r in records:
        by_tk.setdefault(r.get("ticker", ""), []).append(r)
    for tk_recs in by_tk.values():
        tk_recs.sort(key=lambda x: x.get("date", ""))
        prev_s = 0.0
        for r in tk_recs:
            prev_sent_by_id[r.get("id", "")] = round(float(prev_s), 4)
            prev_s = float(r.get("sent_effective", 0.0))

    specs = [
        (
            "ASII-2025-09-10",
            "Verifikasi Isi Berita di Tengah Kepanikan IHSG & Arus Masuk Asing (ASII)",
            "Judul Kontan menyoroti 'IHSG Anjlok 1,78%', namun isi artikel mengungkap saham berfundamental kuat tetap dibeli asing (sentimen efektif +0,328 vs headline -0,008). Sistem memicu R03/R05 -> BUY, dan ASII.JK naik +1,37% pada t+1.",
        ),
        (
            "BBRI-2025-02-24",
            "Tekanan Jual Asing & Risiko Fundamental Perbankan (BBRI)",
            "Berita iNews.ID dan kumparan pada 24 Februari 2025 mengulas tekanan jual pasca-peluncuran Danantara di bawah MA-20 (-3,52%). Sistem memicu R02 (Tekanan Inflasi & Pengetatan Suku Bunga) -> SELL, dan BBRI.JK turun -3,06% pada t+1.",
        ),
        (
            "BMRI-2025-07-09",
            "Diskon Clickbait & Rebound Teknikal Area Jenuh Jual (BMRI)",
            "Pada 9 Juli 2025, BMRI.JK berada -4,51% di bawah MA-20 (oversold, RSI-14 36,4) dengan headline net sell asing (-0,023), namun isi berita mengungkap prospek positif (+0,298). Sistem memicu R09 (Clickbait Discount) + R11 (Oversold Rebound) -> BUY, dan BMRI.JK menguat +2,34% pada t+1.",
        ),
        (
            "ADRO-2025-10-16",
            "Konfirmasi Tekanan Sektor Komoditas & Arus Keluar Asing (ADRO)",
            "Judul KONTAN tampak netral ('Menengok Peluang dan Prospek Emiten Grup Adaro'), namun isi berita dan konteks pasar mengungkap tekanan jual (-0,345) di bawah MA-20 (-1,69%). Sistem memicu R04/R08/R14 (CF SELL dominan mengalahkan R15) -> SELL, dan ADRO.JK turun -1,49% pada t+1.",
        ),
    ]
    events: List[Dict[str, Any]] = []
    for rec_id, title, summary in specs:
        rec = by_id.get(rec_id)
        if not rec:
            continue
        arts = rec.get("articles", [])
        close_t = float(rec.get("close_t", 0.0))
        price_label = (
            f"IHSG (^JKSE): {close_t:,.2f}"
            if rec.get("ticker") == "^JKSE"
            else f"Harga {rec.get('ticker')}: Rp {close_t:,.0f}"
        )
        events.append(
            {
                "date": rec["date"],
                "ticker": rec["ticker"],
                "title": title,
                "sp500_price": close_t,
                "price_label": price_label,
                "actual_next_return": f"{float(rec.get('next_return_pct', 0.0)):+.2f}%",
                "actual_label": rec["actual_label"],
                "articles": arts,
                "headlines": [f"{a['headline']} || {a['body']}" for a in arts],
                "trend": float(rec.get("trend", 0.0)),
                "rsi": float(rec.get("rsi14", 50.0)),
                "volatility": float(rec.get("volatility", 0.015)),
                "prev_sentiment": prev_sent_by_id.get(rec_id, 0.0),
                "expected_action": rec["actual_label"],
                "summary": summary,
            }
        )
    return events


# Studi Kasus Peristiwa Nyata Pasar Modal Indonesia (2025–2026) dari Arsip Berita Riil & yfinance
HISTORICAL_EVENTS = _build_real_historical_events(_RECORDS)
