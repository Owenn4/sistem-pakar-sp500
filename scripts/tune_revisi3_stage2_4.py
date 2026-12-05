"""
Revisi-3, Tahap 2-4: kalibrasi aturan tambahan, tie-breaker, ambang fuzzifikasi, dan bobot berita IHSG.

Protokol sama dengan scripts/evaluate_revisi3.py:
  tuning 0-55% | validasi 55-70% | uji 70-100% (kronologis, 2.650 record beku)
Setiap langkah: CF aturan di-fit ulang pada tuning, konfigurasi dinilai pada validasi,
dan perubahan hanya diterima bila akurasi validasi naik. Data uji dipakai sekali di akhir.

Langkah (greedy, berurutan):
  2a. Aturan kandidat R15-R18 (seleksi maju; presisi tuning wajib > 50%)
  2b. Bobot tie-breaker (grid)
  3.  Ambang fuzzifikasi sentimen, tren MA-20, dan RSI-14 (grid)
  4.  Campuran skor efektif vs skor judul untuk IHSG (grid)

Pemakaian: python scripts/tune_revisi3_stage2_4.py
"""

import itertools
import json
import os
import sys
from typing import Any, Dict, List, Tuple

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, os.path.join(BASE_DIR, "scripts"))

import evaluate_revisi3 as ev  # noqa: E402
from expert_system.fuzzification import FUZZY_PARAMS, fuzzify  # noqa: E402
from expert_system.inference import TIE_WEIGHTS, infer  # noqa: E402
from expert_system.rules import MIN_CF, MIN_MARGIN, RULES  # noqa: E402

OUT_PATH = os.path.join(BASE_DIR, "data", "revisi3_stage2_4.json")

# Aturan kandidat: dirumuskan dari teori teknikal yang sudah dirujuk [8][9][11][12][13],
# lalu diuji pada data. CF placeholder akan diganti hasil kalibrasi.
CANDIDATES: List[Tuple] = [
    (
        'R15',
        'Pantulan Teknikal Zona RSI Bearish (Sentimen Tidak Negatif)',
        lambda F: F['rsi'] == 'bearish' and F['sent'] not in ('neg', 'very_neg'),
        'BUY', 0.50,
        'Wilder (1978) [9]; Wira (2015) [13]; May (2017) [12]',
        "IF rsi = bearish AND sentimen_isi ∉ {neg, very_neg}",
        "RSI-14 berada di zona lemah (bearish) tanpa tekanan berita negatif, sehingga peluang pantulan harga jangka pendek lebih besar daripada kelanjutan penurunan.",
    ),
    (
        'R16',
        'Kejenuhan Momentum Zona RSI Bullish (Sentimen Tidak Positif)',
        lambda F: F['rsi'] == 'bullish' and F['sent'] not in ('pos', 'very_pos'),
        'SELL', 0.50,
        'Wilder (1978) [9]; Murphy (1999) [8]; May (2017) [12]',
        "IF rsi = bullish AND sentimen_isi ∉ {pos, very_pos}",
        "RSI-14 sudah di zona kuat (bullish) tetapi tidak didukung berita positif, sehingga kenaikan rawan terkoreksi pada hari berikutnya.",
    ),
    (
        'R17',
        'Kelanjutan Tren Naik saat Berita Netral',
        lambda F: F['trend'] == 'up' and F['sent'] == 'neutral' and F['rsi'] != 'overbought',
        'BUY', 0.50,
        "Murphy (1999) [8]; O'Neil (2009) [11]; Wira (2015) [13]",
        "IF tren = up AND sentimen_isi = neutral AND rsi ≠ overbought",
        "Harga bertahan di atas MA-20 tanpa berita yang membalikkan arah, sehingga tren naik cenderung berlanjut selama belum jenuh beli.",
    ),
    (
        'R18',
        'Kelanjutan Tren Turun saat Berita Netral',
        lambda F: F['trend'] == 'down' and F['sent'] == 'neutral' and F['rsi'] != 'oversold',
        'SELL', 0.50,
        'Murphy (1999) [8]; Wira (2015) [13]',
        "IF tren = down AND sentimen_isi = neutral AND rsi ≠ oversold",
        "Harga bertahan di bawah MA-20 tanpa berita yang membalikkan arah, sehingga tekanan turun cenderung berlanjut selama belum jenuh jual.",
    ),
]
CAND_BY_ID = {c[0]: c for c in CANDIDATES}

TIE_GRID = list(itertools.product((0.0, 0.35, 0.70, 1.40), (-0.30, 0.0, 0.30, 0.60), (0.0, 0.001, 0.003)))


def scaled(base: tuple, s: float) -> tuple:
    return tuple(round(x * s, 4) for x in base)


RSI_SETS = [(30.0, 45.0, 55.0, 70.0), (35.0, 46.0, 54.0, 68.0), (40.0, 47.0, 53.0, 60.0)]
FUZZY_GRID = [
    {'sent': scaled(FUZZY_PARAMS['sent'], ss), 'trend': scaled(FUZZY_PARAMS['trend'], st), 'rsi': rs}
    for ss in (0.75, 1.0, 1.33) for st in (0.75, 1.0, 1.33) for rs in RSI_SETS
]
ALPHA_GRID = (1.0, 0.75, 0.5, 0.25, 0.0)


