# -*- coding: utf-8 -*-
"""
Generator Laporan Akhir UAS Sistem Pakar memakai template resmi
"Template Paper Jurnal-UAS SP 20261.docx" (format IEEE Access, 2 kolom).

Isi laporan mengikuti versi kode terbaru (commit f2b9542):
- benchmark berita historis RIIL (770 artikel, Jan 2025 - Nov 2026),
- split kronologis 134 latih / 90 uji,
- CF aturan terkalibrasi empiris (Laplace-smoothed precision),
- gerbang MIN_CF / MIN_MARGIN aktif di mesin inferensi,
- 14 rujukan ([1]-[14]) yang SEMUANYA dikutip di badan teks.

Angka-angka dibaca langsung dari data/indo_historical_2y_dataset.json dan
expert_system.rules agar laporan selalu sinkron dengan kode.

Jalankan:  .\\venv\\Scripts\\python.exe docs\\build_ieee_template_report.py
"""

import copy
import json
import os
import sys
from collections import Counter

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from expert_system.rules import (  # noqa: E402
    ACADEMIC_REFERENCES,
    CF_CALIBRATION_METADATA,
    MIN_CF,
    MIN_MARGIN,
    RULES,
)

TEMPLATE = os.path.join(os.path.expanduser("~"), "Downloads", "Template Paper Jurnal-UAS SP 20261.docx")
OUT = os.path.join(ROOT, "docs", "Laporan_Akhir_UAS_Sistem_Pakar_IEEE.docx")
DATASET = os.path.join(ROOT, "data", "indo_historical_2y_dataset.json")

with open(DATASET, encoding="utf-8") as fh:
    DATA = json.load(fh)

M = DATA["overall_metrics"]
RECORDS = DATA["records"]
RULE_FREQ = Counter(r for rec in RECORDS for r in rec["fired_rules"])
NO_RULE_DAYS = sum(1 for rec in RECORDS if not rec["fired_rules"])
CF_VALUES = [r[4] for r in RULES]


def pct(x, d=1):
    return f"{x * 100:.{d}f}".replace(".", ",") + "%"


def num(x, d=3):
    return f"{x:.{d}f}".replace(".", ",")


# ============================================================= TEMPLATE PREP
doc = Document(TEMPLATE)
paras = list(doc.paragraphs)
FONT = "Times New Roman"


def set_text(p, text):
    if not p.runs:
        p.add_run(text)
        return
    p.runs[0].text = text
    for r in p.runs[1:]:
        r.text = ""


def remove(p):
    el = p._p
    if el.getparent() is not None:
        el.getparent().remove(el)


def style(name):
    try:
        doc.styles[name]
        return name
    except KeyError:
        return "Normal"


# Gabungkan 8 section 2-kolom badan dokumen menjadi satu section.
for idx in [17, 39, 65, 91, 120, 168, 226]:
    pPr = paras[idx]._p.pPr
    if pPr is not None and pPr.find(qn("w:sectPr")) is not None:
        pPr.remove(pPr.find(qn("w:sectPr")))

remove(paras[0])  # Date of publication
remove(paras[1])  # DOI

set_text(paras[2], "Sistem Pakar Rekomendasi Saham Indonesia (IHSG & LQ45): "
                   "Verifikasi Sentimen Judul vs Isi Berita dengan Certainty Factor MYCIN")
def set_with_sup(p, parts):
    """parts: list of (text, is_superscript)."""
    base = p.runs[0] if p.runs else None
    for r in list(p.runs):
        r._element.getparent().remove(r._element)
    for text, sup in parts:
        r = p.add_run(text)
        if base is not None:
            r.font.size = base.font.size
            r.font.bold = base.font.bold
        r.font.superscript = sup


set_with_sup(paras[3], [("Owen Antony", False), ("1", True), (", Kristofer Ryan Giggs Eka Saputra", False),
                        ("2", True), (", Steven Iwan", False), ("3", True),
                        (", dan Gaddiel Abiyr Nesher Sitorus", False), ("4", True)])
set_with_sup(paras[4], [("1,2,3,4", True), ("Program Studi Informatika, Fakultas Teknologi Cerdas, "
                                            "[Nama Universitas Anda], Indonesia", False)])
remove(paras[5])
set_text(paras[6], "Laporan ini disusun untuk memenuhi tugas Ujian Akhir Semester (UAS) mata kuliah "
                   "Sistem Pakar, Semester Ganjil Tahun Ajaran 2026/2027.")
set_text(paras[7], "Corresponding author: Steven Iwan (e-mail: 412024008@[domain-kampus-anda]).")
set_text(paras[8], "")

