"""
Modul Agregasi Fakta & Fuzzifikasi (Numerik ke Linguistik)
Menggabungkan:
1. Hasil Analisis 10-20 Berita Harian (Perbandingan Headline vs Isi Berita & Bobot Sumber)
2. Agregasi Dua Tingkat: Berita Spesifik Emiten (65%) + Berita Makro IHSG (35%)
3. Indikator Teknikal Pasar Modal Indonesia (Tren vs MA-20, RSI-14, Volatilitas 20 Hari)
"""

from typing import List, Dict, Any, Union
import numpy as np
from .nlp import (
    headline_sentiment,
    analyze_article_headline_vs_body,
    preprocess,
    LEXICON,
    ASPECTS,
)


def level(x: float, vneg: float = -0.14, neg: float = -0.03, pos: float = 0.03, vpos: float = 0.14) -> str:
    if x <= vneg:
        return 'very_neg'
    if x <= neg:
        return 'neg'
    if x >= vpos:
        return 'very_pos'
    if x >= pos:
        return 'pos'
    return 'neutral'


def asp_level(x: float, t: float = 0.035) -> str:
    return 'neg' if x <= -t else 'pos' if x >= t else 'none'


# Ambang fuzzifikasi yang dapat dikalibrasi (Revisi-3 Tahap 3 & Eksperimen Volatilitas BEI).
# sent  : (very_neg, neg, pos, very_pos) untuk sentimen efektif
# trend : (oversold, down, up, overextended) jarak harga terhadap MA-20
# rsi   : (oversold, bearish, bullish, overbought) RSI-14
# vol   : (low, high) volatilitas harian 20 hari terkalibrasi distribusi BEI (mean ~0.021)
FUZZY_PARAMS: Dict[str, tuple] = {
    'sent': (-0.18, -0.02, 0.22, 0.36),
    # Revisi-3 Tahap 3 (dipilih pada validasi): tren 0.75x ambang lama, RSI (40, 47, 53, 60)
    'trend': (-0.0338, -0.009, 0.009, 0.0338),
    'rsi': (40.0, 47.0, 53.0, 60.0),
    'vol': (0.014, 0.025),
}

# Porsi skor efektif (judul + isi) untuk IHSG; sisanya diambil dari skor judul (Revisi-3 Tahap 4).
# 1.0 = perilaku lama (sepenuhnya skor efektif).
IHSG_BODY_BLEND: float = 1.0


def trend_level(x: float, th: tuple = None) -> str:
    """Fuzzifikasi jarak harga terhadap Moving Average 20 hari (MA-20) menurut Murphy (1999) & Wira (2015)."""
    t_os, t_down, t_up, t_ext = th or FUZZY_PARAMS['trend']
    if x <= t_os:
        return 'oversold'
    if x <= t_down:
        return 'down'
    if x >= t_ext:
        return 'overextended'
    if x >= t_up:
        return 'up'
    return 'flat'


def rsi_level(rsi: float, th: tuple = None) -> str:
    """Fuzzifikasi Relative Strength Index (RSI-14) menurut Wilder (1978), Murphy (1999), & Wira (2015)."""
    r_os, r_bear, r_bull, r_ob = th or FUZZY_PARAMS['rsi']
    if rsi <= r_os:
        return 'oversold'
    if rsi <= r_bear:
        return 'bearish'
    if rsi >= r_ob:
        return 'overbought'
    if rsi >= r_bull:
        return 'bullish'
    return 'neutral'


def delta_level(x: float, t: float = 0.03) -> str:
    return 'improving' if x >= t else 'deteriorating' if x <= -t else 'stable'


def vol_level(x: float, th: tuple = None) -> str:
    """Fuzzifikasi volatilitas 20 hari terkalibrasi distribusi emiten BEI."""
    v_lo, v_hi = th or FUZZY_PARAMS['vol']
    return 'high' if x >= v_hi else 'low' if x <= v_lo else 'normal'


