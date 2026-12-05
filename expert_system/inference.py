"""
Mesin Inferensi Forward Chaining & Certainty Factor MYCIN (Keputusan Murni BUY vs SELL)
Dilengkapi Natural Language Explanation Generator (Reason to Buy & Reason to Sell)
sesuai masukan Dosen Penguji Sistem Pakar.
"""

from typing import Dict, Any, List, Tuple, Optional
from .rules import RULES, MIN_CF, MIN_MARGIN, PURE_NEWS_RULES, LOW_NEWS_CF_SCALE
from .nlp import ASPECT_LABELS_ID

# Baseline sentimen rata-rata pada split latih kronologis (1.590 hari bursa, ALIGN market hours)
SENT_BASELINE_FULL = 0.0943
SENT_BASELINE_HEAD = 0.0352

# Bobot tie-breaker (dikaji pada split validasi): (w_sentimen, w_tren, w_rsi)
# tie_score = (sent - baseline) * w_sentimen - tren * w_tren - (rsi - 50) * w_rsi
# w_tren > 0 berarti mean-reversion (Wira 2015; May 2017); w_tren < 0 berarti mengikuti tren (Murphy 1999).
TIE_WEIGHTS = (0.25, 0.60, 0.002)  # dipilih pada validasi Experiment; sebelumnya (0.35, 0.60, 0.003)


def combine_cf(a: float, b: float) -> float:
    """
    Rumus kombinasi Certainty Factor MYCIN lengkap (mendukung CF negatif / disbelief):
        a, b >= 0 : a + b * (1 - a)
        a, b <  0 : a + b * (1 + a)
        beda tanda: (a + b) / (1 - min(|a|, |b|))
    Untuk CF positif hasilnya identik dengan rumus CF_1 + CF_2 * (1 - CF_1) (Wildan & Sari, 2022 [5]).
    """
    if a >= 0.0 and b >= 0.0:
        return a + b * (1.0 - a)
    if a < 0.0 and b < 0.0:
        return a + b * (1.0 + a)
    denom = 1.0 - min(abs(a), abs(b))
    return (a + b) / denom if denom > 0.0 else 0.0