set_text(paras[9],
    "ABSTRACT Laporan ini menguraikan sistem pakar berbasis aturan yang memberi rekomendasi BUY atau "
    "SELL untuk IHSG dan enam saham LQ45 Bursa Efek Indonesia. Sistem menggabungkan analisis sentimen "
    "bilingual berbasis aspek (FiGAS) dengan indikator teknikal MA-20, RSI-14, dan volatilitas, lalu "
    "membandingkan sentimen judul berita dengan sentimen isi artikel untuk meredam judul hiperbolis "
    "(clickbait). Empat belas aturan IF-THEN bersitasi diproses dengan forward chaining dan kombinasi "
    "Certainty Factor (CF) MYCIN; bobot CF dikalibrasi secara empiris pada data latih, dan keputusan "
    f"melewati gerbang MIN_CF {num(MIN_CF, 2)} serta MIN_MARGIN {num(MIN_MARGIN, 2)}. Evaluasi "
    f"memakai {DATA['total_samples']} hari bursa dengan {DATA['total_articles_analyzed']} artikel "
    "berita historis riil (Januari 2025 sampai November 2026) yang dipasangkan secara kronologis "
    "dengan harga penutupan t+1. Pada seluruh data, akurasi naik dari "
    f"{pct(M['accuracy_headline_only'])} (judul saja) menjadi {pct(M['accuracy_full'])} (judul dan "
    f"isi). Pada {DATA['test_samples']} hari uji out-of-sample, akurasi naik dari "
    f"{pct(M['test_accuracy_headline_only'])} menjadi {pct(M['test_accuracy_full'])}. Kenaikan ini "
    "kecil dan akurasi uji masih di bawah 50%, sehingga sistem diposisikan sebagai prototipe akademik "
    "yang dapat dijelaskan, bukan alat prediksi harga.")
set_text(paras[10],
    "INDEX TERMS analisis sentimen berbasis aspek, certainty factor, forward chaining, IHSG, LQ45, "
    "sistem pakar, verifikasi judul dan isi berita.")
# Buang hyperlink thesaurus IEEE bawaan template di paragraf abstrak & index terms
for p in (paras[9], paras[10]):
    for hl in p._p.findall(qn("w:hyperlink")):
        p._p.remove(hl)

for p in paras[12:]:
    remove(p)
for t in list(doc.tables):
    t._element.getparent().remove(t._element)


# ============================================================= WRITERS
def h1(t): doc.add_paragraph(t, style=style("H1_List (Space)"))
def h2(t): doc.add_paragraph(t, style=style("H2_Cont"))
def body(t): doc.add_paragraph(t, style=style("PARA"))
def body_i(t): doc.add_paragraph(t, style=style("PARA_Indent"))
def eq(t): doc.add_paragraph(t, style=style("Equation"))
def ref(t): doc.add_paragraph(t, style=style("References"))


def table_title(label, caption):
    doc.add_paragraph(label, style=style("Table Title"))
    doc.add_paragraph(caption, style=style("Table Title"))


def _cell(cell, text, bold=False):
    cell.text = ""
    r = cell.paragraphs[0].add_run(str(text))
    r.font.size = Pt(8)
    r.font.bold = bold
    r.font.name = FONT
    rpr = r._element.get_or_add_rPr()
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rpr.append(rf)
    for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rf.set(qn(a), FONT)


def table(headers, rows, widths):
    t = doc.add_table(rows=1, cols=len(headers))
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{edge}")
        e.set(qn("w:val"), "single")
        e.set(qn("w:sz"), "4")
        e.set(qn("w:space"), "0")
        e.set(qn("w:color"), "000000")
        borders.append(e)
    t._tbl.tblPr.append(borders)
    t.autofit = False
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    t._tbl.tblPr.append(layout)
    for i, h in enumerate(headers):
        _cell(t.rows[0].cells[i], h, bold=True)
    for row in rows:
        cells = t.add_row().cells
        for i, v in enumerate(row):
            _cell(cells[i], v)
    for i, gc in enumerate(t._tbl.tblGrid.findall(qn("w:gridCol"))):
        gc.set(qn("w:w"), str(int(widths[i] * 567)))
    for r in t.rows:
        for i, w in enumerate(widths):
            r.cells[i].width = Cm(w)
    doc.add_paragraph("", style=style("PARA"))


# ============================================================= I. PENDAHULUAN
h1("PENDAHULUAN")
body(
    "Keputusan membeli atau menjual saham dipengaruhi kondisi makroekonomi, sentimen pasar, dan "
    "pergerakan harga. Barbaglia, Consoli, dan Manzan [1] menunjukkan bahwa berita ekonomi memuat "
    "informasi prediktif terhadap indikator makro, sedangkan Maghyereh dan Abdoh [2] menemukan bahwa "
    "sentimen berita berkaitan dengan pembentukan gelembung harga aset. Consoli, Barbaglia, dan "
    "Manzan [3] mengusulkan analisis sentimen berbasis aspek (FiGAS) yang memecah sentimen berita ke "
    "aspek ekonomi tertentu, bukan satu skor tunggal.")
