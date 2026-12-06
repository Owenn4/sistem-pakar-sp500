"""
Revisi-3, Tahap 0 + Tahap 1: evaluasi beku dan kalibrasi ulang Certainty Factor.

Tahap 0 (protokol evaluasi):
  - Memakai record yang SUDAH ADA di data/indo_historical_2y_dataset.json (2.650 sampel),
    tanpa scraping dan tanpa unduh ulang harga, sehingga sampel identik sebelum vs sesudah.
  - Urut kronologis (date, ticker), lalu dibagi:
        tuning   : 0%  - 55%   (kalibrasi CF kandidat)
        validasi : 55% - 70%   (memilih skema CF & gerbang keputusan)
        uji      : 70% - 100%  (dipakai SEKALI untuk angka akhir)
    Latih (tuning + validasi) = 70%, uji = 30%.
  - Melaporkan interval kepercayaan Wilson 95% dan uji binomial satu sisi terhadap 50%.

Tahap 1 (kalibrasi CF):
  - Presisi aturan di data latih dihaluskan Laplace: p = (benar + 3) / (menyala + 6).
  - Skema kandidat:
        laplace_pos : CF = clip(p, 0.35, 0.85)   -> metode lama (baseline)
        signed      : CF = 2 * (p - 0.5)          -> CF negatif bila aturan lebih sering salah
        drop        : CF = max(2 * (p - 0.5), 0)  -> aturan yang lebih sering salah dinonaktifkan
  - Skema dan gerbang (MIN_CF, MIN_MARGIN) dipilih berdasarkan akurasi validasi.
    CF akhir di-fit ulang pada seluruh data latih (70%), lalu diuji sekali pada data uji.

Pemakaian:
  python scripts/evaluate_revisi3.py           # laporan saja
  python scripts/evaluate_revisi3.py --apply   # tulis prediksi & metrik baru ke dataset
"""

import argparse
import json
import math
import os
import sys
from typing import Any, Dict, List, Tuple

import numpy as np

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

from expert_system.fuzzification import fuzzify, make_facts  # noqa: E402
from expert_system.inference import infer  # noqa: E402
from expert_system.rules import RULES  # noqa: E402

DATASET_PATH = os.path.join(BASE_DIR, "data", "indo_historical_2y_dataset.json")
REPORT_PATH = os.path.join(BASE_DIR, "data", "revisi3_evaluation.json")

TUNE_FRAC = 0.55
TRAIN_FRAC = 0.70
LAPLACE_K = 6.0

BASELINE_GATES = (0.25, 0.05)
SIGNED_GATES = [(c, m) for c in (0.0, 0.03, 0.06) for m in (0.0, 0.02, 0.05)]

RULE_ACTION = {r[0]: r[3] for r in RULES}


# ---------------------------------------------------------------------------
# Statistik
# ---------------------------------------------------------------------------
def wilson_ci(k: int, n: int, z: float = 1.96) -> Tuple[float, float]:
    if n == 0:
        return 0.0, 0.0
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return centre - half, centre + half


def binom_p_greater(k: int, n: int) -> float:
    """P(X >= k) untuk X ~ Binomial(n, 0.5)."""
    if n == 0:
        return 1.0
    log_half_n = n * math.log(0.5)
    total = 0.0
    for i in range(k, n + 1):
        total += math.exp(math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) + log_half_n)
    return min(1.0, total)


def macro_f1(y_true: List[str], y_pred: List[str]) -> float:
    f1s = []
    for lab in ("BUY", "SELL"):
        tp = sum(1 for t, p in zip(y_true, y_pred) if t == lab and p == lab)
        fp = sum(1 for t, p in zip(y_true, y_pred) if t != lab and p == lab)
        fn = sum(1 for t, p in zip(y_true, y_pred) if t == lab and p != lab)
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1s.append(2 * prec * rec / (prec + rec) if prec + rec else 0.0)
    return float(np.mean(f1s))


def summarize(y_true: List[str], y_pred: List[str]) -> Dict[str, Any]:
    n = len(y_true)
    k = sum(1 for t, p in zip(y_true, y_pred) if t == p)
    lo, hi = wilson_ci(k, n)
    return {
        "n": n,
        "correct": k,
        "accuracy": round(k / n, 4) if n else 0.0,
        "ci95": [round(lo, 4), round(hi, 4)],
        "p_value_vs_50": round(binom_p_greater(k, n), 4),
        "macro_f1": round(macro_f1(y_true, y_pred), 4),
        "pred_buy_share": round(sum(p == "BUY" for p in y_pred) / n, 4) if n else 0.0,
    }


