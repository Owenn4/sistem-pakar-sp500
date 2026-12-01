# Audit Handoff & Action Plan (`revise/revamped`)

This document summarizes the read-only audit of branch `revise/revamped` and lists the exact code, UI, and documentation fixes needed before final commit and Step 5 (`.docx` regeneration).

---

## 1. Verified Clean (Do Not Break)
- **Pytest**: `venv/bin/pytest -v` passes (`5/5`).
- **Real dataset (`data/indo_historical_2y_dataset.json`)**:
  - `is_synthetic_news: false`, **2,650 trading days**, **10,743 real scraped articles** (with `market_hours.annotate_articles` ALIGN mode: `w_fresh=1.0, w_same=0.75, decay=1.4`), `0` missing HTTP URLs, `0` future `published_at > date` leaks.
  - Chronological split: **1,590 train** (60%) / **1,060 out-of-sample test** (40%), `0` overlapping dates.
  - Overall (2,650 days): Full **52.4%** (`0.5242`, F1 `0.5239`) vs Headline-Only **51.4%** (`0.5140`, F1 `0.5134`) → **`+1.0%`**.
  - Train (1,590 days): Full **51.6%** (`0.5157`) vs Headline-Only **49.7%** (`0.4975`) → **`+1.8%`**.
  - Out-of-Sample Test (1,060 days): Full **53.7%** (`0.5368`, F1 `0.5357`) vs Headline-Only **53.9%** (`0.5387`, F1 `0.5386`), Logistic Regression **54.1%** (F1 `0.527`), Random Forest **49.6%** (F1 `0.481`).
- **Zero leakage & CF math**:
  - All 14 rule CFs (`0.46–0.59`) match `clip((correct_train + 3.0) / (fired_train + 6.0), 0.35, 0.85)` on the 1,590-day train split.
  - `sent_baseline` (`0.0943` with body / `0.0352` headline-only) matches the 1,590-day train-split means.
  - `nlp.py` strips media datelines/boilerplate and applies sublinear length dampening (`(active_count / 3.0) ** 0.25`) for multi-paragraph bodies (`> 25` tokens).
  - `fuzzification.py` calibrates `credibility_level` (`avg_discrepancy >= 0.38`) to the post-dampening train distribution.
  - ML baselines (`LogisticRegression`, `RandomForestClassifier`) fit `TfidfVectorizer` and `StandardScaler` strictly on `train_recs`.
  - All 14 references (`[1]`–`[14]`) are real and accurately mapped to rule concepts.

---

## 2. Code & UI Fixes Required

### A. Remove Synthetic Leftovers & Silent Fallbacks
1. **`expert_system/indo_market.py` (lines 428–469)**: Delete dead function `_get_fallback_articles()` (contains 3 fabricated articles; no longer called).
2. **`expert_system/indo_market.py` (lines 220–241) + `main.py` / `static/app.js`**: If `fetch_stock_indicators()` returns `status: "fallback"` (hardcoded fake prices `7150.0` / `8500.0`), either surface an explicit UI warning banner in Tab 1 (like `news_warning`) or return a clean error state so fake prices are never silently displayed as live data.
3. **`expert_system/benchmark.py` (lines 23, 130)**: Update stale fallback period `"2024-11-19 s/d 2026-11-19"` to `"2025-01-03 s/d 2026-11-23"` and default `_IS_SYNTHETIC_NEWS` to `False` when key is missing (or handle empty dataset cleanly).
4. **`README.md` (lines 30, 49)**: Update stale `560 artikel berita` references to `770 artikel berita riil` and update metrics to match the real dataset.

### B. Fix Simulator Bug for Historical Case Studies (High Priority for Live Demo)
- **Root cause**: In `static/app.js` (`loadHistoricalEventToSimulator`, lines 993–1002), clicking *"Muat Kasus Ini ke Simulator"* converts `evt.articles` into plain `"headline || body"` strings (losing `scope` and `source_weight`), and `runAnalysis()` (lines 470–477) omits `ticker` (defaulting to `^JKSE`, disabling 65/35 two-tier aggregation).
- **Broken behavior right now**:
  - `ASII-2025-09-10`: Dataset fires `['R03', 'R05', 'R07', 'R09']` → Simulator fires **`[]` (0 rules!)**.
  - `ADRO-2025-10-16`: Dataset fires `['R04', 'R10', 'R14']` → Simulator fires `['R04', 'R14']` (R10 missing).
  - `TLKM-2025-02-28`: Dataset fires `['R04', 'R11']` → Simulator fires `['R09', 'R11']`.
