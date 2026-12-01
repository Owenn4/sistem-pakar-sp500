"""
Eksperimen: apakah Time-Decay & Penyelarasan Jam Bursa (pre-market / intraday / after-hours)
menaikkan akurasi prediksi arah close(t) -> close(t+1)?

Varian yang dibandingkan pada sampel hari bursa yang SAMA dengan dataset utama:
  BASE   : perilaku lama (semua berita [t-3, t] berbobot sama)
  ALIGN  : semua berita s/d akhir hari t, after-hours t berbobot penuh, sisanya meluruh
  STRICT : sama seperti ALIGN tetapi berita setelah 16:00 hari t DIBUANG
           (hanya informasi yang benar-benar ada saat harga close t terbentuk)

Parameter (w_same, decay) dipilih lewat grid search HANYA pada split train (60% kronologis awal),
lalu dilaporkan pada split test (40% akhir).

Uji kebocoran: return t+1 dipecah menjadi
  gap      = open(t+1) / close(t) - 1   (tidak bisa diperdagangkan dari close t)
  intraday = close(t+1) / open(t+1) - 1 (bisa diperdagangkan jika masuk saat open t+1)
"""

import itertools
import os
import sys
from typing import Any, Dict, List, Optional

import numpy as np

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))

from build_indo_2y_dataset import _load_or_scrape_real_news, _load_price_frames  # noqa: E402
import expert_system.fuzzification as fuzz_mod  # noqa: E402
from expert_system.fuzzification import fuzzify, make_facts  # noqa: E402
from expert_system.indo_market import FEATURED_TICKERS  # noqa: E402
from expert_system.inference import infer  # noqa: E402
from expert_system.market_hours import annotate_articles, session_counts, time_weight  # noqa: E402
from expert_system.nlp import analyze_article_headline_vs_body as _orig_analyze_article  # noqa: E402

_NLP_CACHE: Dict[tuple, Dict[str, Any]] = {}


def _cached_analyze_article(
    headline: str,
    body: str = "",
    source: str = "Media Finansial",
    url: str = "",
    published_at: str = "",
    scope: str = "MACRO_IHSG",
) -> Dict[str, Any]:
    key = (headline, body, source, scope)
    cached = _NLP_CACHE.get(key)
    if cached is None:
        cached = _orig_analyze_article(
            headline=headline,
            body=body,
            source=source,
            url=url,
            published_at=published_at,
            scope=scope,
        )
        _NLP_CACHE[key] = cached
    return dict(cached)


fuzz_mod.analyze_article_headline_vs_body = _cached_analyze_article

# Dataset utama saat ini memakai semua hari yang tersedia (373 sampel); samakan dengan --per-ticker
TARGET_PER_TICKER = int(sys.argv[sys.argv.index("--per-ticker") + 1]) if "--per-ticker" in sys.argv else 999


def build_samples() -> List[Dict[str, Any]]:
    frames = _load_price_frames()
    news = _load_or_scrape_real_news(frames, refresh=False, target_per_ticker=TARGET_PER_TICKER)
    samples: List[Dict[str, Any]] = []
    for tk in FEATURED_TICKERS:
        df = frames[tk]
        df["Next_Open"] = df["Open"].shift(-1)
        trading_days = [d.strftime("%Y-%m-%d") for d in df.index]
        valid_df = df.iloc[22:-4]
        date_to_row = {idx.strftime("%Y-%m-%d"): row for idx, row in valid_df.iterrows()}
        avail = sorted(d for d in news.get(tk, {}) if d in date_to_row)
        if len(avail) > TARGET_PER_TICKER:
            idxs = np.linspace(0, len(avail) - 1, TARGET_PER_TICKER, dtype=int)
            avail = [avail[i] for i in idxs]
        for d in avail:
            row = date_to_row[d]
            close_t = float(row["Close"])
            ann_default = annotate_articles(news[tk][d], d, trading_days)
            samples.append(
                {
                    "ticker": tk,
                    "date": d,
                    "trading_days": trading_days,
                    "articles": news[tk][d],
                    "ann_base": ann_default,
                    "has_ah": any(a["absorption_lag"] < 0 for a in ann_default),
                    "sessions": session_counts(ann_default),
                    "trend": float(row["Trend_MA20"]),
                    "vol": float(row["Vol20"]),
                    "rsi": float(row["RSI14"]),
                    "y": 1 if float(row["Next_Return"]) >= 0 else 0,
                    "y_gap": 1 if float(row["Next_Open"]) >= close_t else 0,
                    "y_intraday": 1 if float(row["Next_Close"]) >= float(row["Next_Open"]) else 0,
                }
            )
    samples.sort(key=lambda s: (s["date"], s["ticker"]))
    split = int(len(samples) * 0.60)
    for i, s in enumerate(samples):
        s["split"] = "train" if i < split else "test"
    return samples