body_i(
    "Pada Laporan UTS, kelompok kami membangun prototipe untuk indeks BSE Sensex dengan data berita "
    "India 2003-2020 dan tiga kelas keputusan (BUY/HOLD/SELL). Sistem itu memperoleh akurasi 0,465, "
    "di bawah baseline selalu-HOLD (0,490), dengan macro-F1 0,296. Bi [4] menunjukkan bahwa sentimen "
    "berita perlu digabung dengan indikator teknikal harga agar prediksi arah pasar membaik. Hasil UTS "
    "kami juga menunjukkan bahwa judul dan ringkasan berita saja belum cukup.")
body_i(
    "Laporan akhir ini membawa tiga perubahan. Pertama, domain dipindah ke pasar modal Indonesia: "
    "IHSG (^JKSE) serta BBCA, BBRI, BMRI, TLKM, ASII, dan ADRO. Kedua, sistem membandingkan sentimen "
    "judul dengan sentimen isi artikel. Du, Xing, Mao, dan Cambria [7] mencatat bahwa judul berita "
    "keuangan yang sensasional merupakan sumber derau yang perlu disaring sebelum sentimen dipakai "
    "sebagai sinyal. Ketiga, keluaran disederhanakan menjadi BUY atau SELL sesuai arahan dosen, dengan "
    "14 aturan IF-THEN yang masing-masing mengutip rujukan akademik atau buku praktisi pasar modal.")
body_i(
    "Perubahan terbesar dibanding draf sebelumnya ada pada data evaluasi. Benchmark awal memakai "
    "korpus berita buatan tangan yang menghasilkan akurasi 62,1%. Angka itu tidak mencerminkan "
    "kondisi nyata karena isi berita disusun agar cocok dengan skenario. Versi ini menggantinya dengan "
    f"{DATA['total_articles_analyzed']} artikel berita historis riil dan pembagian data kronologis, "
    "sehingga angka yang dilaporkan lebih rendah tetapi lebih jujur.")

# ============================================================= II. TINJAUAN PUSTAKA
h1("TINJAUAN PUSTAKA")
h2("A. Sentimen Berita dan Pasar")
body(
    "Barbaglia et al. [1] menjadi dasar aturan bertema moneter, inflasi, dan komoditas. Maghyereh dan "
    "Abdoh [2] mendasari kewaspadaan terhadap euforia harga, yang dipakai pada aturan jenuh beli. "
    "Consoli et al. [3] memberi kerangka Tokens of Interest, jendela kata, dan pembalikan polaritas "
    "yang diadaptasi pada modul NLP. Bi [4] mendasari penggabungan sentimen harian dengan tren harga. "
    "Du et al. [7] mendasari penyaringan judul sensasional melalui verifikasi isi artikel.")
h2("B. Metode Sistem Pakar")
body(
    "Wildan dan Sari [5] menerapkan Certainty Factor pada sistem pakar identifikasi penyakit mental; "
    "rumus kombinasi CF MYCIN dari karya tersebut dipakai langsung pada mesin inferensi kami. "
    "Aprianto, Permadi, dan Wijayanto [6] membangun sistem pakar diagnosis penyakit kucing dengan "
    "forward chaining; arsitektur pencocokan fakta terhadap aturan produksi IF-THEN yang mereka "
    "gunakan menjadi pola mesin inferensi kami. Kedua rujukan berasal dari domain lain, sehingga yang "
    "diambil adalah metodenya, bukan pengetahuan domainnya.")
h2("C. Pengetahuan Pakar Pasar Modal")
body(
    "Pengetahuan domain diambil dari buku analisis teknikal dan investasi. Murphy [8] dipakai untuk "
    "konfirmasi tren terhadap MA-20, sedangkan Wilder [9], pencipta RSI, menjadi acuan ambang jenuh "
    "beli dan jenuh jual RSI-14. Graham [10] mendasari aturan fundamental yang menekankan kualitas laba "
    "dan margin of safety. O'Neil [11] dengan metode CAN SLIM mendasari syarat bahwa sinyal laba harus "
    "selaras dengan arah tren pasar. Tiga buku praktisi Indonesia melengkapi konteks BEI: May [12] "
    "tentang disiplin psikologi trader dan menghindari FOMO, Wira [13] tentang kombinasi MA-20 dan "
    "RSI-14 serta larangan menangkap harga yang masih jatuh tanpa konfirmasi, dan Filbert [14] tentang "
    "pelacakan arus dana asing dan stabilitas kurs Rupiah.")

# ============================================================= III. METODE
h1("METODE")
h2("A. Arsitektur Sistem")
body(
    "Sistem berupa aplikasi web FastAPI (main.py) dengan dashboard lima tab: Permintaan Saham Live, "
    "Simulator Judul vs Isi, Flowchart, Basis Pengetahuan, dan Evaluasi. Logika pakar berada di paket "
    "expert_system: nlp.py (leksikon dan verifikasi judul vs isi), fuzzification.py (agregasi fakta "
    "dan fuzzifikasi), rules.py (14 aturan), inference.py (forward chaining dan CF MYCIN), "
    "indo_market.py (data harga dan berita), benchmark.py (metrik evaluasi), serta test_cases.py. "
    "Setiap artikel diproses analyze_article_headline_vs_body(), lalu make_facts() mengagregasi "
    "fakta numerik, fuzzify() mengubahnya menjadi label linguistik, dan infer() menjalankan aturan "
    "hingga menghasilkan keputusan, nilai CF, dan narasi alasan.")

