import os
from datetime import datetime, timezone, timedelta
from typing import List, Optional, Dict, Any
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from expert_system import (
    headline_sentiment,
    analyze_headline_detail,
    analyze_article_headline_vs_body,
    make_facts,
    fuzzify,
    RULES,
    ACADEMIC_REFERENCES,
    CF_CALIBRATION_METADATA,
    infer,
    run_test_cases,
    run_unit_tests,
    MODEL_COMPARISON,
    SIGNAL_PRECISION,
    BACKTEST_METRICS,
    RULE_FREQUENCY_TOP,
    HISTORICAL_EVENTS,
    PER_TICKER_SUMMARY,
    OVERALL_METRICS,
    load_2y_dataset,
    LEXICON,
    ASPECTS,
    ASPECT_LABELS_ID,
    FEATURED_TICKERS,
    EXTRA_TICKERS_INFO,
    normalize_indo_ticker,
    fetch_stock_indicators,
    fetch_live_news_for_ticker,
    fetch_market_pulse,
)
from expert_system.market_hours import annotate_articles

app = FastAPI(
    title="Sistem Pakar Saham Indonesia (IHSG & LQ45)",
    description=(
        "Sistem Pakar Rekomendasi BUY vs SELL Saham Indonesia Berbasis Perbandingan Sentimen "
        "Headline vs Isi Berita (FiGAS Bahasa Indonesia) dan Certainty Factor MYCIN"
    ),
    version="2.0.0",
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")

os.makedirs(STATIC_DIR, exist_ok=True)
os.makedirs(TEMPLATES_DIR, exist_ok=True)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
templates = Jinja2Templates(directory=TEMPLATES_DIR)


class ArticleInput(BaseModel):
    headline: str
    body: str = ""
    source: str = "Simulator Input"
    scope: str = "MACRO_IHSG"
    url: str = ""
    published_at: str = "Simulasi"


class AnalyzeRequest(BaseModel):
    headlines: List[str] = []
    articles: Optional[List[ArticleInput]] = None
    trend: float = 0.0
    ma20_50: float = 0.0
    rsi: float = 50.0
    volatility: float = 0.010
    prev_sentiment: float = 0.0
    use_filler: bool = False
    ticker: str = "^JKSE"


class LiveStockRequest(BaseModel):
    ticker: str = "^JKSE"
    max_articles: int = 12


@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "title": "Pantau Saham & Sentimen Berita BEI",
            "rules_count": len(RULES),
            "lexicon_count": len(LEXICON),
        },
    )


@app.get("/research", response_class=HTMLResponse)
async def research_mode(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="research.html",
        context={
            "title": "Mode Riset & Akademik · Sistem Pakar Saham Indonesia",
            "rules_count": len(RULES),
            "lexicon_count": len(LEXICON),
        },
    )


@app.get("/api/market-pulse")
async def get_market_pulse():
    return fetch_market_pulse()


@app.get("/api/tickers")
async def get_tickers():
    featured = list(FEATURED_TICKERS.values())
    extra = [
        {
            "ticker": tk,
            "code": tk.replace(".JK", ""),
            "name": name,
            "sector": "Emiten Bursa Efek Indonesia (IDX)",
        }
        for tk, name in EXTRA_TICKERS_INFO.items()
    ]
    return {
        "featured": featured,
        "all_searchable": featured + extra,
        "default": "BMRI.JK",
    }