def regime_level(ma20_50: float, trend: float = 0.0, rsi: float = 50.0) -> str:
    """Deteksi rezim pasar kausal berbasis jarak MA-20 terhadap MA-50 (±2,5%)."""
    if ma20_50 >= 0.025:
        return 'bull_trend'
    if ma20_50 <= -0.025:
        return 'bear_trend'
    return 'sideways'


def fear_level(x: float, t: float = 0.15) -> str:
    return 'high' if x >= t else 'none'


def credibility_level(clickbait_ratio: float, avg_discrepancy: float) -> str:
    """Klasifikasi kredibilitas berita terkalibrasi pada distribusi korpus berita finansial Indonesia."""
    if clickbait_ratio >= 0.35 or avg_discrepancy >= 0.38:
        return 'clickbait_heavy'
    if clickbait_ratio <= 0.15 and avg_discrepancy <= 0.25:
        return 'high_verified'
    return 'moderate'


def fuzzify(f: Dict[str, Any], params: Dict[str, tuple] = None) -> Dict[str, str]:
    """Memetakan metrik kuantitatif hasil ekstraksi berita & harga ke label linguistik terkalibrasi.
    params opsional menimpa FUZZY_PARAMS (dipakai skrip kalibrasi)."""
    p = dict(FUZZY_PARAMS)
    if params:
        p.update(params)
    s_vneg, s_neg, s_pos, s_vpos = p['sent']
    return {
        'sent': level(f.get('sent_effective', f.get('sent_ma3', 0.0)), vneg=s_vneg, neg=s_neg, pos=s_pos, vpos=s_vpos),
        'sent_head': level(f.get('sent_headline_only', 0.0), vneg=-0.14, neg=-0.02, pos=0.06, vpos=0.15),
        'delta': delta_level(f.get('sent_delta', 0.0), t=0.03),
        'trend': trend_level(f.get('trend', 0.0), p['trend']),
        'rsi': rsi_level(f.get('rsi', 50.0), p['rsi']),
        'vol': vol_level(f.get('vol', 0.010), p.get('vol')),
        'regime': regime_level(f.get('ma20_50', 0.0), f.get('trend', 0.0), f.get('rsi', 50.0)),
        'fear': fear_level(f.get('fear', 0.0)),
        'credibility': credibility_level(f.get('clickbait_ratio', 0.0), f.get('avg_discrepancy', 0.0)),
        'mon': asp_level(f.get('a_monetary', 0.0), 0.035),
        'rupiah': asp_level(f.get('a_rupiah_fx', 0.0), 0.06),
        'fin': asp_level(f.get('a_financial', 0.0), 0.10),
        'infl': asp_level(f.get('a_inflation', 0.0), 0.035),
        'comm': asp_level(f.get('a_commodity_sector', 0.0), 0.05),
        'econ': asp_level(f.get('econ', 0.0), 0.05),
        'mkt': asp_level(f.get('a_market', 0.0), 0.05),
        'volume': 'low' if f.get('n', 0) <= 2 else 'high' if f.get('n', 0) >= 10 else 'normal',
    }