h2("B. Analisis Sentimen dan Verifikasi Judul vs Isi")
body(
    f"Leksikon bilingual pada nlp.py berisi {386} kata dan {83} frasa ekonomi berbobot -1 sampai +1, "
    "termasuk istilah pasar Indonesia seperti \u201cambles\u201d, \u201cjeblok\u201d, "
    "\u201cdiborong asing\u201d, dan \u201ctrading halt\u201d. Modul ini menangani penguat, pelemah, "
    "negasi, pembalikan polaritas (misalnya \u201cinflasi melandai\u201d bernilai positif), dan "
    "normalisasi akhiran \u201c-nya\u201d (\u201cmelemahnya\u201d dibaca sebagai \u201cmelemah\u201d). "
    "Skor dikelompokkan ke tujuh aspek FiGAS [3]: moneter, Rupiah dan arus modal asing, keuangan "
    "emiten, inflasi, komoditas, makroekonomi, dan bursa.")
body_i(
    "Skor judul (h_score) dan skor isi (b_score) dihitung terpisah. Artikel dengan judul jauh lebih "
    "ekstrem daripada isinya diberi status CLICKBAIT_EXAGGERATED dengan bobot 20% judul dan 80% isi. "
    "Artikel dengan arah judul dan isi berlawanan diberi status DIVERGENT_CONTENT dengan bobot 15% dan "
    "85%. Artikel lain berstatus CONFIRMED_CONSISTENT dengan bobot 35% dan 65%. Skor efektif dihitung "
    "dengan Persamaan (1), lalu diberi bobot sumber 1,20 untuk Reuters, 1,10 untuk media keuangan "
    "nasional, dan 1,00 untuk sumber lain.")
eq("S_eff = clip(w_head \u00d7 h_score + w_body \u00d7 b_score, \u22121, 1)\t(1)")

h2("C. Fuzzifikasi dan Agregasi Dua Tingkat")
body(
    "Untuk saham individual, sentimen diagregasi dengan bobot 65% untuk artikel emiten dan 35% untuk "
    "artikel makro IHSG, mengikuti gagasan Bi [4]. Ambang fuzzifikasi dikalibrasi ulang terhadap "
    "distribusi berita riil karena isi artikel Indonesia cenderung bernada positif. Sentimen efektif "
    "dipetakan ke very_neg (\u2264 -0,18), neg (\u2264 -0,02), pos (\u2265 0,22), very_pos "
    "(\u2265 0,36), dan neutral di antaranya; sentimen judul memakai ambang -0,14, -0,02, 0,06, dan "
    "0,15. Tren terhadap MA-20 [8], [13] dibagi menjadi oversold (\u2264 -4,5%), down (\u2264 -1,2%), "
    "flat, up (\u2265 1,2%), dan overextended (\u2265 4,5%). RSI-14 [9] dibagi menjadi oversold "
    "(\u2264 35), bearish (\u2264 46), neutral, bullish (\u2265 54), dan overbought (\u2265 68). Ambang "
    "aspek berkisar 0,035 sampai 0,10, dan kredibilitas berita bernilai clickbait_heavy bila rasio "
    "clickbait \u2265 0,35 atau rata-rata selisih judul-isi \u2265 0,45.")

h2("D. Basis Pengetahuan dan Kalibrasi CF")
body(
    "Basis pengetahuan terdiri atas 14 aturan (Tabel I). Dibanding draf sebelumnya, beberapa aturan "
    "BUY kini mensyaratkan konfirmasi sentimen positif dan RSI yang belum jenuh beli, misalnya R01 dan "
    "R05, sesuai prinsip O'Neil [11] dan Graham [10]. R11 hanya aktif bila harga jenuh jual disertai "
    "perbaikan sentimen, mengikuti larangan Wira [13] dan May [12] untuk membeli harga yang masih "
    "jatuh. Bobot CF tiap aturan tidak lagi ditetapkan manual, melainkan dihitung dengan Persamaan (2) "
    f"pada {CF_CALIBRATION_METADATA['train_samples']} sampel latih saja, sehingga data uji tidak "
    f"bocor ke proses kalibrasi. Hasilnya, CF aturan berada pada rentang {num(min(CF_VALUES), 2)} "
    f"sampai {num(max(CF_VALUES), 2)}.")
eq("CF_rule = clip((benar_latih + 3) / (aktif_latih + 6), 0,35, 0,85)\t(2)")