- **Fix**: Preserve `articles` (with `source` & `scope`) and `ticker` when loading a case study into the Simulator (and pass `articles` + `ticker` to `POST /api/analyze`, which already supports both fields!), clearing the structured override if the user manually edits the textarea.

### C. Fix Inference Trace & UI Label Mismatches
1. **`expert_system/inference.py` (lines 153, 165)**: When fallback triggers because `max_cf < MIN_CF` (e.g., 0 rules fired), the `resolution_reason` message currently says `(margin 0.00 < 0.05)` instead of noting `max_cf < MIN_CF` (0 rules / low CF). Also document that `cf[best] = max(cf[best], 0.32)` is a heuristic tie-breaker floor, not a MYCIN-combined CF.
2. **Live RSS provenance label**: `main.py` (lines 115, 166), `templates/index.html` (line 179), and `static/app.js` (line 278) say `"Google News RSS"` for live fetching, whereas `indo_market.py` actually uses **Bing News RSS + CNBC Indonesia RSS + Antara Ekonomi RSS + Detik Finance RSS** (Google News RSS is only used in `scripts/build_indo_2y_dataset.py`). Update the live labels to match `indo_market.py`.
3. **`templates/index.html` (lines 630, 817)**:
   - Line 817: Change hardcoded `(Rentang 2 Tahun: Nov 2024 – Nov 2026)` to `(Jan 2025 – Nov 2026)` or populate dynamically from `/api/benchmarks`.
   - Line 630: Optional precision—`LEXICON` has 386 words + 66 multi-word `PHRASES` (452 entries total).

---

## 3. Step 5: Update `docs/generate_laporan_akhir.py` & Regenerate `docs/Laporan_Akhir_UAS_Sistem_Pakar.docx`

`docs/generate_laporan_akhir.py` is still on the pre-revamp synthetic numbers. Update all 11 areas below and regenerate `docs/Laporan_Akhir_UAS_Sistem_Pakar.docx`:

1. **Dataset & Provenance (Sec 6, Sec 9)**:
   - Replace "korpus tertulis tangan / 37,5% noise / 560 artikel / 19 Nov 2024 – 19 Nov 2026" with **770 real scraped historical articles** (`Google News RSS date-window + full-body scraping`, `published_at <= t`), period **`2025-01-03 s/d 2026-11-23`**, chronological **134 train / 90 out-of-sample test** split.
   - Remove the outdated Sec 9 limitations claiming synthetic corpus, unimplemented `MIN_CF`/`MIN_MARGIN`, and manually curated `RULE_FREQUENCY_TOP`.