def _build_user_summary(
    stock_info: Dict[str, Any],
    decision: str,
    cf: Dict[str, float],
    raw_facts: Dict[str, Any],
    linguistic_facts: Dict[str, str],
    fired: List[Dict[str, Any]],
    trace: Dict[str, Any],
) -> Dict[str, Any]:
    """Menyusun ringkasan berbahasa manusia awam (tanpa jargon teknis pakar)."""
    articles = raw_facts.get("articles_analysis", [])
    n_tot = len(articles)
    pos_n = sum(1 for a in articles if a.get("sentiment_bucket") == "POSITIVE")
    neg_n = sum(1 for a in articles if a.get("sentiment_bucket") == "NEGATIVE")
    neu_n = n_tot - pos_n - neg_n
    factual_n = sum(1 for a in articles if a.get("news_kind") != "SPECULATIVE_OPINION")
    opinion_n = n_tot - factual_n
    cb_n = sum(1 for a in articles if a.get("is_clickbait_filtered"))
    high_imp_n = sum(1 for a in articles if a.get("impact_score_10", 0) >= 6.0)

    max_cf = max(cf.get("BUY", 0.0), cf.get("SELL", 0.0))
    margin_cf = abs(cf.get("BUY", 0.0) - cf.get("SELL", 0.0))
    conf_pct = int(round(max_cf * 100))
    used_fallback = bool(trace.get("used_tie_breaker")) or len(fired) == 0

    if n_tot == 0 or used_fallback or margin_cf < 0.08:
        overall_badge = "Campuran / Hati-Hati"
        badge_tone = "neutral"
    elif decision == "BUY":
        overall_badge = "Cenderung Positif"
        badge_tone = "positive"
    else:
        overall_badge = "Waspada Tekanan"
        badge_tone = "negative"

    signal_label = "Potensi Menguat (BUY)" if decision == "BUY" else "Waspada Turun (SELL)"
    conf_tier = (
        "Tinggi" if conf_pct >= 68
        else "Sedang" if conf_pct >= 45
        else "Lemah (Berita Minim / Berimbang)"
    )

    if n_tot == 0:
        mood_label = "Belum Ada Berita"
        mood_sub = "Keputusan sementara hanya membaca grafik harga"
    elif pos_n > neg_n and pos_n >= max(2, int(n_tot * 0.4)):
        mood_label = "Mayoritas Positif"
        mood_sub = f"{pos_n} dari {n_tot} berita bernada positif"
    elif neg_n > pos_n and neg_n >= max(2, int(n_tot * 0.4)):
        mood_label = "Mayoritas Negatif"
        mood_sub = f"{neg_n} dari {n_tot} berita bernada negatif"
    else:
        mood_label = "Berimbang / Netral"
        mood_sub = f"{pos_n} positif, {neg_n} negatif, {neu_n} netral"

    # Alasan bahasa sehari-hari (tanpa R01..R17 atau CF MYCIN)
    reasons: List[str] = []
    trend_lbl = linguistic_facts.get("trend", "flat")
    rsi_lbl = linguistic_facts.get("rsi", "neutral")
    regime_lbl = linguistic_facts.get("regime", "sideways")

    if n_tot == 0:
        reasons.append("Tidak ditemukan berita baru hari ini, sehingga sistem sementara mengandalkan posisi pergerakan harga.")
    else:
        if factual_n > 0 and opinion_n > 0:
            reasons.append(
                f"Dari {n_tot} berita yang dianalisis, terdapat {factual_n} berita kejadian nyata dan {opinion_n} artikel opini/prediksi "
                "(artikel opini diberi bobot lebih ringan karena belum tentu terjadi)."
            )
        elif opinion_n == n_tot:
            reasons.append(
                f"Semua {n_tot} berita hari ini masih berupa proyeksi atau opini analis, belum ada pengumuman kejadian korporasi baru."
            )
        else:
            reasons.append(f"Seluruh {n_tot} berita yang ditemukan memuat laporan kejadian atau data ekonomi terkini.")

        if cb_n > 0:
            reasons.append(
                f"Sistem menyaring {cb_n} berita dengan judul terlalu dramatis atau berbeda arah dengan isinya agar penilaian tetap objektif."
            )
        if decision == "BUY" and neg_n > pos_n:
            reasons.append(
                f"Meskipun lebih banyak berita bernada negatif ({neg_n} dari {n_tot}), sistem melihat peluang pantulan karena harga sudah turun atau sebagian judul negatif dinilai berlebihan."
            )
        elif decision == "SELL" and pos_n > neg_n:
            reasons.append(
                f"Meskipun cukup banyak berita bernada positif ({pos_n} dari {n_tot}), sistem mengingatkan kehati-hatian karena posisi harga sudah tinggi atau ada faktor risiko pembeban."
            )

    if trend_lbl in ("oversold", "down") or rsi_lbl in ("oversold", "bearish"):
        reasons.append("Harga saham dalam 20 hari terakhir berada di area penurunan sehingga berpeluang memantul jika sentimen tidak memburuk.")
    elif trend_lbl in ("overextended", "up") or rsi_lbl in ("overbought", "bullish"):
        reasons.append("Harga saham sudah naik cukup tinggi dibanding rata-rata 20 hari terakhir (waspada aksi ambil untung jika muncul kabar buruk).")
    else:
        reasons.append("Pergerakan harga 20 hari terakhir cenderung mendatar dan stabil di kisaran wajarnya.")

    if regime_lbl == "bull_trend":
        tech_regime_text = "Tren menengah sedang naik (rata-rata 20 hari berada di atas 50 hari)."
    elif regime_lbl == "bear_trend":
        tech_regime_text = "Tren menengah sedang menurun (rata-rata 20 hari berada di bawah 50 hari)."
    else:
        tech_regime_text = "Tren menengah sedang bergerak mendatar (sideways)."

    top_aspects: Dict[str, int] = {}
    for a in articles:
        tp = a.get("topic_label")
        if tp:
            top_aspects[tp] = top_aspects.get(tp, 0) + 1
    top_topics = [
        {"topic": k, "count": v}
        for k, v in sorted(top_aspects.items(), key=lambda kv: -kv[1])[:5]
    ]

    return {
        "overall_badge": overall_badge,
        "badge_tone": badge_tone,
        "signal_label": signal_label,
        "confidence_pct": conf_pct,
        "confidence_tier": conf_tier,
        "used_fallback": used_fallback,
        "mood_label": mood_label,
        "mood_subtext": mood_sub,
        "counts": {
            "total": n_tot,
            "positive": pos_n,
            "negative": neg_n,
            "neutral": neu_n,
            "factual": factual_n,
            "opinion": opinion_n,
            "clickbait_filtered": cb_n,
            "high_impact": high_imp_n,
        },
        "plain_reasons": reasons[:3],
        "technical_plain": tech_regime_text,
        "top_topics": top_topics,
        "disclaimer": (
            "Sistem membaca kecenderungan teks berita & pergerakan harga terkini, bukan memverifikasi kebenaran berita "
            "dan bukan saran mutlak beli/jual. Selalu sesuaikan dengan riset Anda sendiri."
        ),
    }