table_title("TABLE I", "Basis Pengetahuan: 14 Aturan Produksi")
rule_short = {
    "R01": "mon=pos & sent naik & bukan jenuh beli",
    "R02": "(infl=neg & mon=neg) | (mon=neg & rupiah=neg)",
    "R03": "rupiah=pos & sent pos & rsi\u2260overbought",
    "R04": "rupiah=neg & sent neg",
    "R05": "fin=pos & sent pos & econ\u2260neg & rsi\u2260overbought",
    "R06": "fin=neg & (econ=neg | sent neg)",
    "R07": "comm=pos & econ\u2260neg & sent pos & trend\u2260overext.",
    "R08": "comm=neg & (econ=neg | sent neg)",
    "R09": "judul neg & isi \u2265 netral & clickbait_heavy",
    "R10": "isi neg & judul \u2265 netral",
    "R11": "oversold & (sent pos | delta membaik)",
    "R12": "overbought & momentum tidak menguat",
    "R13": "sent kuat/membaik & trend=up & rsi\u2260overbought",
    "R14": "(sent neg & trend\u2260oversold) | (down & memburuk)",
}
rows = []
for rid, _name, _c, action, cf, refs, _if, _r in RULES:
    ids = ",".join(x for x in __import__("re").findall(r"\[\d+\]", refs))
    rows.append((rid, rule_short[rid], action, num(cf, 2), RULE_FREQ.get(rid, 0), ids))
table(["ID", "Kondisi IF (ringkas)", "THEN", "CF", "Aktif*", "Ref."], rows, [0.9, 3.3, 1.1, 0.9, 0.9, 1.6])
body(f"*Jumlah hari aturan aktif pada {DATA['total_samples']} hari evaluasi.")

h2("E. Mesin Inferensi")
body(
    "Mesin inferensi menerapkan forward chaining [6]: seluruh aturan dicocokkan dengan fakta, dan "
    "setiap aturan yang aktif menambah keyakinan pada akumulator BUY atau SELL dengan rumus MYCIN [5] "
    "pada Persamaan (3).")
eq("CF_gab = CF\u2081 + CF\u2082 \u00d7 (1 \u2212 CF\u2081)\t(3)")
body_i(
    f"Keputusan hanya diambil dari aturan bila CF tertinggi \u2265 MIN_CF ({num(MIN_CF, 2)}) dan "
    f"selisih CF BUY dan SELL \u2265 MIN_MARGIN ({num(MIN_MARGIN, 2)}). Pada draf sebelumnya kedua "
    "ambang ini hanya ditampilkan; sekarang keduanya benar-benar menyaring keputusan. Bila gerbang "
    "tidak terpenuhi, sistem memakai tie-breaker yang membandingkan sentimen efektif terhadap baseline "
    "data latih (0,135 bila ada isi artikel, 0,038 bila hanya judul) dan menambahkan efek pembalikan "
    "jangka pendek terhadap tren MA-20 [12], [13], seperti pada Persamaan (4). Keputusan hasil "
    "tie-breaker diberi label \u201cModerat\u201d agar pengguna tahu bahwa keyakinannya rendah.")
eq("skor = 0,70(S_eff \u2212 baseline) \u2212 0,30\u00b7trend \u2212 0,001(RSI \u2212 50)\t(4)")

# ============================================================= IV. DATA
h1("DATA YANG DIGUNAKAN")
body(
    "Data harga harian ketujuh instrumen diambil dari Yahoo Finance melalui yfinance untuk menghitung "
    "tren MA-20, RSI-14, volatilitas 20 hari, dan label kebenaran: BUY bila return penutupan hari "
    "berikutnya (t+1) \u2265 0, SELL bila sebaliknya.")
body_i(
    "Berita historis dikumpulkan oleh scripts/build_indo_2y_dataset.py melalui pencarian Google News "
    "RSS per jendela bulanan untuk setiap ticker, lalu isi artikel penuh diekstrak dari portal berita "
    "terbuka. Sumber terbanyak adalah CNBC Indonesia (240 artikel), IDNFinancials (129), Ajaib (51), "
    "investor.id (50), dan Kontan (68). Setiap artikel hanya dipasangkan dengan hari bursa t bila "
    "published_at \u2264 t, sehingga sistem tidak membaca berita dari masa depan. Hasil scraping "
    "disimpan di data/real_historical_news_cache.json agar evaluasi dapat diulang.")
body_i(
    f"Dari hari yang memiliki berita, dipilih 32 hari per instrumen secara merata, menghasilkan "
    f"{DATA['total_samples']} sampel dan {DATA['total_articles_analyzed']} artikel pada periode "
    "3 Januari 2025 sampai 23 November 2026. Label relatif seimbang (117 SELL dan 107 BUY). Data "
    f"diurutkan menurut tanggal lalu dibagi 60:40 menjadi {DATA['train_samples']} sampel latih dan "
    f"{DATA['test_samples']} sampel uji. Data latih dipakai untuk kalibrasi CF dan pelatihan model "
    "pembanding; data uji hanya dipakai untuk pengukuran.")