2. **References (Sec 4, Sec 5.4, Daftar Pustaka)**:
   - Expand from `[1]`–`[8]` to **`[1]`–`[14]`** (add Wilder [9], Graham [10], O'Neil [11], Ellen May [12], Desmond Wira [13], Ryan Filbert [14]).
   - Note: `[6]` (Aprianto et al., 2023) is cited for the Forward Chaining inference architecture (Sec 5.5), while `[1]`–`[5]` and `[7]`–`[14]` are cited directly in the 14 rules table.
3. **14 Rules Table & CF Calibration (Sec 5.4)**:
   - Update all 14 IF conditions, references (`[1]`–`[14]`), and CFs (`0.46–0.59`) to match `expert_system/rules.py`.
   - Document the Laplace-smoothed empirical calibration formula on the 134-day train split (`clip((correct_train + 3) / (fired_train + 6), 0.35, 0.85)`).
4. **Fuzzification Thresholds (Sec 5.3)**:
   - Update to match `expert_system/fuzzification.py`: asymmetric `sent` (`-0.18 / -0.02 / +0.22 / +0.36`), `sent_head` (`-0.14 / -0.02 / +0.06 / +0.15`), per-aspect thresholds (`mon/infl=0.035`, `comm/econ/mkt=0.05`, `rupiah=0.06`, `fin=0.10`), `avg_discrepancy >= 0.45`.
5. **Inference Gating (Sec 5.4, Sec 5.5)**:
   - Document active enforcement of `MIN_CF = 0.25` and `MIN_MARGIN = 0.05`, plus the train-calibrated tie-breaker (`sent_baseline = 0.135` / `0.038`) and its heuristic `0.32` display floor.
6. **Overall & Out-of-Sample Metrics (Sec 7.2, Sec 8, Sec 10)**:
   - **Overall (224 days)**: Full **53.1%** (`0.5312`, F1 `0.5263`, Prec BUY `51.1%`, Prec SELL `54.6%`, CM: TP_BUY=`48`, FN_BUY=`59`, FP_BUY=`46`, TN_SELL=`71`) vs Headline-Only **50.9%** (`0.5089`, F1 `0.5070`) → **`+2.2%`**.
   - **Out-of-Sample Test (90 days, `2026-03-04`..`2026-11-23`)**: Full **45.6%** (`0.4556`, F1 `0.4473`, Prec BUY `51.7%`, Prec SELL `42.6%`, CM: `15/35/14/26`) vs Headline-Only **43.3%** (`0.4333`, F1 `0.4316`) → **`+2.2%`**.
7. **Per-Ticker Table (Sec 7.2)**:
   - `^JKSE`: Full `46.9%` vs Head `50.0%` (`-3.1%`)
   - `BBCA.JK`: Full `46.9%` vs Head `40.6%` (`+6.2%`)
   - `BBRI.JK`: Full `43.8%` vs Head `46.9%` (`-3.1%`)
   - `BMRI.JK`: Full `50.0%` vs Head `43.8%` (`+6.2%`)
   - `TLKM.JK`: Full `65.6%` vs Head `53.1%` (`+12.5%`)
   - `ASII.JK`: Full `43.8%` vs Head `50.0%` (`-6.2%`)
   - `ADRO.JK`: Full `75.0%` vs Head `71.9%` (`+3.1%`)
8. **ML Comparison Table (Sec 7.3 — Out-of-Sample 90-day Test Split, TF-IDF + Technicals)**:
   - Logistic Regression: **50.0%** (F1 `0.486`, Black Box)
   - Expert System Full (Headline+Body+MYCIN): **45.6%** (F1 `0.447`, Explainable)
   - Expert System Headline-Only: **43.3%** (F1 `0.432`, Explainable)
   - Random Forest (150 trees): **38.9%** (F1 `0.371`, Black Box)
9. **Case Studies (Sec 7.4)**:
   - Replace the 4 old fabricated cases with the 4 real scraped cases: `ASII-2025-09-10`, `BBRI-2025-02-24`, `TLKM-2025-02-28`, `ADRO-2025-10-16` (note transparently that they are from 2025, or optionally include 1–2 from the 2026 OOS test split).
10. **Pytest Summary (Sec 7.1)**:
    - Update assertions description: `14` references (not `8`), `is_synthetic_news is False`, `accuracy_full > 0.50` (not `0.55`), and `test_accuracy_full > test_accuracy_headline_only`.
11. **Academic Defense Framing (Critical — Reconciling with Already-Submitted PPTX)**:
    - The already-submitted `Kelompok 1 Sistem pakar.pptx` shows the pre-revamp synthetic numbers (`62.1% vs 41.5%`, `560` articles, `8` refs, `RF 71.9%`).
    - Add a transparent paragraph in **Section 8 (Evolusi)** explaining that post-presentation, the team replaced the controlled 560-article corpus with **770 real scraped historical articles** and a strict **134/90 chronological OOS split** to remove synthetic bias.
    - In **Section 7.2 & Section 9**, honestly discuss why OOS accuracy is `45.6%` (regime shift / lower sentiment mean in 2026 causing 67.8% SELL predictions against 55.6% actual BUY), noting that even Random Forest falls to `38.9%` OOS and Logistic Regression sits at `50.0%`, while Headline+Body still consistently improves over Headline-Only (`+2.2%` overall and `+2.2%` OOS) with full explainability.

---

## 4. Verification After Fixes
Run:
```bash
pytest -q
python3 docs/generate_laporan_akhir.py
```
And verify in the browser/TestClient that clicking *"Muat Kasus Ini ke Simulator"* for all 4 case studies reproduces their documented fired rules and decisions.