@app.post("/api/live-stock-analyze")
async def live_stock_analyze(req: LiveStockRequest):
    norm_tk = normalize_indo_ticker(req.ticker)
    stock_info = fetch_stock_indicators(norm_tk, period="2y")
    raw_articles = fetch_live_news_for_ticker(norm_tk, max_articles=req.max_articles)

    # Sambungkan time-decay & jam bursa BEI (WIB) agar berita hari ini/kemarin jauh lebih dominan dari berita lama
    if raw_articles:
        today_wib = datetime.now(timezone(timedelta(hours=7))).strftime("%Y-%m-%d")
        t_ref = max(today_wib, str(stock_info.get("last_date") or today_wib))
        trading_days = sorted(
            {r["date"] for r in stock_info.get("history_60d", []) if r.get("date")} | {t_ref}
        )
        raw_articles = annotate_articles(
            raw_articles,
            t_date=t_ref,
            trading_days=trading_days,
            w_fresh=1.0,
            w_same=0.75,
            decay=1.4,
            cutoff_at_close=False,
        )
        raw_articles.sort(
            key=lambda a: (float(a.get("time_weight", 0.0)), a.get("published_at_wib", "")),
            reverse=True,
        )

    news_status = "ok" if len(raw_articles) > 0 else "empty_rss_fallback"
    warnings: List[str] = []
    if stock_info.get("status") != "ok":
        warnings.append(
            f"Data harga terbaru untuk {norm_tk} sedang tidak dapat diambil dari Yahoo Finance; angka harga yang tampil adalah perkiraan sementara."
        )
    if len(raw_articles) == 0:
        warnings.append(
            f"Belum ada berita terkini untuk {norm_tk} dari sumber RSS hari ini. Analisis sementara hanya melihat posisi grafik harga."
        )
    news_warning = " ".join(warnings)

    raw_facts = make_facts(
        headlines=raw_articles,
        trend=stock_info["trend"],
        vol=stock_info["volatility"],
        prev_sent=0.0,
        rsi=stock_info["rsi14"],
        ticker=norm_tk,
        ma20_50=stock_info.get("ma20_50", 0.0),
        opinion_weight=0.60,
        use_target_weighting=True,
    )
    linguistic_facts = fuzzify(raw_facts)
    decision, cf, fired, trace = infer(linguistic_facts, raw_facts)

    # Hitung juga keputusan jika HANYA membaca Headline (sebagai pembanding)
    headline_only_inputs = [
        {
            "headline": a["headline"],
            "body": "",
            "source": a.get("source", ""),
            "scope": a.get("scope", "MACRO_IHSG"),
            "time_weight": a.get("time_weight", 1.0),
            "news_kind": a.get("news_kind"),
        }
        for a in raw_articles
    ]
    facts_head_only = make_facts(
        headlines=headline_only_inputs,
        trend=stock_info["trend"],
        vol=stock_info["volatility"],
        prev_sent=0.0,
        rsi=stock_info["rsi14"],
        ticker=norm_tk,
        ma20_50=stock_info.get("ma20_50", 0.0),
        opinion_weight=0.60,
        use_target_weighting=True,
    )
    lf_head_only = fuzzify(facts_head_only)
    dec_head_only, cf_head_only, _, _ = infer(lf_head_only, facts_head_only)

    user_summary = _build_user_summary(
        stock_info=stock_info,
        decision=decision,
        cf=cf,
        raw_facts=raw_facts,
        linguistic_facts=linguistic_facts,
        fired=fired,
        trace=trace,
    )

    numeric_clean = {
        k: (round(v, 4) if isinstance(v, (int, float)) else v)
        for k, v in raw_facts.items()
        if k != "articles_analysis"
    }

    return {
        "stock_info": stock_info,
        "decision": decision,
        "certainty_factors": {k: round(v, 4) for k, v in cf.items()},
        "user_summary": user_summary,
        "headline_only_comparison": {
            "decision": dec_head_only,
            "cf": {k: round(v, 4) for k, v in cf_head_only.items()},
            "sent_headline_only": raw_facts["sent_headline_only"],
            "sent_effective": raw_facts["sent_effective"],
        },
        "news_status": news_status,
        "news_warning": news_warning,
        "articles_count": len(raw_articles),
        "news_provenance": "Portal Ekonomi Indonesia (CNBC Indonesia, Kontan, Detik Finance, Antara, Bing News) & Reuters",
        "numeric_facts": numeric_clean,
        "linguistic_facts": linguistic_facts,
        "fired_rules": fired,
        "trace": trace,
        "articles_analysis": raw_facts["articles_analysis"],
    }