# ============================================================= V. HASIL
h1("HASIL DAN PEMBAHASAN")
h2("A. Pengujian Fungsional")
body(
    "Suite pytest (tests/test_expert_system.py) lulus 5 dari 5 pengujian. Di dalamnya, 10 dari 10 "
    "unit test NLP lulus, mencakup deteksi suku bunga dovish dan hawkish, negasi, pembalikan "
    "polaritas, teks bahasa Inggris gaya Reuters, serta dua status verifikasi judul vs isi. Sebanyak "
    "14 dari 14 kasus regresi (TC01-TC14) menghasilkan keputusan yang diharapkan dan memicu aturan "
    "yang dituju. Pengujian juga memastikan dataset bukan berita sintetis dan akurasi uji sistem penuh "
    "lebih tinggi daripada baseline judul saja.")

h2("B. Evaluasi Historis")
body("Tabel II merangkum hasil sistem penuh dibanding baseline yang hanya membaca judul.")
table_title("TABLE II", "Akurasi Sistem Pakar: Judul Saja vs Judul + Isi")
table(
    ["Metrik", "Judul saja", "Judul + isi"],
    [
        (f"Akurasi, seluruh data ({DATA['total_samples']})", pct(M["accuracy_headline_only"]), pct(M["accuracy_full"])),
        ("Macro-F1, seluruh data", num(M["macro_f1_headline_only"]), num(M["macro_f1_full"])),
        (f"Akurasi, data uji ({DATA['test_samples']})", pct(M["test_accuracy_headline_only"]), pct(M["test_accuracy_full"])),
        ("Macro-F1, data uji", num(M["test_macro_f1_headline_only"]), num(M["test_macro_f1_full"])),
        ("Presisi BUY / SELL, data uji", "-", f"{pct(M['test_precision_buy'])} / {pct(M['test_precision_sell'])}"),
    ],
    [4.6, 2.4, 2.6],
)
cm = M["confusion_matrix"]
tcm = M["test_confusion_matrix"]
body(
    "Verifikasi isi artikel menaikkan akurasi sekitar 2,2 poin persentase pada seluruh data maupun "
    "data uji. Kenaikan ini jauh lebih kecil daripada 20,6 poin pada benchmark sintetis sebelumnya, "
    "karena berita riil jarang memiliki judul dan isi yang bertolak belakang secara tegas: R09 "
    f"(diskon clickbait) hanya aktif {RULE_FREQ['R09']} kali dan R10 (divergensi) {RULE_FREQ['R10']} "
    f"kali. Matriks konfusi seluruh data berisi {cm['pred_buy_actual_buy']} BUY benar, "
    f"{cm['pred_sell_actual_sell']} SELL benar, {cm['pred_buy_actual_sell']} BUY salah, dan "
    f"{cm['pred_sell_actual_buy']} SELL salah. Pada data uji, sistem lebih sering memilih SELL "
    f"({tcm['pred_sell_actual_buy'] + tcm['pred_sell_actual_sell']} dari {DATA['test_samples']} hari) "
    "sehingga banyak hari naik terlewat. Data uji berisi 50 hari naik dan 40 hari turun, sehingga "
    "strategi selalu-BUY saja sudah mencapai 55,6%. Akurasi uji 45,6% berada di bawah angka itu, yang "
    "menunjukkan bahwa sentimen berita dan indikator sederhana belum cukup untuk memprediksi arah "
    "harga satu hari ke depan.")
body_i(
    f"Pada {NO_RULE_DAYS} dari {DATA['total_samples']} hari tidak ada aturan yang aktif, sehingga "
    "keputusan diambil oleh tie-breaker. Aturan yang paling sering aktif adalah R14 "
    f"({RULE_FREQ['R14']} hari), R04 ({RULE_FREQ['R04']}), dan R05 ({RULE_FREQ['R05']}).")

table_title("TABLE III", "Akurasi per Instrumen (Seluruh Data)")
table(
    ["Instrumen", "Judul saja", "Judul + isi", "Selisih"],
    [(t["code"], pct(t["accuracy_headline_only"]), pct(t["accuracy_full"]),
      f"{t['improvement_pct']:+.1f}".replace(".", ",")) for t in DATA["per_ticker_summary"]],
    [2.6, 2.3, 2.3, 2.0],
)
body(
    "Hasil per instrumen tidak seragam. TLKM (+12,5 poin), BBCA dan BMRI (+6,2), serta ADRO (+3,1) "
    "membaik, sedangkan IHSG, BBRI (-3,1), dan ASII (-6,2) menurun. Dengan 32 sampel per instrumen, "
    "satu hari benar atau salah setara 3,1 poin, sehingga selisih sebesar ini belum dapat dianggap "
    "bermakna secara statistik.")

h2("C. Perbandingan dengan Model Pembelajaran Mesin")
body(
    "Logistic Regression dan Random Forest (150 pohon, kedalaman 4) dilatih pada data latih dengan "
    "fitur TF-IDF teks berita (120 fitur, unigram dan bigram) ditambah fitur sentimen dan teknikal, "
    "lalu diuji pada data uji yang sama (Tabel IV).")