def predict(samples: List[Dict[str, Any]], mode: str, w_same: float = 1.0, decay: float = 0.0) -> List[int]:
    preds: List[Optional[int]] = [None] * len(samples)
    prev: Dict[str, float] = {}
    # prev_sent dirantai per ticker secara kronologis (sama seperti builder utama)
    order = sorted(range(len(samples)), key=lambda i: (samples[i]["ticker"], samples[i]["date"]))
    for i in order:
        s = samples[i]
        if mode == "BASE":
            arts = s["articles"]
        else:
            cutoff = (mode == "STRICT")
            arts = []
            for a in s["ann_base"]:
                lag = a["absorption_lag"]
                if cutoff and lag < 0:
                    continue
                b = dict(a)
                b["time_weight"] = round(time_weight(lag, a["session"], 1.0, w_same, decay), 4)
                arts.append(b)
        facts = make_facts(arts, trend=s["trend"], vol=s["vol"],
                           prev_sent=prev.get(s["ticker"], 0.0), rsi=s["rsi"], ticker=s["ticker"])
        prev[s["ticker"]] = facts["sent_effective"]
        dec, _, _, _ = infer(fuzzify(facts), facts)
        preds[i] = 1 if dec == "BUY" else 0
    return preds  # type: ignore[return-value]


def acc(samples, preds, split=None, label="y", mask=None) -> float:
    idx = [i for i, s in enumerate(samples)
           if (split is None or s["split"] == split) and (mask is None or mask(s))]
    if not idx:
        return float("nan")
    return float(np.mean([preds[i] == samples[i][label] for i in idx]))


def has_after_hours_t(s) -> bool:
    return bool(s.get("has_ah"))


def main() -> None:
    samples = build_samples()
    n_tr = sum(s["split"] == "train" for s in samples)
    print(f"Sampel: {len(samples)} (train {n_tr}, test {len(samples) - n_tr})")

    all_sessions: Dict[str, int] = {}
    for s in samples:
        for k, v in s["sessions"].items():
            all_sessions[k] = all_sessions.get(k, 0) + v
    n_ah = sum(has_after_hours_t(s) for s in samples)
    print(f"Distribusi sesi artikel: {all_sessions}")
    print(f"Hari dengan berita after-hours t (>=16:00 pada hari t): {n_ah}/{len(samples)}\n")

    base = predict(samples, "BASE")
    results = [("BASE", None, None, base)]

    grid_same = [0.25, 0.5, 0.75, 1.0]
    grid_decay = [0.0, 0.35, 0.7, 1.4]
    for mode in ("ALIGN", "STRICT"):
        best = None
        default = None
        for ws, dc in itertools.product(grid_same, grid_decay):
            p = predict(samples, mode, ws, dc)
            if ws == 0.5 and dc == 0.7:
                default = p
            a_tr = acc(samples, p, "train")
            if best is None or a_tr > best[0]:
                best = (a_tr, ws, dc, p)
        results.append((f"{mode} default", 0.5, 0.7, default))
        results.append((f"{mode} tuned", best[1], best[2], best[3]))

    print(f"{'Varian':<16}{'w_same':>7}{'decay':>7}{'ALL':>8}{'TRAIN':>8}{'TEST':>8}"
          f"{'gap':>8}{'intra':>8}{'AH-days':>9}")
    for name, ws, dc, p in results:
        print(f"{name:<16}{'' if ws is None else ws:>7}{'' if dc is None else dc:>7}"
              f"{acc(samples, p):>8.3f}{acc(samples, p, 'train'):>8.3f}{acc(samples, p, 'test'):>8.3f}"
              f"{acc(samples, p, label='y_gap'):>8.3f}{acc(samples, p, label='y_intraday'):>8.3f}"
              f"{acc(samples, p, mask=has_after_hours_t):>9.3f}")

    # Uji langsung hipotesis: apakah sentimen berita after-hours lebih prediktif daripada berita
    # yang sudah tercermin di close t? (hit-rate tanda sentimen vs arah t+1, hanya artikel non-netral)
    groups = {"after_hours_t (lag -1)": [], "absorbed_t (lag 0)": [], "older (lag>=1)": []}
    for s in samples:
        for a in s["ann_base"]:
            sc = _cached_analyze_article(a["headline"], a.get("body", ""), a.get("source", ""), scope=a.get("scope", "MACRO_IHSG"))["effective_score"]
            if abs(sc) < 0.03:
                continue
            key = ("after_hours_t (lag -1)" if a["absorption_lag"] < 0
                   else "absorbed_t (lag 0)" if a["absorption_lag"] == 0 else "older (lag>=1)")
            sign = 1 if sc > 0 else 0
            groups[key].append((sign == s["y"], sign == s["y_gap"], sign == s["y_intraday"]))
    print("\nHit-rate tanda sentimen per-artikel (close->close | gap close->open | intraday open->close t+1):")
    for k, v in groups.items():
        if v:
            h = np.mean(v, axis=0)
            print(f"  {k:<24} n={len(v):>4}  c2c={h[0]:.3f}  gap={h[1]:.3f}  intra={h[2]:.3f}"
                  f"  (SE +/-{(0.25 / len(v)) ** 0.5:.3f})")

    n_test = len(samples) - n_tr
    se = (0.25 / n_test) ** 0.5
    print(f"\nStandard error akurasi pada test (n={n_test}): +/-{se:.3f} (95% CI ~ +/-{1.96 * se:.3f})")


if __name__ == "__main__":
    main()
