import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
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
    get_ticker_metadata,
    fetch_stock_indicators,
    fetch_live_news_for_ticker,
    fetch_market_pulse,
    get_current_bei_session,
    extract_article_from_url,
    detect_ticker_from_text,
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


@app.middleware("http")
async def disable_html_cache(request: Request, call_next):
    """Keep browser HTML in sync with the deployed app after UI changes."""
    response = await call_next(request)
    if "text/html" in response.headers.get("content-type", ""):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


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


class RadarRequest(BaseModel):
    tickers: Optional[List[str]] = None
    max_articles: int = 10


class CheckNewsLinkRequest(BaseModel):
    url: str = ""
    headline: str = ""
    body: str = ""
    ticker: str = ""  # Kosong / "AUTO" -> auto-deteksi dari teks berita
    context_mode: str = "live"  # "live" | "crash" | "bullish" | "custom"
    trend: Optional[float] = None
    rsi: Optional[float] = None
    volatility: Optional[float] = None
    ma20_50: Optional[float] = None
    macro_mood: str = "live"  # "live" | "negative" | "neutral" | "positive"


_SCRIPTS_DIR = os.path.join(BASE_DIR, "scripts")
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

_SYNC_LOCK = threading.Lock()
_SYNC_STATE: Dict[str, Any] = {
    "status": "idle",  # idle | running | done | error
    "progress": "",
    "last_result": None,
}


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


def _analyze_live_stock_core(ticker: str, max_articles: int = 12) -> Dict[str, Any]:
    """Pipeline analisis live inti untuk satu saham BEI (dipakai oleh /api/live-stock-analyze & /api/radar)."""
    norm_tk = normalize_indo_ticker(ticker)
    stock_info = fetch_stock_indicators(norm_tk, period="2y")
    raw_articles = fetch_live_news_for_ticker(norm_tk, max_articles=max_articles)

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
        "bei_session": get_current_bei_session(),
        "numeric_facts": numeric_clean,
        "linguistic_facts": linguistic_facts,
        "fired_rules": fired,
        "trace": trace,
        "articles_analysis": raw_facts["articles_analysis"],
    }


@app.post("/api/live-stock-analyze")
async def live_stock_analyze(req: LiveStockRequest):
    return _analyze_live_stock_core(req.ticker, max_articles=req.max_articles)


@app.post("/api/radar")
async def market_radar(req: RadarRequest):
    """Memindai beberapa saham (Watchlist / 7 unggulan BEI) secara paralel dalam satu tampilan radar."""
    raw_list = req.tickers if req.tickers else list(FEATURED_TICKERS.keys())
    clean_tickers: List[str] = []
    for t in raw_list:
        nt = normalize_indo_ticker(t)
        if nt not in clean_tickers:
            clean_tickers.append(nt)
        if len(clean_tickers) >= 10:
            break

    max_art = max(4, min(int(req.max_articles or 10), 14))
    results_by_tk: Dict[str, Dict[str, Any]] = {}

    def _scan_one(tk: str) -> Dict[str, Any]:
        d = _analyze_live_stock_core(tk, max_articles=max_art)
        s = d["stock_info"]
        u = d["user_summary"]
        c = u["counts"]
        return {
            "ticker": s["ticker"],
            "code": s["code"],
            "name": s["name"],
            "sector": s["sector"],
            "last_close": s["last_close"],
            "daily_return_pct": s["daily_return_pct"],
            "last_date": s["last_date"],
            "decision": d["decision"],
            "overall_badge": u["overall_badge"],
            "badge_tone": u["badge_tone"],
            "signal_label": u["signal_label"],
            "confidence_pct": u["confidence_pct"],
            "confidence_tier": u["confidence_tier"],
            "mood_label": u["mood_label"],
            "articles_count": c["total"],
            "factual_count": c["factual"],
            "opinion_count": c["opinion"],
            "clickbait_filtered": c["clickbait_filtered"],
            "top_reason": (u["plain_reasons"][0] if u.get("plain_reasons") else ""),
        }

    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = {pool.submit(_scan_one, tk): tk for tk in clean_tickers}
        for fut in as_completed(futs):
            tk = futs[fut]
            try:
                results_by_tk[tk] = fut.result()
            except Exception:
                meta = get_ticker_metadata(tk)
                results_by_tk[tk] = {
                    "ticker": tk,
                    "code": meta["code"],
                    "name": meta["name"],
                    "sector": meta["sector"],
                    "last_close": 0.0,
                    "daily_return_pct": 0.0,
                    "last_date": "-",
                    "decision": "SELL",
                    "overall_badge": "Gagal Muat",
                    "badge_tone": "neutral",
                    "signal_label": "Data sementara tidak tersedia",
                    "confidence_pct": 0,
                    "confidence_tier": "-",
                    "mood_label": "-",
                    "articles_count": 0,
                    "factual_count": 0,
                    "opinion_count": 0,
                    "clickbait_filtered": 0,
                    "top_reason": "Koneksi sementara terganggu.",
                }

    ordered = [results_by_tk[tk] for tk in clean_tickers if tk in results_by_tk]
    return {
        "bei_session": get_current_bei_session(),
        "total": len(ordered),
        "items": ordered,
    }