class Tuner:
    def __init__(self) -> None:
        with open(ev.DATASET_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.records = sorted(data["records"], key=lambda r: (r["date"], r["ticker"]))
        n = len(self.records)
        i_tune, i_train = int(n * ev.TUNE_FRAC), int(n * ev.TRAIN_FRAC)
        self.tune = list(range(0, i_tune))
        self.val = list(range(i_tune, i_train))
        self.train = list(range(0, i_train))
        self.test = list(range(i_train, n))
        print(f"Total {n} | tuning {len(self.tune)} | validasi {len(self.val)} | uji {len(self.test)}")
        print("Menghitung ulang fakta untuk semua record...")
        self.cache = ev.build_fact_cache(self.records)
        self._facts_cache: Dict[float, List[Dict[str, Any]]] = {}
        self._lf_cache: Dict[Tuple, Tuple[list, list, list]] = {}

    # --- Tahap 4: fakta IHSG dengan campuran skor ---
    def facts_full(self, alpha: float) -> List[Dict[str, Any]]:
        if alpha in self._facts_cache:
            return self._facts_cache[alpha]
        out = [c["facts_full"] for c in self.cache]
        if alpha != 1.0:
            out = list(out)
            prev = 0.0
            for i in sorted((i for i, r in enumerate(self.records) if r["ticker"] == "^JKSE"),
                            key=lambda i: self.records[i]["date"]):
                f = dict(out[i])
                s = round(alpha * f["sent_effective"] + (1 - alpha) * f["sent_headline_only"], 4)
                f["sent_effective"] = s
                f["sent_ma3"] = s
                f["sent_delta"] = round(s - prev, 4)
                prev = s
                out[i] = f
        self._facts_cache[alpha] = out
        return out

    def lfs(self, cfg: Dict[str, Any]):
        key = (cfg["alpha"], json.dumps(cfg["fuzzy"], sort_keys=True))
        if key not in self._lf_cache:
            ff = self.facts_full(cfg["alpha"])
            lf_full = [fuzzify(f, cfg["fuzzy"]) for f in ff]
            lf_head = [fuzzify(c["facts_head"], cfg["fuzzy"]) for c in self.cache]
            self._lf_cache[key] = (ff, lf_full, lf_head)
        return self._lf_cache[key]

    def rules(self, cfg) -> List[Tuple]:
        return list(RULES) + [CAND_BY_ID[rid] for rid in cfg["extra"]]

    def rule_stats(self, cfg, idxs) -> Dict[str, Tuple[int, int]]:
        _, lf_full, _ = self.lfs(cfg)
        stats = {}
        for r in self.rules(cfg):
            nf = k = 0
            for i in idxs:
                if r[2](lf_full[i]):
                    nf += 1
                    k += self.records[i]["actual_label"] == r[3]
            stats[r[0]] = (nf, k)
        return stats

    def fit(self, cfg, idxs) -> Dict[str, float]:
        return ev.calibrate(self.rule_stats(cfg, idxs), "laplace_pos")

    def predict(self, cfg, cfs, idxs, variant="full"):
        ff, lf_full, lf_head = self.lfs(cfg)
        rules = self.rules(cfg)
        out = []
        for i in idxs:
            lf, facts = (lf_full[i], ff[i]) if variant == "full" else (lf_head[i], self.cache[i]["facts_head"])
            out.append(infer(lf, facts, rule_cfs=cfs, min_cf=MIN_CF, min_margin=MIN_MARGIN,
                             rules=rules, tie_weights=cfg["tie"]))
        return out

    def acc(self, idxs, preds) -> float:
        return sum(self.records[i]["actual_label"] == p[0] for i, p in zip(idxs, preds)) / len(idxs)

    def val_acc(self, cfg) -> float:
        return self.acc(self.val, self.predict(cfg, self.fit(cfg, self.tune), self.val))

    def final(self, cfg) -> Dict[str, Any]:
        cfs = self.fit(cfg, self.train)
        pf = self.predict(cfg, cfs, range(len(self.records)), "full")
        ph = self.predict(cfg, cfs, range(len(self.records)), "head")
        y = [r["actual_label"] for r in self.records]

        def seg(idxs, preds):
            return ev.summarize([y[i] for i in idxs], [preds[i][0] for i in idxs])

        return {
            "cf": cfs,
            "train_full": seg(self.train, pf),
            "val_full_in_sample": seg(self.val, pf),
            "test_full": seg(self.test, pf),
            "test_headline_only": seg(self.test, ph),
            "all_full": seg(range(len(y)), pf),
            "test_no_rule_share": round(sum(1 for i in self.test if not pf[i][2]) / len(self.test), 4),
        }


def describe(cfg) -> str:
    return (f"extra={list(cfg['extra'])} tie={cfg['tie']} alpha={cfg['alpha']} "
            f"sent={cfg['fuzzy']['sent']} trend={cfg['fuzzy']['trend']} rsi={cfg['fuzzy']['rsi']}")


def main() -> None:
    t = Tuner()
    base = {"extra": (), "tie": TIE_WEIGHTS, "fuzzy": dict(FUZZY_PARAMS), "alpha": 1.0}
    cfg = dict(base)
    best = t.val_acc(cfg)
    log: List[Dict[str, Any]] = [{"step": "awal (Tahap 1)", "val_accuracy": round(best, 4)}]
    print(f"\nValidasi awal (konfigurasi Tahap 1): {best:.1%}")

    # 2a. Seleksi maju aturan kandidat
    print("\n[Tahap 2a] Aturan kandidat")
    while True:
        trials = []
        for rid in CAND_BY_ID:
            if rid in cfg["extra"]:
                continue
            trial = dict(cfg, extra=tuple(cfg["extra"]) + (rid,))
            nf, k = t.rule_stats(trial, t.tune)[rid]
            prec = k / nf if nf else 0.0
            v = t.val_acc(trial) if prec > 0.5 else float("nan")
            print(f"  +{rid}: tuning menyala={nf:4} presisi={prec:.1%} -> val {v:.1%}")
            if prec > 0.5:
                trials.append((v, rid, trial))
        trials = [x for x in trials if x[0] > best]
        if not trials:
            break
        v, rid, trial = max(trials, key=lambda x: x[0])
        cfg, best = trial, v
        log.append({"step": f"tambah {rid}", "val_accuracy": round(v, 4)})
        print(f"  -> {rid} diterima (val {v:.1%})")

    # 2b. Tie-breaker
    print("\n[Tahap 2b] Bobot tie-breaker")
    res = [(t.val_acc(dict(cfg, tie=w)), w) for w in TIE_GRID]
    v, w = max(res, key=lambda x: x[0])
    print(f"  terbaik {w} -> val {v:.1%} (sekarang {best:.1%})")
    if v > best:
        cfg, best = dict(cfg, tie=w), v
        log.append({"step": f"tie-breaker {w}", "val_accuracy": round(v, 4)})

    # 3. Ambang fuzzifikasi
    print("\n[Tahap 3] Ambang fuzzifikasi")
    res = [(t.val_acc(dict(cfg, fuzzy=fp)), fp) for fp in FUZZY_GRID]
    v, fp = max(res, key=lambda x: x[0])
    print(f"  terbaik {fp} -> val {v:.1%} (sekarang {best:.1%})")
    if v > best:
        cfg, best = dict(cfg, fuzzy=fp), v
        log.append({"step": f"ambang {fp}", "val_accuracy": round(v, 4)})

    # 4. Campuran skor IHSG
    print("\n[Tahap 4] Campuran skor efektif vs judul untuk IHSG")
    res = [(t.val_acc(dict(cfg, alpha=a)), a) for a in ALPHA_GRID]
    for v_, a_ in res:
        print(f"  alpha={a_:.2f} -> val {v_:.1%}")
    v, a = max(res, key=lambda x: x[0])
    if v > best:
        cfg, best = dict(cfg, alpha=a), v
        log.append({"step": f"alpha IHSG {a}", "val_accuracy": round(v, 4)})

    print(f"\nKonfigurasi terpilih: {describe(cfg)} (val {best:.1%})")

    # Uji akhir (sekali)
    m_before = t.final(base)
    m_after = t.final(cfg)
    print("\n=== HASIL UJI (796 hari, dipakai sekali) ===")
    for label, m in (("Sebelum (Tahap 1)", m_before), ("Sesudah (Tahap 2-4)", m_after)):
        tf, th = m["test_full"], m["test_headline_only"]
        print(f"{label}")
        print(f"  Uji Full     : {tf['accuracy']:.1%}  CI95 [{tf['ci95'][0]:.1%}, {tf['ci95'][1]:.1%}]  p={tf['p_value_vs_50']:.3f}  F1={tf['macro_f1']:.3f}")
        print(f"  Uji Headline : {th['accuracy']:.1%}  F1={th['macro_f1']:.3f}  gain inovasi {tf['accuracy'] - th['accuracy']:+.1%}")
        print(f"  Latih Full   : {m['train_full']['accuracy']:.1%}  F1={m['train_full']['macro_f1']:.3f} | hari tanpa aturan (uji) {m['test_no_rule_share']:.0%}")

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump({
            "selection_log": log,
            "chosen": {"extra_rules": list(cfg["extra"]), "tie_weights": list(cfg["tie"]),
                       "fuzzy": {k: list(v) for k, v in cfg["fuzzy"].items()}, "ihsg_alpha": cfg["alpha"]},
            "metrics_before": m_before,
            "metrics_after": m_after,
        }, f, ensure_ascii=False, indent=2)
    print(f"\nLaporan disimpan: {OUT_PATH}")


if __name__ == "__main__":
    main()