@app.post("/api/analyze")
async def analyze_market(req: AnalyzeRequest):
    if req.articles and len(req.articles) > 0:
        inputs: List[Any] = [a.model_dump() for a in req.articles if a.headline.strip()]
    else:
        inputs = [h for h in req.headlines if h.strip()]

    raw_facts = make_facts(
        headlines=inputs,
        trend=req.trend,
        vol=req.volatility,
        prev_sent=req.prev_sentiment,
        filler=req.use_filler,
        rsi=req.rsi,
        ticker=req.ticker,
        ma20_50=req.ma20_50,
    )
    linguistic_facts = fuzzify(raw_facts)
    decision, cf, fired, trace = infer(linguistic_facts, raw_facts)

    headline_analysis = []
    for art in raw_facts["articles_analysis"]:
        detail = analyze_headline_detail(art["headline"])
        detail["body_text"] = art["body"]
        detail["headline_score"] = art["headline_score"]
        detail["body_score"] = art["body_score"]
        detail["effective_score"] = art["effective_score"]
        detail["verification_status"] = art["verification_status"]
        detail["verification_label"] = art["verification_label"]
        detail["verification_explanation"] = art["verification_explanation"]
        detail["evidence_snippet"] = art["evidence_snippet"]
        detail["aspect_scores"] = art["aspect_scores"]
        headline_analysis.append(detail)

    numeric_clean = {
        k: (round(v, 4) if isinstance(v, (int, float)) else v)
        for k, v in raw_facts.items()
        if k != "articles_analysis"
    }

    return {
        "decision": decision,
        "certainty_factors": {k: round(v, 4) for k, v in cf.items()},
        "numeric_facts": numeric_clean,
        "linguistic_facts": linguistic_facts,
        "fired_rules": fired,
        "trace": trace,
        "headline_analysis": headline_analysis,
        "articles_analysis": raw_facts["articles_analysis"],
    }