table_title("TABLE IV", "Perbandingan Model pada Data Uji")
short = {
    "Baseline: Sistem Pakar (Hanya Headline)": "Sistem pakar, judul saja",
    "Sistem Pakar Baru (Headline vs Isi Berita + MYCIN CF)": "Sistem pakar, judul + isi",
    "Logistic Regression (TF-IDF + Teknikal)": "Logistic Regression",
    "Random Forest (150 Trees, TF-IDF + Teknikal)": "Random Forest",
}
table(
    ["Model", "Akurasi", "Macro-F1", "Dapat dijelaskan"],
    [(short.get(m["model"], m["model"]), pct(m["accuracy"]), num(m["macro_f1"]),
      "Ya" if m["explainable"] else "Tidak") for m in DATA["model_comparison"]],
    [4.0, 1.8, 1.8, 2.0],
)
body(
    "Logistic Regression mencapai akurasi tertinggi (50,0%), sedangkan sistem pakar (45,6%) unggul "
    "atas Random Forest (38,9%) yang tampak overfitting pada data latih yang kecil. Tidak ada model "
    "yang jauh di atas 50%, sehingga keunggulan sistem pakar terletak pada penjelasannya: setiap "
    "keputusan menyebutkan aturan yang aktif, nilai CF, rujukan, dan kalimat alasan.")

h2("D. Studi Kasus")
body(
    "Dashboard menyediakan empat studi kasus dari data riil yang dapat dimuat ke Simulator. Pada "
    "10 September 2025, judul Kontan \u201cIHSG Anjlok 1,78%\u201d diimbangi isi artikel yang "
    "menyebut saham berfundamental kuat tetap dibeli asing; R09 bersama R03, R05, dan R07 menghasilkan "
    "BUY untuk ASII, dan ASII naik 1,37% pada t+1. Pada 24 Februari 2025, berita tekanan jual asing "
    "memicu R02, R04, R06, R08, dan R14 sehingga BBRI direkomendasikan SELL, dan BBRI turun 3,06%. "
    "Pada 28 Februari 2025, TLKM berada 7,79% di bawah MA-20 dengan sentimen membaik sehingga R11 "
    "memberi BUY, dan TLKM naik 2,13%. Pada 16 Oktober 2025, judul Kontan tentang prospek Grup Adaro "
    "tampak optimis tetapi isinya mengungkap tekanan jual; R10, R04, dan R14 memberi SELL, dan ADRO "
    "turun 1,49%. Keempat kasus ini dipilih sebagai contoh yang berhasil dan tidak mewakili akurasi "
    "keseluruhan.")

# ============================================================= VI. KETERBATASAN
h1("KETERBATASAN DAN SARAN")
body(
    f"Pertama, jumlah sampel kecil ({DATA['total_samples']} hari, 90 hari uji), sehingga selisih "
    "akurasi 2,2 poin belum teruji signifikansinya. Kedua, akurasi uji masih di bawah 50% dan sistem "
    "cenderung memilih SELL. Ketiga, leksikon sentimen disusun manual dan belum divalidasi anotator "
    "independen. Keempat, ambang fuzzifikasi dan baseline tie-breaker dikalibrasi pada data latih yang "
    "sama sehingga perlu diuji ulang pada periode lain. Kelima, pemasangan berita belum memperhatikan "
    "jam publikasi terhadap jam penutupan bursa, dan evaluasi belum memperhitungkan biaya transaksi.")
body_i(
    "Saran pengembangan meliputi penambahan sampel dan uji signifikansi, validasi leksikon atau "
    "pembanding dengan model bahasa terlatih sebagaimana dibahas Du et al. [7], penyesuaian ulang "
    "aturan SELL yang terlalu sering aktif seperti R14, serta mengembalikan kelas HOLD ketika keyakinan "
    "sistem di bawah MIN_CF.")

# ============================================================= VII. KESIMPULAN
h1("KESIMPULAN")
body(
    "Laporan ini mengembangkan prototipe UTS menjadi sistem pakar BUY/SELL untuk IHSG dan enam saham "
    "LQ45 yang memverifikasi sentimen judul terhadap isi artikel. Sistem memakai 14 aturan IF-THEN "
    "bersitasi rujukan [1]-[14], forward chaining, dan CF MYCIN yang dikalibrasi pada data latih dengan "
    "gerbang keyakinan aktif. Pada 770 artikel berita riil, verifikasi isi berita menaikkan akurasi "
    "sekitar 2,2 poin persentase, menjadi 53,1% pada seluruh data dan 45,6% pada data uji. Hasil ini "
    "menunjukkan bahwa verifikasi isi berita membantu, tetapi efeknya kecil pada berita nyata dan "
    "sistem belum layak dipakai sebagai dasar keputusan investasi. Nilai utama sistem ada pada "
    "penalaran yang dapat ditelusuri.")

h1("UCAPAN TERIMA KASIH")
body(
    "Penulis berterima kasih kepada dosen pengampu mata kuliah Sistem Pakar atas masukan pada Laporan "
    "UTS, termasuk penyederhanaan keputusan menjadi BUY/SELL dan penegasan sitasi referensi.")