def infer(
    F: Dict[str, str],
    raw_facts: Optional[Dict[str, Any]] = None,
    rule_cfs: Optional[Dict[str, float]] = None,
    min_cf: Optional[float] = None,
    min_margin: Optional[float] = None,
    rules: Optional[List[Tuple]] = None,
    tie_weights: Optional[Tuple[float, float, float]] = None,
) -> Tuple[str, Dict[str, float], List[Dict[str, Any]], Dict[str, Any]]:
    """
    Forward chaining pada 15 aturan produksi IF-THEN + kombinasi Certainty Factor MYCIN.
    Rumus kombinasi MYCIN (Wildan & Sari, 2022 [5]), lihat combine_cf():
        CF_gabungan = CF_1 + CF_2 * (1 - CF_1)   (untuk CF positif)
    CF aturan boleh negatif: aturan yang di data latih lebih sering salah daripada benar
    mengurangi keyakinan pada aksinya sendiri. Aturan ber-CF 0 dinonaktifkan.

    Parameter opsional rule_cfs / min_cf / min_margin dipakai skrip evaluasi untuk
    menguji konfigurasi kalibrasi tanpa mengubah basis pengetahuan.

    Mengembalikan:
        best_decision: 'BUY' | 'SELL'
        cf_summary: {'BUY': float, 'SELL': float}
        fired_rules: daftar aturan yang aktif beserta alasan manusia & referensi pakar
        trace: rincian langkah inferensi, alasan utama (Reason to Buy / Sell), dan ringkasan eksekutif
    """
    cf: Dict[str, float] = {'BUY': 0.0, 'SELL': 0.0}
    fired: List[Dict[str, Any]] = []
    compounding_steps: Dict[str, List[Dict[str, Any]]] = {'BUY': [], 'SELL': []}
    reasons_to_buy: List[str] = []
    reasons_to_sell: List[str] = []

    gate_cf = MIN_CF if min_cf is None else min_cf
    gate_margin = MIN_MARGIN if min_margin is None else min_margin
    n_articles = int(raw_facts.get('n', 0)) if raw_facts else 0
    low_news_dampened = (0 < n_articles <= 2)

    for rule_tuple in (RULES if rules is None else rules):
        rid, name, cond, act, c, src, if_text = rule_tuple[:7]
        human_reason = rule_tuple[7] if len(rule_tuple) > 7 else src
        if rule_cfs is not None:
            c = float(rule_cfs.get(rid, c))
        if c == 0.0:
            continue  # aturan dinonaktifkan oleh kalibrasi
        if low_news_dampened and rid in PURE_NEWS_RULES:
            c = round(c * LOW_NEWS_CF_SCALE, 2)

        if cond(F):
            prev_cf = cf[act]
            new_cf = combine_cf(prev_cf, c)
            cf[act] = new_cf

            rule_entry = {
                "id": rid,
                "name": name,
                "action": act,
                "rule_cf": c,
                "condition": if_text,
                "source": src,
                "human_reason": human_reason,
            }
            fired.append(rule_entry)

            compounding_steps[act].append({
                "rule_id": rid,
                "rule_name": name,
                "rule_cf": c,
                "prev_cf": round(prev_cf, 4),
                "formula": (
                    f"{prev_cf:.2f} + {c:.2f} × (1 - {prev_cf:.2f}) = {new_cf:.2f}"
                    if prev_cf >= 0.0 and c >= 0.0
                    else f"MYCIN({prev_cf:.2f}, {c:+.2f}) = {new_cf:.2f}"
                ),
                "result_cf": round(new_cf, 4),
            })

            # Hanya aturan ber-CF positif yang menjadi alasan pendukung aksinya.
            if c > 0.0:
                if act == 'BUY':
                    reasons_to_buy.append(f"[{rid} - {name}] {human_reason}")
                else:
                    reasons_to_sell.append(f"[{rid} - {name}] {human_reason}")

    # Tambahkan alasan berbasis data faktual dari raw_facts jika tersedia
    headline_vs_body_insight = ""
    if raw_facts:
        sent_eff = float(raw_facts.get('sent_effective', 0.0))
        sent_head = float(raw_facts.get('sent_headline_only', 0.0))
        cb_count = int(raw_facts.get('clickbait_count', 0))
        conf_count = int(raw_facts.get('confirmed_count', 0))
        div_count = int(raw_facts.get('divergent_count', 0))
        n_art = int(raw_facts.get('n', 0))

        if n_art > 0:
            headline_vs_body_insight = (
                f"Dari {n_art} berita yang dianalisis, skor rata-rata Headline adalah {sent_head:+.3f} "
                f"sedangkan skor efektif setelah verifikasi Isi Berita adalah {sent_eff:+.3f} "
                f"({conf_count} berita terkonfirmasi fakta isi, {cb_count} headline hiperbolis/clickbait didiskon, "
                f"dan {div_count} berita memiliki divergensi judul vs isi)."
            )

        # Tambahkan bukti aspek terkuat ke dalam alasan
        aspect_keys = [
            ('a_monetary', 'monetary'),
            ('a_rupiah_fx', 'rupiah_fx'),
            ('a_financial', 'financial'),
            ('a_inflation', 'inflation'),
            ('a_commodity_sector', 'commodity_sector'),
            ('a_economy', 'economy'),
            ('a_market', 'market'),
        ]
        for fk, ak in aspect_keys:
            val = float(raw_facts.get(fk, 0.0))
            label_id = ASPECT_LABELS_ID.get(ak, ak)
            if val >= 0.05:
                reasons_to_buy.append(
                    f"Sentimen aspek {label_id} bernilai positif ({val:+.3f}) dari hasil pembacaan isi berita."
                )
            elif val <= -0.05:
                reasons_to_sell.append(
                    f"Sentimen aspek {label_id} bernilai negatif ({val:+.3f}) yang memberikan tekanan pada pasar."
                )

    # Penentuan Keputusan Murni Binary: BUY vs SELL dengan gerbang MIN_CF & MIN_MARGIN
    buy_cf = cf['BUY']
    sell_cf = cf['SELL']
    margin = abs(buy_cf - sell_cf)
    max_cf = max(buy_cf, sell_cf)
    low_confidence_fallback = False

    articles_analysis = raw_facts.get('articles_analysis', []) if raw_facts else []
    has_body_articles = any(bool(a.get('body')) for a in articles_analysis)
    sent_baseline = SENT_BASELINE_FULL if has_body_articles else SENT_BASELINE_HEAD

    if buy_cf > sell_cf and max_cf >= gate_cf and margin >= gate_margin:
        best = 'BUY'
        if margin >= 0.35:
            confidence_tier = "Sangat Kuat"
        elif margin >= 0.15:
            confidence_tier = "Kuat"
        else:
            confidence_tier = "Moderat (Unggul Tipis)"
        resolution_reason = (
            f"Rekomendasi BUY terpilih dengan CF {buy_cf:.2f} mengungguli SELL (CF {sell_cf:.2f}) "
            f"dengan selisih keyakinan +{margin:.2f} (Kategori: {confidence_tier})."
        )
    elif sell_cf > buy_cf and max_cf >= gate_cf and margin >= gate_margin:
        best = 'SELL'
        if margin >= 0.35:
            confidence_tier = "Sangat Kuat"
        elif margin >= 0.15:
            confidence_tier = "Kuat"
        else:
            confidence_tier = "Moderat (Unggul Tipis)"
        resolution_reason = (
            f"Rekomendasi SELL terpilih dengan CF {sell_cf:.2f} mengungguli BUY (CF {buy_cf:.2f}) "
            f"dengan selisih keyakinan +{margin:.2f} (Kategori: {confidence_tier})."
        )
    else:
        # Tie-breaker terkalibrasi jika CF seimbang, di bawah MIN_CF, atau selisih < MIN_MARGIN
        low_confidence_fallback = True
        sent_eff = float(raw_facts.get('sent_effective', 0.0)) if raw_facts else 0.0
        trend_val = float(raw_facts.get('trend', 0.0)) if raw_facts else 0.0
        rsi_val = float(raw_facts.get('rsi', 50.0)) if raw_facts else 50.0

        # Skor komposit tie-breaker: sentimen efektif vs baseline latih + mean-reversion jangka pendek (Wira 2015; May 2017)
        w_sent, w_trend, w_rsi = TIE_WEIGHTS if tie_weights is None else tie_weights
        tie_score = ((sent_eff - sent_baseline) * w_sent) - (trend_val * w_trend) - ((rsi_val - 50.0) * w_rsi)
        trigger_note = (
            f"CF tertinggi {max_cf:.2f} < MIN_CF {gate_cf:.2f}"
            if max_cf < gate_cf
            else f"selisih CF {margin:.2f} < MIN_MARGIN {gate_margin:.2f}"
        )
        if tie_score >= 0.0:
            best = 'BUY'
            cf['BUY'] = max(cf['BUY'], 0.32)
            confidence_tier = "Moderat (Tie-Breaker Bias Positif)"
            resolution_reason = (
                f"Gerbang keyakinan aktif ({trigger_note}); Tie-Breaker memilih BUY (CF tampilan {cf['BUY']:.2f}) "
                f"karena sentimen efektif ({sent_eff:+.3f} vs baseline {sent_baseline:+.3f}) dan posisi teknikal ({trend_val*100:+.1f}% vs MA-20) mendukung akumulasi."
            )
            if not reasons_to_buy:
                reasons_to_buy.append(
                    "Kondisi pasar stabil tanpa tekanan berita negatif, disertai sentimen di atas baseline dan ruang teknikal untuk akumulasi beli."
                )
        else:
            best = 'SELL'
            cf['SELL'] = max(cf['SELL'], 0.32)
            confidence_tier = "Moderat (Tie-Breaker Bias Defensif)"
            resolution_reason = (
                f"Gerbang keyakinan aktif ({trigger_note}); Tie-Breaker memilih SELL (CF tampilan {cf['SELL']:.2f}) "
                f"karena sentimen efektif ({sent_eff:+.3f} vs baseline {sent_baseline:+.3f}) atau posisi teknikal ({trend_val*100:+.1f}% vs MA-20) cenderung defensif."
            )
            if not reasons_to_sell:
                reasons_to_sell.append(
                    "Sentimen berita berada di bawah baseline atau harga sudah terentang di atas rata-rata, sehingga disarankan mengurangi risiko (Sell)."
                )

    primary_reasons = reasons_to_buy if best == 'BUY' else reasons_to_sell
    counter_reasons = reasons_to_sell if best == 'BUY' else reasons_to_buy

    buy_rule_count = sum(1 for r in fired if r["action"] == "BUY" and r["rule_cf"] > 0)
    sell_rule_count = sum(1 for r in fired if r["action"] == "SELL" and r["rule_cf"] > 0)
    net_rule_consensus = abs(buy_rule_count - sell_rule_count)
    conviction_level = (
        "Sangat Kuat (Konsensus >= 3 Aturan)"
        if net_rule_consensus >= 3
        else "Kuat (Konsensus >= 2 Aturan)"
        if net_rule_consensus >= 2
        else "Moderat"
    )

    executive_summary = (
        f"Sistem Pakar merekomendasikan {best} (CF: {cf[best]:.2f} - {confidence_tier}). "
        + (primary_reasons[0] if primary_reasons else resolution_reason)
    )

    trace = {
        "raw_winner": best,
        "final_decision": best,
        "confidence_tier": confidence_tier,
        "conviction_level": conviction_level,
        "net_rule_consensus": net_rule_consensus,
        "buy_rule_count": buy_rule_count,
        "sell_rule_count": sell_rule_count,
        "low_confidence_fallback": low_confidence_fallback,
        "low_news_dampened": low_news_dampened,
        "sent_baseline": sent_baseline,
        "resolution_reason": resolution_reason,
        "executive_summary": executive_summary,
        "headline_vs_body_insight": headline_vs_body_insight,
        "reasons_to_buy": reasons_to_buy,
        "reasons_to_sell": reasons_to_sell,
        "primary_reasons": primary_reasons,
        "counter_reasons": counter_reasons,
        "compounding_steps": compounding_steps,
        "min_cf_threshold": gate_cf,
        "min_margin_threshold": gate_margin,
        "margin": round(abs(cf['BUY'] - cf['SELL']), 4),
    }

    return best, cf, fired, trace