def _scenario_macro_article(mood: str) -> Optional[Dict[str, Any]]:
    if mood == "negative":
        return {
            "headline": "IHSG melemah tajam tertekan pelemahan rupiah dan aksi jual bersih asing",
            "body": "Indeks Harga Saham Gabungan (IHSG) ditutup melemah tertekan depresiasi nilai tukar rupiah, kekhawatiran suku bunga tinggi, dan arus keluar dana asing (net foreign sell) di bursa domestik.",
            "source": "Konteks Skenario IHSG Merah",
            "scope": "MACRO_IHSG",
            "time_weight": 1.0,
        }
    if mood == "positive":
        return {
            "headline": "IHSG menguat solid didukung arus masuk dana asing dan stabilitas rupiah",
            "body": "Indeks Harga Saham Gabungan (IHSG) reli menguat ditopang apresiasi rupiah, inflasi yang terkendali, serta aksi beli bersih investor asing (foreign net buy) pada saham unggulan.",
            "source": "Konteks Skenario IHSG Hijau",
            "scope": "MACRO_IHSG",
            "time_weight": 1.0,
        }
    return None


@app.post("/api/check-news-link")
async def check_news_link(req: CheckNewsLinkRequest):
    """
    Cek Berita dari Link URL atau Teks Manual dalam 2 lapisan:
      1. Kejujuran & sentimen berita murni (Clickbait / Divergen / Terkonfirmasi + Fakta vs Opini)
      2. Dampak pada keputusan saham dengan Konteks Pasar LIVE (harga yfinance + 35% makro IHSG live)
         atau Skenario 'Bagaimana Jika' (Pasar Merah/Crash, Pasar Hijau/Reli, atau Slider Manual).
    """
    url_in = (req.url or "").strip()
    headline = (req.headline or "").strip()
    body = (req.body or "").strip()
    source_name = "Input Pengguna"
    extracted_from_url = False
    used_meta_fallback = False
    final_url = url_in

    if url_in:
        ext = extract_article_from_url(url_in)
        if not ext.get("ok"):
            return {
                "ok": False,
                "error": ext.get("error") or "Gagal mengambil isi berita dari tautan tersebut.",
            }
        headline = headline or ext["headline"]
        body = body or ext["body"]
        source_name = ext.get("source") or "Portal Berita"
        final_url = ext.get("url") or url_in
        extracted_from_url = True
        used_meta_fallback = bool(ext.get("used_meta_fallback"))

    if not headline:
        return {
            "ok": False,
            "error": "Silakan tempel tautan berita (URL) atau isi judul berita terlebih dahulu.",
        }

    # Deteksi emiten otomatis jika user memilih AUTO / mengosongkan ticker
    raw_tk = (req.ticker or "").strip()
    auto_detected = False
    if not raw_tk or raw_tk.upper() == "AUTO":
        detected = detect_ticker_from_text(f"{headline} {body}")
        norm_tk = normalize_indo_ticker(detected or "^JKSE")
        auto_detected = detected is not None
    else:
        norm_tk = normalize_indo_ticker(raw_tk)

    meta = get_ticker_metadata(norm_tk)
    scope_user = "MACRO_IHSG" if norm_tk == "^JKSE" else "TICKER_SPECIFIC"
    user_art = {
        "headline": headline,
        "body": body,
        "source": source_name,
        "url": final_url,
        "published_at": "Berita Dicek User",
        "scope": scope_user,
        "time_weight": 1.0,
    }

    # Lapisan 1: Analisis berita murni (sebelum digabung makro IHSG)
    target_kws = meta["keywords"] if norm_tk != "^JKSE" else None
    article_analysis = analyze_article_headline_vs_body(
        headline=headline,
        body=body,
        source=source_name,
        url=final_url,
        published_at="Berita Dicek User",
        scope=scope_user,
        target_keywords=target_kws,
    )

    # Lapisan 2: Siapkan konteks pasar (Live vs Skenario Bagaimana Jika)
    mode = (req.context_mode or "live").strip().lower()
    if mode not in ("live", "crash", "bullish", "custom"):
        mode = "live"

    stock_info = fetch_stock_indicators(norm_tk, period="2y")
    ihsg_info = fetch_stock_indicators("^JKSE", period="2y") if norm_tk != "^JKSE" else stock_info
    macro_articles: List[Dict[str, Any]] = []
    context_label = ""
    context_desc = ""

    if mode == "live":
        trend_v = float(stock_info["trend"])
        rsi_v = float(stock_info["rsi14"])
        vol_v = float(stock_info["volatility"])
        ma20_50_v = float(stock_info.get("ma20_50", 0.0))
        if norm_tk != "^JKSE":
            live_ihsg_news = fetch_live_news_for_ticker("^JKSE", max_articles=6)
            if live_ihsg_news:
                today_wib = datetime.now(timezone(timedelta(hours=7))).strftime("%Y-%m-%d")
                t_ref = max(today_wib, str(ihsg_info.get("last_date") or today_wib))
                tdays = sorted({r["date"] for r in ihsg_info.get("history_60d", []) if r.get("date")} | {t_ref})
                live_ihsg_news = annotate_articles(
                    live_ihsg_news, t_date=t_ref, trading_days=tdays,
                    w_fresh=1.0, w_same=0.75, decay=1.4, cutoff_at_close=False,
                )
                for ma in live_ihsg_news[:5]:
                    m_copy = dict(ma)
                    m_copy["scope"] = "MACRO_IHSG"
                    macro_articles.append(m_copy)
        context_label = "Pasar Live Hari Ini"
        context_desc = (
            f"Menggunakan harga & teknikal terkini {meta['code']} (yfinance per {stock_info.get('last_date', '-')}) "
            + (f"serta {len(macro_articles)} berita makro IHSG hari ini (bobot 35%)." if macro_articles else "tanpa berita makro tambahan.")
        )
    elif mode == "crash":
        trend_v = -0.042
        rsi_v = 34.0
        vol_v = 0.022
        ma20_50_v = -0.035
        if norm_tk != "^JKSE":
            sc_art = _scenario_macro_article("negative")
            if sc_art:
                macro_articles.append(sc_art)
        context_label = "Skenario Pasar Merah / Crash"
        context_desc = (
            "Simulasi saat IHSG & saham sedang tertekan (harga -4,2% di bawah MA-20, RSI 34, sentimen makro IHSG 35% negatif) "
            "untuk menguji apakah 1 berita emiten cukup kuat melawan arus pasar."
        )
    elif mode == "bullish":
        trend_v = 0.024
        rsi_v = 61.0
        vol_v = 0.011
        ma20_50_v = 0.035
        if norm_tk != "^JKSE":
            sc_art = _scenario_macro_article("positive")
            if sc_art:
                macro_articles.append(sc_art)
        context_label = "Skenario Pasar Hijau / Reli"
        context_desc = (
            "Simulasi saat IHSG & saham sedang reli naik (harga +2,4% di atas MA-20, RSI 61, sentimen makro IHSG 35% positif)."
        )
    else:  # custom
        trend_v = float(req.trend) if req.trend is not None else float(stock_info["trend"])
        rsi_v = float(req.rsi) if req.rsi is not None else float(stock_info["rsi14"])
        vol_v = float(req.volatility) if req.volatility is not None else float(stock_info["volatility"])
        ma20_50_v = float(req.ma20_50) if req.ma20_50 is not None else float(stock_info.get("ma20_50", 0.0))
        mm = (req.macro_mood or "neutral").lower()
        if norm_tk != "^JKSE":
            if mm == "live":
                for ma in fetch_live_news_for_ticker("^JKSE", max_articles=4)[:4]:
                    m_copy = dict(ma)
                    m_copy["scope"] = "MACRO_IHSG"
                    macro_articles.append(m_copy)
            elif mm in ("negative", "positive"):
                sc_art = _scenario_macro_article(mm)
                if sc_art:
                    macro_articles.append(sc_art)
        context_label = "Skenario Manual (Custom)"
        context_desc = (
            f"Kondisi kustom: Tren MA-20 {trend_v*100:+.1f}%, RSI-14 {rsi_v:.0f}, "
            f"Volatilitas {vol_v*100:.1f}%, Makro IHSG: {mm}."
        )

    combined_inputs = [user_art] + macro_articles
    raw_facts = make_facts(
        headlines=combined_inputs,
        trend=trend_v,
        vol=vol_v,
        prev_sent=0.0,
        rsi=rsi_v,
        ticker=norm_tk,
        ma20_50=ma20_50_v,
        opinion_weight=0.60,
        use_target_weighting=True,
    )
    lf = fuzzify(raw_facts)
    decision, cf, fired, trace = infer(lf, raw_facts)

    # Pembanding: jika hanya membaca judul berita user (tanpa isi) pada konteks yang sama
    head_only_inputs = [
        {"headline": headline, "body": "", "source": source_name, "scope": scope_user, "time_weight": 1.0}
    ] + [
        {"headline": m["headline"], "body": "", "source": m.get("source", ""), "scope": "MACRO_IHSG", "time_weight": m.get("time_weight", 1.0)}
        for m in macro_articles
    ]
    facts_head = make_facts(
        headlines=head_only_inputs,
        trend=trend_v,
        vol=vol_v,
        prev_sent=0.0,
        rsi=rsi_v,
        ticker=norm_tk,
        ma20_50=ma20_50_v,
        opinion_weight=0.60,
        use_target_weighting=True,
    )
    dec_head, cf_head, _, _ = infer(fuzzify(facts_head), facts_head)

    user_summary = _build_user_summary(
        stock_info=stock_info,
        decision=decision,
        cf=cf,
        raw_facts=raw_facts,
        linguistic_facts=lf,
        fired=fired,
        trace=trace,
    )

    macro_sent_avg = 0.0
    if macro_articles:
        macro_scored = [
            a["effective_score"] for a in raw_facts.get("articles_analysis", [])
            if a.get("scope") == "MACRO_IHSG" and a.get("headline") != headline
        ]
        if macro_scored:
            macro_sent_avg = round(sum(macro_scored) / len(macro_scored), 4)

    return {
        "ok": True,
        "extracted_from_url": extracted_from_url,
        "used_meta_fallback": used_meta_fallback,
        "ticker": norm_tk,
        "code": meta["code"],
        "name": meta["name"],
        "auto_detected_ticker": auto_detected,
        "article": article_analysis,
        "market_context": {
            "mode": mode,
            "label": context_label,
            "description": context_desc,
            "trend_pct": round(trend_v * 100.0, 2),
            "rsi14": round(rsi_v, 1),
            "volatility_pct": round(vol_v * 100.0, 2),
            "ma20_50_pct": round(ma20_50_v * 100.0, 2),
            "ihsg_price": ihsg_info.get("last_close", 0.0),
            "ihsg_return_pct": ihsg_info.get("daily_return_pct", 0.0),
            "macro_articles_used": len(macro_articles),
            "macro_sentiment_avg": macro_sent_avg,
            "used_two_tier_65_35": bool(norm_tk != "^JKSE" and len(macro_articles) > 0),
        },
        "decision": decision,
        "certainty_factors": {k: round(v, 4) for k, v in cf.items()},
        "user_summary": user_summary,
        "headline_only_comparison": {
            "decision": dec_head,
            "cf": {k: round(v, 4) for k, v in cf_head.items()},
        },
        "fired_rules": fired,
        "linguistic_facts": lf,
        "sent_effective_combined": raw_facts["sent_effective"],
    }