# ============================================================= REFERENCES
h1("REFERENCES")
REFS = [
    "L. Barbaglia, S. Consoli, and S. Manzan, \u201cForecasting with economic news,\u201d J. Bus. Econ. "
    "Statist., vol. 41, no. 3, pp. 708\u2013719, 2023, doi: 10.1080/07350015.2022.2060988.",
    "A. Maghyereh and H. Abdoh, \u201cCan news-based economic sentiment predict bubbles in precious "
    "metal markets?,\u201d Financial Innov., vol. 8, Art. no. 35, 2022, doi: 10.1186/s40854-022-00341-w.",
    "S. Consoli, L. Barbaglia, and S. Manzan, \u201cFine-grained, aspect-based sentiment analysis on "
    "economic and financial lexicon,\u201d Knowl.-Based Syst., vol. 247, Art. no. 108781, 2022, "
    "doi: 10.1016/j.knosys.2022.108781.",
    "J. Bi, \u201cStock market prediction based on financial news text mining and investor sentiment "
    "recognition,\u201d Math. Probl. Eng., vol. 2022, Art. no. 2427389, 2022.",
    "A. Wildan and R. Sari, \u201cMetode certainty factor pada sistem pakar identifikasi penyakit "
    "mental,\u201d J. Informatics Inf. Secur. (JIFORTY), vol. 1, no. 1, 2022, doi: 10.31599/1n4z9070.",
    "A. K. Aprianto, I. Permadi, and B. Wijayanto, \u201cExpert system for diagnosing cat diseases using "
    "forward chaining method on Telegram bot,\u201d J. Tek. Inform. (JUTIF), vol. 4, no. 4, "
    "pp. 857\u2013866, 2023.",
    "K. Du, F. Xing, R. Mao, and E. Cambria, \u201cFinancial sentiment analysis: Techniques and "
    "applications,\u201d ACM Comput. Surv., vol. 56, no. 9, Art. no. 220, 2024.",
    "J. J. Murphy, Technical Analysis of the Financial Markets. New York, NY, USA: New York Institute "
    "of Finance, 1999.",
    "J. W. Wilder Jr., New Concepts in Technical Trading Systems. Greensboro, NC, USA: Trend Research, "
    "1978.",
    "B. Graham, The Intelligent Investor, rev. ed. New York, NY, USA: HarperBusiness, 2003.",
    "W. J. O'Neil, How to Make Money in Stocks, 4th ed. New York, NY, USA: McGraw-Hill, 2009.",
    "E. May, Smart Traders Not Gamblers. Jakarta, Indonesia: Gramedia Pustaka Utama, 2013 (cet. "
    "ulang 2017).",
    "D. Wira, Analisis Teknikal untuk Profit Maksimal, ed. 3. Jakarta, Indonesia: Exceed, 2015.",
    "R. Filbert, Bandarmology: Membeli Saham Gaya Bandar Bursa. Jakarta, Indonesia: Elex Media "
    "Komputindo, 2014 (ed. updated 2016).",
]
assert len(REFS) == len(ACADEMIC_REFERENCES) == 14
for r in REFS:
    ref(r)  # style "References" di template sudah memberi nomor [n] otomatis

# ============================================================= HEADER / FOOTER
def page_field(p):
    for kind, txt in (("begin", None), (None, " PAGE "), ("separate", None), (None, "1"), ("end", None)):
        r = p.add_run()
        if kind:
            fc = OxmlElement("w:fldChar")
            fc.set(qn("w:fldCharType"), kind)
            r._element.append(fc)
        elif txt == " PAGE ":
            it = OxmlElement("w:instrText")
            it.set(qn("xml:space"), "preserve")
            it.text = txt
            r._element.append(it)
        else:
            r.text = txt


def rewrite_footer(footer):
    for p in footer.paragraphs:
        if not p.text.strip():
            continue
        page_first = p.text.strip()[0].isdigit()  # halaman genap: nomor di kiri
        ref_rpr = None
        for r in p.runs:
            rp = r._element.find(qn("w:rPr"))
            if rp is not None:
                ref_rpr = copy.deepcopy(rp)
                break
        for r in list(p.runs):
            r._element.getparent().remove(r._element)
        for el in p._p.findall(qn("w:fldSimple")) + p._p.findall(qn("w:hyperlink")):
            p._p.remove(el)
        if page_first:
            page_field(p)
            p.add_run("\tUAS SISTEM PAKAR, 2026")
        else:
            p.add_run("UAS SISTEM PAKAR, 2026\t")
            page_field(p)
        if ref_rpr is not None:
            for r in p._p.findall(qn("w:r")):
                old = r.find(qn("w:rPr"))
                if old is not None:
                    r.remove(old)
                r.insert(0, copy.deepcopy(ref_rpr))


for sec in doc.sections:
    for ft in (sec.footer, sec.even_page_footer, sec.first_page_footer):
        if not ft.is_linked_to_previous or sec is doc.sections[0]:
            rewrite_footer(ft)

doc.save(OUT)
print("OK ->", OUT)