# ---------------------------------------------------------------------------
# Fakta (dihitung sekali, lalu dipakai ulang untuk semua konfigurasi)
# ---------------------------------------------------------------------------
def build_fact_cache(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Menghitung ulang fakta numerik & linguistik per record, rantai prev_sent per ticker kronologis."""
    order: Dict[str, List[int]] = {}
    for i, r in enumerate(records):
        order.setdefault(r["ticker"], []).append(i)

    cache: List[Dict[str, Any]] = [None] * len(records)  # type: ignore[list-item]
    for tk, idxs in order.items():
        idxs.sort(key=lambda i: records[i]["date"])
        prev_full = 0.0
        prev_head = 0.0
        for i in idxs:
            r = records[i]
            arts = r["articles"]
            facts_full = make_facts(arts, trend=r["trend"], vol=r["volatility"],
                                    prev_sent=prev_full, rsi=r["rsi14"], ticker=tk, ma20_50=r.get("ma20_50", 0.0))
            prev_full = facts_full["sent_effective"]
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
                for a in arts
            ]
            facts_head = make_facts(head_items, trend=r["trend"], vol=r["volatility"],
                                    prev_sent=prev_head, rsi=r["rsi14"], ticker=tk, ma20_50=r.get("ma20_50", 0.0))
            prev_head = facts_head["sent_effective"]
            cache[i] = {
                "facts_full": facts_full,
                "lf_full": fuzzify(facts_full),
                "facts_head": facts_head,
                "lf_head": fuzzify(facts_head),
            }
    return cache


def fired_ids(lf: Dict[str, str]) -> List[str]:
    return [r[0] for r in RULES if r[2](lf)]


# ---------------------------------------------------------------------------
# Kalibrasi CF
# ---------------------------------------------------------------------------
def rule_precision(records, cache, idxs) -> Dict[str, Tuple[int, int]]:
    stats = {r[0]: [0, 0] for r in RULES}
    for i in idxs:
        actual = records[i]["actual_label"]
        for rid in cache[i]["fired_full"]:
            stats[rid][0] += 1
            if RULE_ACTION[rid] == actual:
                stats[rid][1] += 1
    return {rid: (v[0], v[1]) for rid, v in stats.items()}


def calibrate(stats: Dict[str, Tuple[int, int]], scheme: str) -> Dict[str, float]:
    out: Dict[str, float] = {}
    for rid, (n, k) in stats.items():
        p = (k + LAPLACE_K * 0.5) / (n + LAPLACE_K)
        if scheme == "laplace_pos":
            cf = min(0.85, max(0.35, p))
        elif scheme == "signed":
            cf = 2.0 * (p - 0.5)
        elif scheme == "drop":
            cf = max(0.0, 2.0 * (p - 0.5))
        else:
            raise ValueError(scheme)
        out[rid] = round(cf, 2)
    return out


def predict(cache, idxs, cfs, gates, variant="full") -> List[Tuple[str, Dict[str, float], list, dict]]:
    res = []
    for i in idxs:
        c = cache[i]
        lf, facts = (c["lf_full"], c["facts_full"]) if variant == "full" else (c["lf_head"], c["facts_head"])
        res.append(infer(lf, facts, rule_cfs=cfs, min_cf=gates[0], min_margin=gates[1]))
    return res


def accuracy_of(records, idxs, preds) -> float:
    return sum(1 for i, p in zip(idxs, preds) if records[i]["actual_label"] == p[0]) / len(idxs)


# ---------------------------------------------------------------------------
# Machine learning pembanding (dilatih ulang pada split 70:30)
# ---------------------------------------------------------------------------
def ml_baselines(train_recs, test_recs) -> Dict[str, Dict[str, float]]:
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import accuracy_score, f1_score
    from sklearn.preprocessing import StandardScaler

    def doc(r):
        return " ".join(f"{a['headline']} {a['body']}" for a in r["articles"])

    def num(r):
        return [r["sent_effective"], r["sent_headline_only"], r["trend"], r["rsi14"] / 100.0, r["volatility"]]

    tfidf = TfidfVectorizer(max_features=120, ngram_range=(1, 2), min_df=2)
    Xtr_t = tfidf.fit_transform([doc(r) for r in train_recs]).toarray()
    Xte_t = tfidf.transform([doc(r) for r in test_recs]).toarray()
    sc = StandardScaler()
    Xtr = np.hstack([sc.fit_transform(np.array([num(r) for r in train_recs])), Xtr_t])
    Xte = np.hstack([sc.transform(np.array([num(r) for r in test_recs])), Xte_t])
    ytr = np.array([1 if r["actual_label"] == "BUY" else 0 for r in train_recs])
    yte = np.array([1 if r["actual_label"] == "BUY" else 0 for r in test_recs])

    out = {}
    for name, model in (
        ("lr", LogisticRegression(max_iter=1000, C=0.5, random_state=42)),
        ("rf", RandomForestClassifier(n_estimators=150, max_depth=4, random_state=42)),
    ):
        model.fit(Xtr, ytr)
        yp = model.predict(Xte)
        out[name] = {
            "accuracy": round(float(accuracy_score(yte, yp)), 4),
            "macro_f1": round(float(f1_score(yte, yp, average="macro")), 4),
        }
    return out


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main(apply: bool) -> None:
    with open(DATASET_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    records: List[Dict[str, Any]] = sorted(data["records"], key=lambda r: (r["date"], r["ticker"]))
    n = len(records)
    i_tune, i_train = int(n * TUNE_FRAC), int(n * TRAIN_FRAC)
    tune, val, train, test = (list(range(0, i_tune)), list(range(i_tune, i_train)),
                              list(range(0, i_train)), list(range(i_train, n)))
    print(f"Total {n} | tuning {len(tune)} | validasi {len(val)} | latih {len(train)} | uji {len(test)}")
    print(f"Periode uji: {records[i_train]['date']} s/d {records[-1]['date']}")

    print("Menghitung ulang fakta untuk semua record...")
    cache = build_fact_cache(records)
    for c in cache:
        c["fired_full"] = fired_ids(c["lf_full"])

    # Pemeriksaan reproduksibilitas: aturan & CF yang sedang berlaku vs prediksi tersimpan
    cur = predict(cache, range(n), None, BASELINE_GATES)
    match = sum(1 for r, p in zip(records, cur) if r.get("predicted_full") == p[0]) / n
    print(f"Reproduksi prediksi tersimpan dengan konfigurasi saat ini: {match:.1%}")

    # --- Seleksi skema pada validasi (CF di-fit pada tuning) ---
    stats_tune = rule_precision(records, cache, tune)
    candidates = [("laplace_pos", BASELINE_GATES)] + [(s, g) for s in ("drop", "signed") for g in SIGNED_GATES]
    print("\nSeleksi pada validasi (CF di-fit pada tuning):")
    selection = []
    for scheme, gates in candidates:
        cfs = calibrate(stats_tune, scheme)
        acc = accuracy_of(records, val, predict(cache, val, cfs, gates))
        selection.append({"scheme": scheme, "min_cf": gates[0], "min_margin": gates[1], "val_accuracy": round(acc, 4)})
        print(f"  {scheme:12} MIN_CF={gates[0]:.2f} MIN_MARGIN={gates[1]:.2f} -> val {acc:.1%}")
    # Urutan kandidat = urutan kesederhanaan; max() memilih yang pertama jika seri.
    best = max(selection, key=lambda s: s["val_accuracy"])
    best_gates = (best["min_cf"], best["min_margin"])
    print(f"Terpilih: {best['scheme']} MIN_CF={best_gates[0]} MIN_MARGIN={best_gates[1]} (val {best['val_accuracy']:.1%})")

    # --- Fit akhir pada seluruh latih (70%) ---
    stats_train = rule_precision(records, cache, train)
    cfs_base = calibrate(stats_train, "laplace_pos")
    cfs_new = calibrate(stats_train, best["scheme"])

    y_test = [records[i]["actual_label"] for i in test]
    y_train = [records[i]["actual_label"] for i in train]
    y_all = [r["actual_label"] for r in records]

    def evaluate(cfs, gates):
        full_all = predict(cache, range(n), cfs, gates, "full")
        head_all = predict(cache, range(n), cfs, gates, "head")
        pf = [p[0] for p in full_all]
        ph = [p[0] for p in head_all]
        return full_all, head_all, {
            "train_full": summarize(y_train, [pf[i] for i in train]),
            "test_full": summarize(y_test, [pf[i] for i in test]),
            "test_headline_only": summarize(y_test, [ph[i] for i in test]),
            "all_full": summarize(y_all, pf),
            "all_headline_only": summarize(y_all, ph),
            "test_no_rule_share": round(sum(1 for i in test if not full_all[i][2]) / len(test), 4),
        }

    _, _, m_base = evaluate(cfs_base, BASELINE_GATES)
    full_new, head_new, m_new = evaluate(cfs_new, best_gates)

    print("\n=== HASIL (split kronologis 70:30, data uji dipakai sekali) ===")
    for label, m in (("Sebelum (metode lama, fit 70%)", m_base), (f"Sesudah ({best['scheme']})", m_new)):
        t, h = m["test_full"], m["test_headline_only"]
        print(f"{label}")
        print(f"  Uji Full     : {t['accuracy']:.1%}  CI95 [{t['ci95'][0]:.1%}, {t['ci95'][1]:.1%}]  p={t['p_value_vs_50']:.3f}  F1={t['macro_f1']:.3f}")
        print(f"  Uji Headline : {h['accuracy']:.1%}  gain inovasi {t['accuracy'] - h['accuracy']:+.1%}")
        print(f"  Latih Full   : {m['train_full']['accuracy']:.1%} | hari tanpa aturan (uji) {m['test_no_rule_share']:.0%}")

    print("\nCF akhir per aturan (fit pada 70% latih):")
    for rid in RULE_ACTION:
        nf, k = stats_train[rid]
        print(f"  {rid} {RULE_ACTION[rid]:4} menyala={nf:4} presisi={k / nf if nf else float('nan'):.1%}  CF lama={cfs_base[rid]:.2f}  CF baru={cfs_new[rid]:+.2f}")

    report = {
        "protocol": {
            "total": n, "tuning": len(tune), "validation": len(val), "train": len(train), "test": len(test),
            "split": "kronologis 55/15/30 (latih 70 : uji 30)",
            "test_period": [records[i_train]["date"], records[-1]["date"]],
            "laplace_k": LAPLACE_K,
            "reproduction_rate_current_config": round(match, 4),
        },
        "selection_on_validation": selection,
        "chosen": {"scheme": best["scheme"], "min_cf": best_gates[0], "min_margin": best_gates[1]},
        "rule_stats_train": {rid: {"fired": v[0], "correct": v[1]} for rid, v in stats_train.items()},
        "cf_before": cfs_base,
        "cf_after": cfs_new,
        "metrics_before": m_base,
        "metrics_after": m_new,
    }
    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f"\nLaporan disimpan: {REPORT_PATH}")

    if apply:
        apply_to_dataset(data, records, train, test, full_new, head_new, m_new)


def apply_to_dataset(data, records, train, test, full_preds, head_preds, m) -> None:
    for idx, (r, pf, ph) in enumerate(zip(records, full_preds, head_preds)):
        dec, cf, fired, trace = pf
        r["predicted_full"] = dec
        r["predicted_headline_only"] = ph[0]
        r["cf_buy"] = round(cf["BUY"], 3)
        r["cf_sell"] = round(cf["SELL"], 3)
        r["fired_rules"] = [x["id"] for x in fired]
        r["primary_reason"] = trace["primary_reasons"][0] if trace["primary_reasons"] else trace["resolution_reason"]
        r["correct_full"] = dec == r["actual_label"]
        r["correct_headline_only"] = ph[0] == r["actual_label"]
        r["split"] = "train" if idx < len(train) else "test"

    def cm(idxs):
        rs = [records[i] for i in idxs]
        return {
            "pred_buy_actual_buy": sum(1 for r in rs if r["predicted_full"] == "BUY" and r["actual_label"] == "BUY"),
            "pred_sell_actual_buy": sum(1 for r in rs if r["predicted_full"] == "SELL" and r["actual_label"] == "BUY"),
            "pred_buy_actual_sell": sum(1 for r in rs if r["predicted_full"] == "BUY" and r["actual_label"] == "SELL"),
            "pred_sell_actual_sell": sum(1 for r in rs if r["predicted_full"] == "SELL" and r["actual_label"] == "SELL"),
        }

    def prec(idxs, lab):
        rs = [records[i] for i in idxs if records[i]["predicted_full"] == lab]
        return round(sum(1 for r in rs if r["actual_label"] == lab) / len(rs), 4) if rs else 0.0

    all_idx = list(range(len(records)))
    ml = ml_baselines([records[i] for i in train], [records[i] for i in test])

    data["records"] = records
    data["train_samples"] = len(train)
    data["test_samples"] = len(test)
    data["overall_metrics"] = {
        "accuracy_full": m["all_full"]["accuracy"],
        "macro_f1_full": m["all_full"]["macro_f1"],
        "precision_buy": prec(all_idx, "BUY"),
        "precision_sell": prec(all_idx, "SELL"),
        "accuracy_headline_only": m["all_headline_only"]["accuracy"],
        "macro_f1_headline_only": m["all_headline_only"]["macro_f1"],
        "test_accuracy_full": m["test_full"]["accuracy"],
        "test_macro_f1_full": m["test_full"]["macro_f1"],
        "test_precision_buy": prec(test, "BUY"),
        "test_precision_sell": prec(test, "SELL"),
        "test_accuracy_headline_only": m["test_headline_only"]["accuracy"],
        "test_macro_f1_headline_only": m["test_headline_only"]["macro_f1"],
        "test_ci95_full": m["test_full"]["ci95"],
        "test_p_value_vs_50_full": m["test_full"]["p_value_vs_50"],
        "confusion_matrix": cm(all_idx),
        "test_confusion_matrix": cm(test),
    }
    data["model_comparison"] = [
        {
            "model": "Baseline: Sistem Pakar (Hanya Headline)",
            "accuracy": round(m["test_headline_only"]["accuracy"], 3),
            "macro_f1": round(m["test_headline_only"]["macro_f1"], 3),
            "type": "Tanpa Verifikasi Isi Berita (Out-of-Sample Test)",
            "explainable": True,
            "description": "Hanya membaca judul berita pada split uji kronologis (30% terakhir).",
        },
        {
            "model": "Sistem Pakar Baru (Headline vs Isi Berita + MYCIN CF)",
            "accuracy": round(m["test_full"]["accuracy"], 3),
            "macro_f1": round(m["test_full"]["macro_f1"], 3),
            "type": "Expert System (FiGAS + Discrepancy + MYCIN, Out-of-Sample Test)",
            "explainable": True,
            "description": "17 Aturan IF-THEN Ber-Referensi (Regime-Aware) + CF MYCIN terkalibrasi pada 70% data latih.",
        },
        {
            "model": "Logistic Regression (TF-IDF + Teknikal)",
            "accuracy": round(ml["lr"]["accuracy"], 3),
            "macro_f1": round(ml["lr"]["macro_f1"], 3),
            "type": "Machine Learning Linear (Out-of-Sample Test)",
            "explainable": False,
            "description": "Klasifikasi biner linear dilatih pada 70% data awal dan diuji pada 30% data akhir.",
        },
        {
            "model": "Random Forest (150 Trees, TF-IDF + Teknikal)",
            "accuracy": round(ml["rf"]["accuracy"], 3),
            "macro_f1": round(ml["rf"]["macro_f1"], 3),
            "type": "Machine Learning Ensemble (Out-of-Sample Test)",
            "explainable": False,
            "description": "Ensemble pohon keputusan non-linear dilatih pada 70% data awal dan diuji pada 30% data akhir.",
        },
    ]
    summary = []
    for tk in dict.fromkeys(r["ticker"] for r in records):
        rs = [r for r in records if r["ticker"] == tk]
        af = float(np.mean([r["correct_full"] for r in rs]))
        ah = float(np.mean([r["correct_headline_only"] for r in rs]))
        buy = [r["next_return_pct"] for r in rs if r["predicted_full"] == "BUY"]
        sell = [r["next_return_pct"] for r in rs if r["predicted_full"] == "SELL"]
        summary.append({
            "ticker": tk, "code": rs[0]["code"], "name": rs[0]["name"], "samples": len(rs),
            "accuracy_full": round(af, 4), "accuracy_headline_only": round(ah, 4),
            "improvement_pct": round((af - ah) * 100.0, 1),
            "avg_next_return_on_buy": f"{np.mean(buy):+.2f}%" if buy else "0.00%",
            "avg_next_return_on_sell": f"{np.mean(sell):+.2f}%" if sell else "0.00%",
        })
    data["per_ticker_summary"] = summary

    with open(DATASET_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"Dataset diperbarui: {DATASET_PATH} (LR uji {ml['lr']['accuracy']:.1%}, RF uji {ml['rf']['accuracy']:.1%})")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="Tulis prediksi & metrik baru ke dataset")
    main(ap.parse_args().apply)