def make_facts(
    headlines: Union[List[str], List[Dict[str, Any]]],
    trend: float = 0.0,
    vol: float = 0.010,
    prev_sent: float = 0.0,
    filler: bool = False,
    rsi: float = 50.0,
    ticker: str = "^JKSE",
    ma20_50: float = 0.0,
    opinion_weight: float = 1.0,
    use_target_weighting: bool = False,
) -> Dict[str, Any]:
    """
    Membangun kamus fakta numerik dari daftar artikel berita (masing-masing punya Headline + Isi Berita)
    serta indikator teknikal saham.
    Mendukung input berupa List[Dict] (artikel lengkap dengan headline & body) maupun List[str] (headline/teks).
    """
    target_kws: Optional[List[str]] = None
    if use_target_weighting and ticker and ticker != "^JKSE":
        from .indo_market import get_ticker_metadata
        target_kws = get_ticker_metadata(ticker).get("keywords")

    analyzed_articles: List[Dict[str, Any]] = []

    for item in headlines or []:
        if isinstance(item, dict):
            h_text = str(item.get("headline") or item.get("title") or "").strip()
            b_text = str(item.get("body") or item.get("description") or "").strip()
            if not h_text:
                continue
            item_kws = target_kws if (item.get("scope") == "TICKER_SPECIFIC" and target_kws) else None
            art = analyze_article_headline_vs_body(
                headline=h_text,
                body=b_text,
                source=str(item.get("source") or "Media Finansial"),
                url=str(item.get("url") or ""),
                published_at=str(item.get("published_at") or ""),
                scope=str(item.get("scope") or "MACRO_IHSG"),
                target_keywords=item_kws,
            )
            # Bobot Time-Decay & Sesi Bursa + Info Klaster Duplikat
            art["time_weight"] = float(item.get("time_weight", 1.0))
            art["cluster_size"] = int(item.get("cluster_size", 1))
            art["also_covered_by"] = list(item.get("also_covered_by", []))
            art["is_cluster_duplicate"] = bool(item.get("is_cluster_duplicate", False))
            for k in ("session", "absorption_lag", "published_at_wib"):
                if k in item:
                    art[k] = item[k]
            analyzed_articles.append(art)
        elif isinstance(item, str) and item.strip():
            raw = item.strip()
            # Jika user memisahkan Judul dan Isi dengan tanda "||" di textarea simulator
            if "||" in raw:
                parts = raw.split("||", 1)
                h_text, b_text = parts[0].strip(), parts[1].strip()
            else:
                h_text, b_text = raw, ""
            art = analyze_article_headline_vs_body(
                headline=h_text,
                body=b_text,
                source="Simulator Input",
                scope="TICKER_SPECIFIC" if ticker != "^JKSE" else "MACRO_IHSG",
            )
            analyzed_articles.append(art)

    n = len(analyzed_articles)
    if n == 0:
        empty_facts: Dict[str, Any] = {
            'n': 0,
            'sent_effective': 0.0,
            'sent_headline_only': 0.0,
            'sent_ma3': 0.0,
            'sent_delta': -prev_sent,
            'trend': float(trend),
            'ma20_50': float(ma20_50),
            'rsi': float(rsi),
            'vol': float(vol),
            'fear': 0.0,
            'avg_discrepancy': 0.0,
            'clickbait_count': 0,
            'confirmed_count': 0,
            'divergent_count': 0,
            'clickbait_ratio': 0.0,
            'ticker_specific_count': 0,
            'macro_news_count': 0,
            'factual_count': 0,
            'opinion_count': 0,
            'econ': 0.0,
            'fin': 0.0,
            'articles_analysis': [],
        }
        for a in ASPECTS:
            empty_facts['a_' + a] = 0.0
        return empty_facts

    # Pisahkan berita spesifik saham vs berita makro IHSG untuk agregasi dua tingkat
    ticker_arts = [a for a in analyzed_articles if a["scope"] == "TICKER_SPECIFIC"]
    macro_arts = [a for a in analyzed_articles if a["scope"] != "TICKER_SPECIFIC"]

    def _weighted_avg(arts: List[Dict[str, Any]], key: str) -> float:
        if not arts:
            return 0.0
        weights = [
            0.0 if a.get("is_cluster_duplicate") else (
                float(a.get("source_weight", 1.0))
                * float(a.get("time_weight", 1.0))
                * (float(opinion_weight) if a.get("news_kind") == "SPECULATIVE_OPINION" else 1.0)
            )
            for a in arts
        ]
        vals = [float(a.get(key, 0.0)) for a in arts]
        if sum(weights) <= 0:
            return float(np.mean(vals))
        return float(np.average(vals, weights=weights))

    if ticker != "^JKSE" and ticker_arts and macro_arts:
        # 65% Berita Spesifik Emiten + 35% Berita Makroekonomi/IHSG
        sent_eff = 0.65 * _weighted_avg(ticker_arts, "effective_score") + 0.35 * _weighted_avg(macro_arts, "effective_score")
        sent_head = 0.65 * _weighted_avg(ticker_arts, "headline_score") + 0.35 * _weighted_avg(macro_arts, "headline_score")
        sent_body = 0.65 * _weighted_avg(ticker_arts, "body_score") + 0.35 * _weighted_avg(macro_arts, "body_score")
    else:
        sent_eff = _weighted_avg(analyzed_articles, "effective_score")
        sent_head = _weighted_avg(analyzed_articles, "headline_score")
        sent_body = _weighted_avg(analyzed_articles, "body_score")

    if ticker == "^JKSE" and IHSG_BODY_BLEND != 1.0:
        # Revisi-3 Tahap 4: campuran skor efektif dan skor judul khusus berita makro IHSG
        sent_eff = IHSG_BODY_BLEND * sent_eff + (1.0 - IHSG_BODY_BLEND) * sent_head

    # Hitung agregasi aspek
    asp_Buckets: Dict[str, List[float]] = {a: [] for a in ASPECTS}
    asp_time_w: Dict[str, List[float]] = {a: [] for a in ASPECTS}
    fear_hits = 0
    for art in analyzed_articles:
        for k, v in art["aspect_scores"].items():
            if k in asp_Buckets:
                asp_Buckets[k].append(v * art["source_weight"])
                asp_time_w[k].append(art.get("time_weight", 1.0))
        # Fear diukur dari isi berita (jika ada) atau judul yang terkonfirmasi
        if "has_fear_token" in art:
            if art["has_fear_token"]:
                fear_hits += 1
        else:
            check_text = art["body"] if art["body"] else art["headline"]
            if any(LEXICON.get(w, 0.0) <= -0.70 for w in preprocess(check_text)):
                fear_hits += 1

    clickbait_count = sum(1 for a in analyzed_articles if a["verification_status"] == "CLICKBAIT_EXAGGERATED")
    confirmed_count = sum(1 for a in analyzed_articles if a["verification_status"] == "CONFIRMED_CONSISTENT")
    divergent_count = sum(1 for a in analyzed_articles if a["verification_status"] == "DIVERGENT_CONTENT")
    avg_disc = float(np.mean([a["discrepancy"] for a in analyzed_articles]))

    f: Dict[str, Any] = {
        'n': n,
        'sent_effective': round(float(sent_eff), 4),
        'sent_headline_only': round(float(sent_head), 4),
        'sent_body_only': round(float(sent_body), 4),
        'sent_ma3': round(float(sent_eff), 4),  # Alias kompatibilitas
        'sent_delta': round(float(sent_eff - prev_sent), 4),
        'trend': round(float(trend), 4),
        'ma20_50': round(float(ma20_50), 4),
        'rsi': round(float(rsi), 2),
        'vol': round(float(vol), 4),
        'fear': round(float(fear_hits / n), 4),
        'avg_discrepancy': round(avg_disc, 4),
        'clickbait_count': clickbait_count,
        'confirmed_count': confirmed_count,
        'divergent_count': divergent_count,
        'clickbait_ratio': round(float(clickbait_count / n), 4),
        'ticker_specific_count': len(ticker_arts),
        'macro_news_count': len(macro_arts),
        'factual_count': sum(1 for a in analyzed_articles if a.get("news_kind") != "SPECULATIVE_OPINION"),
        'opinion_count': sum(1 for a in analyzed_articles if a.get("news_kind") == "SPECULATIVE_OPINION"),
        'articles_analysis': analyzed_articles,
    }

    for k, vals in asp_Buckets.items():
        tw = asp_time_w[k]
        if vals and sum(tw) > 0:
            # Rata-rata berbobot waktu (identik dengan rata-rata biasa bila semua time_weight = 1)
            f['a_' + k] = round(float(np.average(vals, weights=tw)), 4)
        else:
            f['a_' + k] = round(float(np.mean(vals)) if vals else 0.0, 4)

    f['econ'] = round(
        float(np.mean([f['a_economy'], f['a_inflation'], f['a_commodity_sector']])), 4
    )
    f['fin'] = round(
        float(np.mean([f['a_financial'], f['a_monetary'], f['a_rupiah_fx']])), 4
    )
    return f