@app.get("/api/rules")
async def get_rules():
    rules_data = []
    for rule_tuple in RULES:
        rid, name, cond, act, c, src, if_text = rule_tuple[:7]
        human_reason = rule_tuple[7] if len(rule_tuple) > 7 else src
        rules_data.append({
            "id": rid,
            "name": name,
            "action": act,
            "cf": c,
            "condition": if_text,
            "source": src,
            "human_reason": human_reason,
        })
    return {
        "rules": rules_data,
        "total": len(rules_data),
        "references": ACADEMIC_REFERENCES,
        "cf_calibration": CF_CALIBRATION_METADATA,
    }


@app.get("/api/test-cases")
async def get_test_cases():
    results = run_test_cases()
    passed_count = sum(1 for r in results if r["passed"])
    return {
        "test_cases": results,
        "passed": passed_count,
        "total": len(results),
        "pass_rate": f"{passed_count / len(results):.1%}",
    }


@app.get("/api/unit-tests")
async def get_unit_tests():
    results = run_unit_tests()
    passed_count = sum(1 for r in results if r["passed"])
    return {
        "unit_tests": results,
        "passed": passed_count,
        "total": len(results),
        "pass_rate": f"{passed_count / len(results):.1%}",
    }


@app.get("/api/benchmarks")
async def get_benchmarks(ticker: Optional[str] = None):
    dataset_2y = load_2y_dataset()
    records = dataset_2y.get("records", [])
    if ticker and ticker != "ALL":
        norm_t = normalize_indo_ticker(ticker)
        records = [r for r in records if r["ticker"] == norm_t]

    return {
        "period": dataset_2y.get("period", "2025-01-03 s/d 2026-11-23"),
        "is_synthetic_news": dataset_2y.get("is_synthetic_news", False),
        "news_provenance": dataset_2y.get("news_provenance", ""),
        "train_samples": dataset_2y.get("train_samples", 0),
        "test_samples": dataset_2y.get("test_samples", 0),
        "overall_metrics": OVERALL_METRICS,
        "per_ticker_summary": PER_TICKER_SUMMARY,
        "model_comparison": MODEL_COMPARISON,
        "signal_precision": SIGNAL_PRECISION,
        "backtest_metrics": BACKTEST_METRICS,
        "rule_frequency": RULE_FREQUENCY_TOP,
        "records": records[:120],
    }


@app.get("/api/historical-events")
async def get_historical_events():
    return {"events": HISTORICAL_EVENTS}


@app.get("/api/lexicon")
async def get_lexicon(query: Optional[str] = None):
    items = []
    for word, score in LEXICON.items():
        if query and query.lower() not in word.lower():
            continue
        items.append({
            "word": word,
            "score": score,
            "sentiment": "Positif" if score > 0 else "Negatif" if score < 0 else "Netral",
        })
    items.sort(key=lambda x: -x["score"])
    return {
        "total": len(items),
        "lexicon": items[:200],
        "aspects": ASPECT_LABELS_ID,
    }