@app.get("/api/track-record")
async def get_track_record(ticker: Optional[str] = None, limit: int = 24):
    """Mengembalikan rekam jejak prediksi terbaru (gabungan rolling live + ekor dataset 2 tahun)."""
    from update_dataset_live import load_combined_track_record  # type: ignore

    data = load_combined_track_record(ticker=ticker, limit=limit)
    data["sync_state"] = dict(_SYNC_STATE)
    return data


@app.get("/api/sync-status")
async def get_sync_status():
    return dict(_SYNC_STATE)


@app.post("/api/sync-latest")
async def trigger_sync_latest():
    """Memicu pembaruan incremental data historis (last_date + 1 s/d hari ini) di background thread."""
    with _SYNC_LOCK:
        if _SYNC_STATE["status"] == "running":
            return {"started": False, "state": dict(_SYNC_STATE)}
        _SYNC_STATE["status"] = "running"
        _SYNC_STATE["progress"] = "Memulai sinkronisasi harga & berita terbaru..."
        _SYNC_STATE["last_result"] = None

    def _worker() -> None:
        try:
            from update_dataset_live import sync_live_rolling_dataset  # type: ignore

            def _on_prog(msg: str) -> None:
                with _SYNC_LOCK:
                    _SYNC_STATE["progress"] = msg

            res = sync_live_rolling_dataset(progress_cb=_on_prog)
            with _SYNC_LOCK:
                _SYNC_STATE["status"] = "done" if res.get("status") != "error" else "error"
                _SYNC_STATE["progress"] = res.get("message", "Sinkronisasi selesai.")
                _SYNC_STATE["last_result"] = res
        except Exception as exc:
            with _SYNC_LOCK:
                _SYNC_STATE["status"] = "error"
                _SYNC_STATE["progress"] = f"Sinkronisasi gagal: {exc}"

    threading.Thread(target=_worker, daemon=True).start()
    return {"started": True, "state": dict(_SYNC_STATE)}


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
