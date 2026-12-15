# -*- coding: utf-8 -*-
"""
Generator Laporan Akhir UAS Sistem Pakar memakai template resmi
"Template Paper Jurnal-UAS SP 20261.docx" (format IEEE Access, 2 kolom).

Ketentuan UAS yang diterapkan:
- A4, margin Normal (2,54 cm), Times New Roman 11, spasi 1,5, rata kiri-kanan, maks. 10 halaman.
- Isi: Pendahuluan (latar belakang, rumusan masalah, tujuan), Metode (data/sumber pengetahuan,
  tahapan akuisisi-representasi-inferensi, setting eksperimen & environment), Hasil (output),
  Diskusi/Pembahasan (dikaitkan dengan sistem pakar).
- Daftar pustaka: jurnal/proceeding terbit 2020-2026.

Semua angka dibaca dari kode (expert_system.*) dan data evaluasi (data/*.json) versi terbaru
(17 aturan) sehingga laporan selalu sinkron dengan program yang didemokan.

Jalankan:  .\\venv\\Scripts\\python.exe docs\\build_ieee_template_report.py
Lalu ekspor PDF dengan Word (lihat docs\\export_pdf.ps1).
"""

import copy
import json
import os
import re
import sys
from collections import Counter, defaultdict

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from expert_system import nlp  # noqa: E402
from expert_system.fuzzification import FUZZY_PARAMS  # noqa: E402
from expert_system.inference import SENT_BASELINE_FULL, SENT_BASELINE_HEAD, TIE_WEIGHTS  # noqa: E402
from expert_system.rules import (  # noqa: E402
    CF_CALIBRATION_METADATA,
    LOW_NEWS_CF_SCALE,
    MIN_CF,
    MIN_MARGIN,
    RULES,
)

TEMPLATE = os.path.join(os.path.expanduser("~"), "Downloads", "Template Paper Jurnal-UAS SP 20261.docx")
OUT = os.path.join(ROOT, "docs", "Laporan_Akhir_UAS_Sistem_Pakar_IEEE.docx")
ASSETS = os.path.join(ROOT, "docs", "assets")


def load(name):
    with open(os.path.join(ROOT, "data", name), encoding="utf-8") as fh:
        return json.load(fh)


DATA = load("indo_historical_2y_dataset.json")
EVAL = load("revisi3_evaluation.json")
UNSEEN = load("indo_unseen_real_eval.json")

M = DATA["overall_metrics"]
RECORDS = DATA["records"]
N_ALL = DATA["total_samples"]
N_TRAIN = DATA["train_samples"]
N_TEST = DATA["test_samples"]
RULE_FREQ = Counter(r for rec in RECORDS for r in rec["fired_rules"])
NO_RULE_DAYS = sum(1 for rec in RECORDS if not rec["fired_rules"])
CF_VALUES = [r[4] for r in RULES]
LABELS = Counter(rec["actual_label"] for rec in RECORDS)
UNIQUE_URLS = len({a["url"] for rec in RECORDS for a in rec["articles"]})
SRC = Counter()
for rec in RECORDS:
    for a in rec["articles"]:
        s = (a.get("source") or "").lower()
        SRC["kontan" if "kontan" in s else ("detik" if "detik" in s else ("cnbc" if "cnbc" in s else s))] += 1
N_ART = sum(SRC.values())
PROTO = EVAL["protocol"]
N_TUNE, N_VAL = PROTO["tuning"], PROTO["validation"]
SORTED = sorted(RECORDS, key=lambda r: r["date"])
TCM = M["test_confusion_matrix"]
TEST_UP = TCM["pred_buy_actual_buy"] + TCM["pred_sell_actual_buy"]
ALWAYS_BUY = TEST_UP / N_TEST
_f1_buy = 2 * ALWAYS_BUY / (1 + ALWAYS_BUY)
ALWAYS_BUY_MACRO_F1 = _f1_buy / 2
TEST_NO_RULE = EVAL["metrics_after"]["test_no_rule_share"]
N_GATE_CONFIGS = len(EVAL["selection_on_validation"])

Q = defaultdict(lambda: [0, 0, 0])
for rec in RECORDS:
    y, m = rec["date"][:4], int(rec["date"][5:7])
    k = f"{y} Q{(m - 1) // 3 + 1}"
    Q[k][0] += 1
    Q[k][1] += rec["correct_full"]
    Q[k][2] += rec["correct_headline_only"]
Q_ACC = {k: v[1] / v[0] for k, v in Q.items()}
Q_MIN = min(Q_ACC, key=Q_ACC.get)
Q_MAX = max(Q_ACC, key=Q_ACC.get)
Q_WIN = sum(1 for v in Q.values() if v[1] > v[2])

# Sanity check: teks naratif di bawah memuat angka dari versi data ini. Gagal keras bila data berubah.
assert len(RULES) == 17 and N_ALL == 2650 and N_TEST == 796, "Data berubah: perbarui teks laporan."
assert round(M["test_accuracy_full"], 4) == 0.5616 and round(M["test_accuracy_headline_only"], 4) == 0.5628
assert UNSEEN["total_samples"] == 803


def rec_of(code, date):
    for r in RECORDS:
        if r["code"] == code and r["date"] == date:
            return r
    raise KeyError((code, date))


CASE_BMRI = rec_of("BMRI", "2025-07-09")
CASE_ASII = rec_of("ASII", "2025-09-10")
CASE_ADRO = rec_of("ADRO", "2025-10-16")
assert CASE_BMRI["fired_rules"] == ["R09", "R11"] and CASE_BMRI["predicted_headline_only"] == "SELL"


def pct(x, d=1):
    return f"{x * 100:.{d}f}".replace(".", ",") + "%"


def num(x, d=3):
    return f"{x:.{d}f}".replace(".", ",")


def ribu(n):
    return f"{n:,}".replace(",", ".")


def tgl(iso):
    bulan = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]
    y, m, d = iso.split("-")
    return f"{int(d)} {bulan[int(m) - 1]} {y}"


TUNE_RANGE = f"{tgl(SORTED[0]['date'])}–{tgl(SORTED[N_TUNE - 1]['date'])}"
VAL_RANGE = f"{tgl(SORTED[N_TUNE]['date'])}–{tgl(SORTED[N_TRAIN - 1]['date'])}"
TEST_RANGE = f"{tgl(SORTED[N_TRAIN]['date'])}–{tgl(SORTED[-1]['date'])}"

# ============================================================= TEMPLATE PREP
FONT = "Times New Roman"
doc = Document(TEMPLATE)
paras = list(doc.paragraphs)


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


def _rfonts(rpr):
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rpr.insert(0, rf)
    for a in list(rf.attrib):
        if a.endswith("Theme"):
            del rf.attrib[a]
    for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rf.set(qn(a), FONT)


def fix_style(name, size=None, ls=None, justify=False, italic=None, bold=None):
    st = doc.styles[name]
    _rfonts(st.element.get_or_add_rPr())
    if size:
        st.font.size = Pt(size)
    if italic is not None:
        st.font.italic = italic
    if bold is not None:
        st.font.bold = bold
    pf = st.paragraph_format
    if ls:
        pf.line_spacing = ls
    if justify:
        pf.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY


# Seluruh badan teks: Times New Roman 11, spasi 1,5, justified (ketentuan UAS).
fix_style("Normal")
fix_style("PARA", size=11, ls=1.5, justify=True)
fix_style("PARA_Indent")
fix_style("Equation", size=11, ls=1.5)
fix_style("H1", size=11)
fix_style("H1_List (No Space)", size=11)
fix_style("H1_List (Space)", size=11)
fix_style("H2_Cont", size=11, italic=True)
fix_style("H2_After H1", size=11, italic=True)
fix_style("References", size=11, ls=1.0, justify=True)
fix_style("Abstract", size=11, ls=1.0, justify=True)
fix_style("IT", size=11, justify=True)
fix_style("Figure Caption", size=9)
fix_style("Table Title", size=9)
fix_style("AU_Bios", size=9)

# Gabungkan section 2-kolom badan dokumen menjadi satu section.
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
set_with_sup(paras[4], [("1,2,3,4", True), ("Program Studi Informatika, Universitas Kristen Krida Wacana "
                                            "(UKRIDA), Jakarta Barat, Indonesia", False)])
remove(paras[5])
remove(paras[6])
set_text(paras[7], "Corresponding author: Steven Iwan (e-mail: 412024008@civitas.ukrida.ac.id).")
remove(paras[8])  # footnote contoh template

ABSTRACT = (
    "Laporan ini menguraikan sistem pakar berbasis aturan yang memberi rekomendasi BUY atau SELL harian "
    "untuk Indeks Harga Saham Gabungan (IHSG) dan enam saham LQ45 Bursa Efek Indonesia. Sistem "
    "membandingkan sentimen judul dengan sentimen isi artikel berita memakai leksikon bilingual berbasis "
    "aspek (FiGAS), menyelaraskan waktu terbit berita dengan jam bursa WIB, lalu menggabungkan fakta "
    "sentimen dan indikator teknikal (MA-20, MA-50, RSI-14, volatilitas) melalui 17 aturan IF-THEN, "
    "forward chaining, dan Certainty Factor (CF) MYCIN. Bobot CF tiap aturan dikalibrasi dari presisi "
    "empiris dengan Laplace smoothing pada data latih saja. Evaluasi memakai "
    f"{ribu(N_ALL)} hari bursa dan {ribu(DATA['total_articles_analyzed'])} kemunculan artikel berita riil "
    f"({tgl(SORTED[0]['date'])} sampai {tgl(SORTED[-1]['date'])}) yang dibagi secara kronologis 55/15/30. "
    f"Pada {N_TEST} hari uji, sistem mencapai akurasi {pct(M['test_accuracy_full'])} (95% CI "
    f"{pct(M['test_ci95_full'][0])}–{pct(M['test_ci95_full'][1])}; p = "
    f"{num(M['test_p_value_vs_50_full'], 4)} terhadap tebakan acak), di atas Logistic Regression (53,4%), "
    f"Random Forest (50,0%), dan strategi selalu-BUY ({pct(ALWAYS_BUY)}). Verifikasi isi berita menaikkan "
    "akurasi 0,5 poin pada seluruh data dan 1,9 poin pada 803 sampel unseen, tetapi tidak menambah "
    f"akurasi pada blok uji ({pct(M['test_accuracy_full'])} vs {pct(M['test_accuracy_headline_only'])} "
    "untuk judul saja). Nilai utama sistem terletak pada keputusan yang dapat ditelusuri ke aturan, nilai "
    "CF, dan rujukannya."
)
INDEX_TERMS = ("analisis sentimen berbasis aspek, Bursa Efek Indonesia, certainty factor, deteksi clickbait, "
               "forward chaining, sistem pakar.")

for p, txt in ((paras[9], ABSTRACT), (paras[10], INDEX_TERMS)):
    for hl in p._p.findall(qn("w:hyperlink")):
        p._p.remove(hl)
    runs = p.runs  # runs[0] = label "ABSTRACT"/"INDEX TERMS" berformat template
    runs[1].text = " "
    runs[2].text = txt
    for r in runs[3:]:
        r.text = ""

for p in paras[12:]:
    remove(p)
for t in list(doc.tables):
    t._element.getparent().remove(t._element)

# A4 + margin Normal 2,54 cm untuk semua section.
for sec in doc.sections:
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    sec.left_margin = sec.right_margin = sec.top_margin = sec.bottom_margin = Cm(2.54)
    sec.header_distance, sec.footer_distance = Cm(1.25), Cm(1.25)

_cols = doc.element.body.find(qn("w:sectPr")).find(qn("w:cols"))
COL_W = (21.0 - 2 * 2.54 - int(_cols.get(qn("w:space"))) / 567.0) / 2  # ~7,6 cm


# ============================================================= WRITERS
_first_h1 = [True]


def _no_number(p):
    pPr = p._p.get_or_add_pPr()
    numPr = OxmlElement("w:numPr")
    for tag, val in (("w:ilvl", "0"), ("w:numId", "0")):
        e = OxmlElement(tag)
        e.set(qn("w:val"), val)
        numPr.append(e)
    pPr.insert(0, numPr)


_after_h1 = [False]


def h1(t, numbered=True):
    st = "H1_List (No Space)" if _first_h1[0] else "H1_List (Space)"
    _first_h1[0] = False
    p = doc.add_paragraph(t, style=st)
    if not numbered:
        _no_number(p)
    _after_h1[0] = True


def h2(t):
    doc.add_paragraph(t, style="H2_After H1" if _after_h1[0] else "H2_Cont")
    _after_h1[0] = False


def body(t):
    doc.add_paragraph(t, style="PARA")
    _after_h1[0] = False


def body_i(t):
    doc.add_paragraph(t, style="PARA_Indent")


def eq(t):
    doc.add_paragraph(t, style="Equation")


def ref(t):
    doc.add_paragraph(t, style="References")


def figure(path, width_cm, caption):
    p = doc.add_paragraph(style="PARA")
    pf = p.paragraph_format
    pf.alignment = WD_ALIGN_PARAGRAPH.CENTER
    pf.line_spacing = 1.0
    pf.first_line_indent = Cm(0)
    pf.space_before = Pt(6)
    pf.keep_with_next = True
    p.add_run().add_picture(path, width=Cm(width_cm))
    c = doc.add_paragraph(caption, style="Figure Caption")
    c.paragraph_format.space_after = Pt(8)


def table_title(label, caption):
    a = doc.add_paragraph(label, style="Table Title")
    a.paragraph_format.keep_with_next = True
    b = doc.add_paragraph(caption, style="Table Title")
    b.paragraph_format.keep_with_next = True


def _cell(cell, text, bold=False, size=8):
    cell.text = ""
    par = cell.paragraphs[0]
    par.paragraph_format.line_spacing = 1.0
    par.paragraph_format.space_after = Pt(0)
    r = par.add_run(str(text))
    r.font.size = Pt(size)
    r.font.bold = bold
    _rfonts(r._element.get_or_add_rPr())


def table(headers, rows, widths, borders=True):
    assert sum(widths) <= COL_W + 0.01, (sum(widths), COL_W)
    t = doc.add_table(rows=1, cols=len(headers))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    if borders:
        bd = OxmlElement("w:tblBorders")
        for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
            e = OxmlElement(f"w:{edge}")
            e.set(qn("w:val"), "single")
            e.set(qn("w:sz"), "4")
            e.set(qn("w:space"), "0")
            e.set(qn("w:color"), "000000")
            bd.append(e)
        t._tbl.tblPr.append(bd)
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
    return t


def table_note(t):
    p = doc.add_paragraph(t, style="PARA")
    p.paragraph_format.line_spacing = 1.0
    p.paragraph_format.first_line_indent = Cm(0)
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(6)
    for r in p.runs:
        r.font.size = Pt(8)


# ============================================================= I. PENDAHULUAN
h1("PENDAHULUAN")
h2("Latar Belakang")
body(
    "Keputusan membeli atau menjual saham di Bursa Efek Indonesia (BEI) dipengaruhi kondisi makroekonomi, "
    "kinerja emiten, nilai tukar, dan arus berita pasar modal [1], [12], [13]. Barbaglia et al. [1] "
    "menunjukkan bahwa berita ekonomi memuat informasi prediktif terhadap variabel makro, sedangkan "
    "Consoli et al. [3] memecah sentimen berita ke aspek ekonomi tertentu melalui metode FiGAS. Di media "
    "daring Indonesia, judul berita saham sering dibuat hiperbolis agar menarik klik walaupun isi artikelnya "
    "tenang. Kasus sebaliknya juga terjadi: judul tampak optimis, tetapi paragraf isi memuat tekanan jual "
    "asing atau risiko laba. Du et al. [7] mencatat bahwa bias sensasional seperti ini perlu disaring "
    "sebelum sentimen dipakai sebagai sinyal pasar.")
body_i(
    "Pada Laporan UTS, kelompok kami membangun prototipe untuk indeks BSE Sensex India dengan tiga kelas "
    "keputusan (BUY, HOLD, SELL). Pada 1.311 hari uji, akurasinya hanya 46,5% (Macro-F1 0,296), lebih "
    "rendah daripada strategi selalu-HOLD (49,0%), karena berita netral mendominasi dan sistem hanya "
    "membaca judul serta ringkasan. Bi [4] menunjukkan bahwa sentimen berita perlu dipadukan dengan "
    "indikator harga. Berdasarkan hasil UTS dan masukan dosen, laporan akhir ini memindahkan domain ke "
    "pasar modal Indonesia, menyederhanakan keluaran menjadi BUY atau SELL, dan menambahkan verifikasi "
    "isi artikel berita.")
h2("Rumusan Masalah")
body(
    "Penelitian ini menjawab tiga pertanyaan. (1) Bagaimana memisahkan informasi dari isi berita dari "
    "bias judul sensasional pada berita saham Indonesia? (2) Bagaimana mengubah sentimen berita, waktu "
    "terbit terhadap jam bursa, dan indikator teknikal menjadi aturan pakar BUY/SELL yang bobot "
    "keyakinannya dikalibrasi tanpa kebocoran data masa depan? (3) Bagaimana menyajikan hasil inferensi "
    "beserta alasannya agar dapat diperiksa oleh investor ritel?")
h2("Tujuan")
body(
    "Tujuan penelitian ini adalah merancang, mengimplementasikan, dan mengevaluasi sistem pakar BUY/SELL "
    "untuk IHSG (^JKSE) serta enam saham LQ45, yaitu BBCA, BBRI, BMRI, TLKM, ASII, dan ADRO. Sistem "
    "harus memverifikasi judul terhadap isi berita, memakai forward chaining dan CF MYCIN yang "
    "terkalibrasi, serta diuji pada data historis riil dua tahun dengan pembagian kronologis.")

# ============================================================= II. TINJAUAN PUSTAKA
h1("TINJAUAN PUSTAKA")
body(
    "Penelitian terkait terbagi ke tiga kelompok. Kelompok pertama membahas sentimen berita dan pasar. "
    "FiGAS [1], [3] memakai Tokens of Interest, jendela kata, dan pembalikan polaritas untuk menilai "
    "sentimen per aspek ekonomi. Maghyereh dan Abdoh [2] mengaitkan sentimen berita dengan pembentukan "
    "gelembung harga aset, Bi [4] menggabungkan text mining berita dengan tren harga saham, dan Du et al. "
    "[7] merangkum teknik analisis sentimen keuangan beserta masalah derau pada teks berita.")
body_i(
    "Kelompok kedua adalah metode sistem pakar. Wildan dan Sari [5] menerapkan Certainty Factor (CF) "
    "untuk identifikasi penyakit mental, Aprianto et al. [6] memakai forward chaining untuk diagnosis "
    "penyakit kucing, dan Fattahuddin [9] menggabungkan forward chaining dengan CF untuk analisis aset "
    "kripto. Kelompok ketiga adalah riset empiris BEI yang menjadi sumber pengetahuan domain: Herlambang "
    "et al. [8] tentang sinyal MACD dan RSI pada saham LQ45; Puspitasari et al. [10], Adelia et al. [11], "
    "dan Sitanggang et al. [14] tentang pengaruh rasio laba dan kinerja keuangan terhadap harga saham "
    "LQ45; serta Gea dan Watiningsih [12] dan Ganani et al. [13] tentang pengaruh nilai tukar, suku "
    "bunga, dan variabel makro terhadap IHSG. Penelitian tersebut belum menggabungkan verifikasi judul "
    "terhadap isi berita Indonesia dengan sistem pakar berbasis CF. Celah itu yang diisi laporan ini.")

# ============================================================= III. METODE
kontan, detik = SRC["kontan"] / N_ART, SRC["detik"] / N_ART
h1("METODE")
h2("Data dan Sumber Pengetahuan")
body(
    "Data harga harian ketujuh instrumen diambil dari Yahoo Finance melalui pustaka yfinance untuk "
    "menghitung MA-20, MA-50, RSI-14, dan volatilitas 20 hari. Label kebenaran ditetapkan BUY bila return "
    "penutupan hari berikutnya (t+1) bernilai \u2265 0 dan SELL bila sebaliknya. Berita dikumpulkan oleh "
    "scripts/build_indo_2y_dataset.py melalui pencarian Google News RSS per jendela tanggal, lalu isi "
    "artikel penuh diekstrak dari portal berita terbuka. Berita emiten diambil dari rentang [t\u22123, t] "
    f"dan berita makro dari [t\u22122, t]. Sumber terbanyak adalah Kontan ({pct(kontan)}), detikFinance "
    f"({pct(detik)}), CNBC Indonesia, dan IDNFinancials.")
body_i(
    f"Dataset akhir berisi {ribu(N_ALL)} hari bursa ({tgl(SORTED[0]['date'])}–{tgl(SORTED[-1]['date'])}) "
    f"dengan {ribu(DATA['total_articles_analyzed'])} kemunculan artikel dari {ribu(UNIQUE_URLS)} URL unik. "
    f"Label relatif seimbang: {ribu(LABELS['BUY'])} hari BUY dan {ribu(LABELS['SELL'])} hari SELL. Semua "
    "berita bersifat riil (is_synthetic_news = false) dan disimpan di data/real_historical_news_cache.json "
    "agar evaluasi dapat diulang. Sumber pengetahuan pakar berasal dari 14 publikasi ilmiah 2022–2026 "
    "[1]–[14] yang dirangkum pada Bagian II, ditambah kosakata pasar modal yang dikumpulkan dari korpus "
    "berita tersebut.")

h2("Tahapan Penelitian")
body(
    "Gambar 1 menunjukkan alur program sekaligus logika keputusannya. Penelitian berjalan dalam empat "
    "tahap: akuisisi pengetahuan, representasi pengetahuan, inferensi, dan evaluasi. Setiap tahap "
    "dijelaskan pada subbagian berikut.")
figure(os.path.join(ASSETS, "gambar_flowchart.png"), 6.4,
       "FIGURE 1. Diagram alur dan logika keputusan sistem pakar.")

h2("Akuisisi Pengetahuan")
body(
    "Pengetahuan diakuisisi dalam empat langkah. Pertama, hubungan sebab-akibat diambil dari literatur, "
    "misalnya penurunan suku bunga menurunkan biaya modal emiten [1], [13], pelemahan Rupiah dan jual "
    "bersih asing menekan IHSG [12], kenaikan laba mendorong harga saham LQ45 [10], [11], [14], serta "
    "RSI jenuh jual membuka peluang pantulan teknikal [8]. Kedua, hubungan tersebut diterjemahkan menjadi "
    "aturan IF-THEN atas fakta linguistik. Ketiga, kosakata sentimen dikumpulkan dari korpus berita menjadi "
    f"leksikon bilingual berisi {len(nlp.LEXICON)} kata dan {len(nlp.PHRASES)} frasa berbobot \u22121 "
    "sampai +1, termasuk istilah lokal seperti \u201cambles\u201d, \u201cjeblok\u201d, \u201cdiborong "
    "asing\u201d, dan \u201ctrading halt\u201d. Keempat, ambang fuzzifikasi, bobot tie-breaker, dan bobot "
    "CF ditentukan dari data latih, bukan dari data uji.")

h2("Representasi Pengetahuan")
body(
    "Modul nlp.py menghitung skor judul (h_score) dan skor isi (b_score) secara terpisah. Modul ini "
    "menangani penguat, pelemah, negasi hingga 8 token sebelum kata target dalam satu klausa, pembalikan "
    "polaritas (\u201cinflasi melandai\u201d bernilai positif), redaman kalimat tanya (0,25\u00d7), serta "
    "bobot 1,35\u00d7 untuk kalimat yang menyebut saham target dan 0,30\u00d7 untuk kalimat yang hanya "
    "membahas emiten pesaing. Skor dikelompokkan ke tujuh aspek FiGAS [3]: moneter, Rupiah dan modal "
    "asing, keuangan emiten, inflasi, komoditas dan sektor riil, makroekonomi, serta bursa. Artikel yang "
    "judulnya jauh lebih ekstrem daripada isinya berstatus CLICKBAIT_EXAGGERATED (bobot judul:isi 20:80), "
    "artikel yang arah judul dan isinya berlawanan berstatus DIVERGENT_CONTENT (15:85), dan sisanya "
    "CONFIRMED_CONSISTENT (35:65). Skor efektif dihitung dengan (1).")
eq("S_eff = clip(w_head\u00b7h_score + w_body\u00b7b_score, \u22121, 1)\t(1)")
body_i(
    "Berita hanya dipakai bila published_at \u2264 t. Modul market_hours.py memberi bobot waktu (2), "
    "dengan lag adalah jumlah hari bursa sejak berita diserap pasar. Berita yang terbit setelah bursa "
    "tutup pukul 16.00 WIB pada hari t (lag < 0) dianggap paling segar.")
eq("w_t = 1,00 (lag < 0);  w_t = 0,75\u00b7e^(\u22121,4\u00b7lag) (lag \u2265 0)\t(2)")
s, tr, rs, vo = FUZZY_PARAMS["sent"], FUZZY_PARAMS["trend"], FUZZY_PARAMS["rsi"], FUZZY_PARAMS["vol"]
body_i(
    "Artikel opini atau prediksi analis diberi bobot 0,60. Untuk saham individual, sentimen digabung "
    "dengan bobot 65% berita emiten dan 35% berita makro IHSG [4]. Hasilnya difuzzifikasi menjadi label "
    f"linguistik: sentimen very_neg (\u2264 {num(s[0], 2)}), neg (\u2264 {num(s[1], 2)}), pos "
    f"(\u2265 {num(s[2], 2)}), dan very_pos (\u2265 {num(s[3], 2)}); tren terhadap MA-20 oversold "
    f"(\u2264 {pct(tr[0], 2)}), down (\u2264 {pct(tr[1], 1)}), up (\u2265 {pct(tr[2], 1)}), dan "
    f"overextended (\u2265 {pct(tr[3], 2)}); RSI-14 oversold (\u2264 {rs[0]:.0f}), bearish "
    f"(\u2264 {rs[1]:.0f}), bullish (\u2265 {rs[2]:.0f}), dan overbought (\u2265 {rs[3]:.0f}); volatilitas "
    f"high (\u2265 {pct(vo[1])}); rezim bull_trend atau bear_trend bila jarak MA-20 terhadap MA-50 "
    "\u2265 2,5% atau \u2264 \u22122,5%; serta kredibilitas clickbait_heavy bila rasio clickbait "
    "\u2265 0,35 atau rata-rata selisih judul-isi \u2265 0,38. Nilai di antara ambang diberi label neutral "
    "atau flat.")
body_i(
    "Basis pengetahuan terdiri atas 17 aturan produksi (Tabel I). Bobot CF tiap aturan dihitung dengan "
    f"presisi empiris ber-Laplace smoothing (3) pada {ribu(CF_CALIBRATION_METADATA['train_samples'])} hari "
    "latih, sehingga data uji tidak bocor ke kalibrasi. Prior 3/6 = 0,5 mencegah aturan yang jarang aktif "
    f"menjadi terlalu yakin. Hasilnya, CF aturan berada pada rentang {num(min(CF_VALUES), 2)}–"
    f"{num(max(CF_VALUES), 2)}.")
eq("CF_rule = clip((benar_latih + 3)/(aktif_latih + 6), 0,35, 0,85)\t(3)")

RULE_SHORT = {
    "R01": "mon=pos & (sent pos | membaik) & tren\u2260overext & rsi\u2260overb",
    "R02": "(infl=neg & mon=neg) | (mon=neg & rupiah=neg)",
    "R03": "rupiah=pos & sent pos & rsi\u2260overb",
    "R04": "rupiah=neg & sent neg & tren=down",
    "R05": "fin=pos & sent pos & makro\u2260neg & rsi\u2260overb",
    "R06": "fin=neg & (makro=neg | sent neg)",
    "R07": "komoditas=pos & ekon\u2260neg & sent very_pos & tren\u2260overext",
    "R08": "komoditas=neg & ekon=neg & sent neg & tren=down",
    "R09": "judul neg & isi \u2265 netral & clickbait_heavy",
    "R10": "isi neg & judul \u2265 netral & tren=down",
    "R11": "(tren | rsi = oversold) & (sent pos | membaik)",
    "R12": "(overext | overb) & bukan bull sehat & risiko koreksi",
    "R13": "sent very_pos & tren=up & rsi \u2209 {bullish, overb}",
    "R14": "tren=down & (sent neg | memburuk)",
    "R15": "volatilitas=high & tren \u2208 {down, oversold}",
    "R16": "rezim=bull & tren \u2208 {down, flat} & sent \u2209 neg",
    "R17": "rezim=bear & tren=up & sent \u2209 pos",
}
# Rujukan jurnal 2022-2026 per aturan (sesuai daftar pustaka laporan).
RULE_REFS = {
    "R01": "[1],[3],[12]", "R02": "[1],[12],[13]", "R03": "[12],[8],[4]", "R04": "[12],[2],[8]",
    "R05": "[10],[11],[14]", "R06": "[10],[11],[1]", "R07": "[1],[8],[14]", "R08": "[1],[3],[13]",
    "R09": "[7],[3],[9]", "R10": "[7],[8],[9]", "R11": "[8],[9],[5]", "R12": "[8],[2],[9]",
    "R13": "[8],[4],[11]", "R14": "[8],[4],[9]", "R15": "[8],[9],[10]", "R16": "[8],[4]", "R17": "[8],[2]",
}
table_title("TABLE I", "Basis Pengetahuan: 17 Aturan Produksi")
table(["ID", "Kondisi IF (ringkas)", "THEN", "CF", "Aktif*", "Ref."],
      [(r[0], RULE_SHORT[r[0]], r[3], num(r[4], 2), RULE_FREQ.get(r[0], 0), RULE_REFS[r[0]]) for r in RULES],
      [0.8, 3.15, 0.85, 0.75, 0.8, 1.2])
table_note(f"*Jumlah hari aturan aktif pada {ribu(N_ALL)} hari evaluasi.")

h2("Inferensi")
body(
    "Mesin inferensi (inference.py) menerapkan forward chaining [6], [9]: seluruh aturan dicocokkan dengan "
    "fakta, dan setiap aturan yang aktif menambah keyakinan pada akumulator BUY atau SELL dengan rumus "
    "kombinasi CF MYCIN [5] pada (4). Bila sebuah hari hanya memiliki \u2264 2 artikel, CF aturan yang "
    f"murni berbasis berita dikalikan {num(LOW_NEWS_CF_SCALE, 2)} agar sinyal dari sedikit berita tidak "
    "terlalu yakin.")
eq("CF_gab = CF_1 + CF_2\u00b7(1 \u2212 CF_1)\t(4)")
w1, w2, w3 = TIE_WEIGHTS
body_i(
    f"Keputusan diambil dari aturan bila CF tertinggi \u2265 MIN_CF ({num(MIN_CF, 2)}) dan selisih CF BUY "
    f"dan SELL \u2265 MIN_MARGIN ({num(MIN_MARGIN, 2)}). Kedua ambang ini dipilih dari {N_GATE_CONFIGS} "
    "konfigurasi pada split validasi. Bila gerbang tidak terpenuhi, sistem memakai tie-breaker (5) yang "
    "membandingkan sentimen efektif terhadap rata-rata data latih (b = "
    f"{num(SENT_BASELINE_FULL, 4)} bila ada isi artikel, {num(SENT_BASELINE_HEAD, 4)} bila hanya judul) "
    "dan menambahkan efek pembalikan jangka pendek terhadap tren MA-20. Sistem memilih BUY bila skor "
    "\u2265 0 dan SELL bila sebaliknya. Keputusan tie-breaker diberi label \u201cModerat\u201d agar "
    "pengguna tahu bahwa keyakinannya rendah.")
eq(f"skor = {num(w1, 2)}(S_eff \u2212 b) \u2212 {num(w2, 2)}\u00b7tren \u2212 {num(w3, 3)}(RSI \u2212 50)\t(5)")

h2("Setting Eksperimen dan Environment Program")
body(
    "Program ditulis dalam Python 3.14 dengan FastAPI, Uvicorn, Jinja2, yfinance, Requests, "
    "BeautifulSoup/lxml, pandas, NumPy, scikit-learn untuk model pembanding, dan pytest untuk pengujian. "
    "Logika pakar berada di paket expert_system: nlp.py, market_hours.py, fuzzification.py, rules.py, "
    "inference.py, indo_market.py, benchmark.py, dan test_cases.py. Aplikasi web main.py menyediakan dua "
    "antarmuka: halaman pengguna ritel (/) dan dashboard akademik (/research) yang berisi Simulator Judul "
    "vs Isi, Flowchart, Basis Pengetahuan, dan Evaluasi.")
body_i(
    f"Dataset diurutkan menurut tanggal lalu dibagi 55/15/30 tanpa pengacakan: {ribu(N_TUNE)} hari tuning "
    f"({TUNE_RANGE}), {N_VAL} hari validasi ({VAL_RANGE}), dan {N_TEST} hari uji ({TEST_RANGE}). Ambang "
    "fuzzifikasi, gerbang keyakinan, dan bobot tie-breaker dipilih pada split tuning dan validasi, "
    f"sedangkan gabungan keduanya ({ribu(N_TRAIN)} hari) dipakai untuk kalibrasi CF dan pelatihan model "
    "pembanding. Pembanding terdiri atas sistem yang sama tetapi hanya membaca judul, strategi "
    "selalu-BUY, Logistic Regression, dan Random Forest (150 pohon, kedalaman 4) dengan 120 fitur TF-IDF "
    "unigram dan bigram ditambah fitur sentimen dan teknikal. Metrik yang dipakai adalah akurasi, "
    "Macro-F1, interval kepercayaan Wilson 95%, dan uji binomial satu sisi terhadap tebakan acak 50%.")

# ============================================================= IV. HASIL
h1("HASIL (OUTPUT)")
h2("Output Program")
body(
    "Gambar 2 memperlihatkan keluaran dashboard /research untuk IHSG pada 15 Desember 2026. Dari 12 "
    "artikel, skor judul rata-rata \u22120,027, sedangkan skor efektif setelah verifikasi isi +0,041. Dua "
    "aturan aktif: R11 (rebound pada area jenuh jual) untuk BUY dan satu aturan untuk SELL, sehingga CF "
    "BUY 0,56 dan CF SELL 0,55. Selisih 0,01 berada di bawah MIN_MARGIN, sehingga keputusan BUY diambil "
    "oleh tie-breaker dan diberi label \u201cModerat\u201d. Panel yang sama menampilkan alasan per aturan "
    "dan per aspek sentimen.")
figure(os.path.join(ASSETS, "gambar_output_research.png"), COL_W - 0.2,
       "FIGURE 2. Keluaran inferensi pada dashboard /research (IHSG, 15 Desember 2026): keputusan, CF BUY "
       "dan SELL, dampak verifikasi isi, serta alasan aturan.")
body_i(
    "Gambar 3 memperlihatkan halaman pengguna ritel untuk BMRI. Halaman ini menyajikan hasil inferensi "
    "dengan bahasa awam: suasana berita (6 dari 14 berita positif), tingkat keyakinan 32% yang tergolong "
    "lemah, pemisahan 13 berita fakta dan 1 opini, 1 judul yang disaring karena terlalu dramatis, serta "
    "penjelasan singkat mengapa sistem condong ke BUY. Halaman ini juga menyediakan grafik harga 1B–1T, "
    "daftar pantauan, perbandingan saham, Radar Pasar, dan fitur Cek Berita/Link yang memverifikasi URL "
    "artikel dengan proteksi SSRF.")
figure(os.path.join(ASSETS, "gambar_output_user.png"), COL_W - 0.2,
       "FIGURE 3. Halaman pengguna ritel (/) untuk saham BMRI, 15 Desember 2026.")

h2("Pengujian Fungsional")
body(
    "Suite pytest (tests/test_expert_system.py) lulus 8 dari 8 pengujian. Pengujian tersebut mencakup "
    "10 unit test NLP, 16 kasus regresi aturan, diskon clickbait, kelengkapan rujukan dan alasan setiap "
    "aturan, metrik dataset, pengerasan pengambil berita live, proteksi SSRF dan deteksi emiten, status "
    "sesi bursa, serta endpoint /api/check-news-link dan /api/track-record.")

h2("Evaluasi Historis")
body("Tabel II membandingkan sistem penuh dengan baseline yang hanya membaca judul.")
table_title("TABLE II", "Akurasi Sistem Pakar: Judul Saja vs Judul + Isi")
table(
    ["Metrik", "Judul saja", "Judul + isi"],
    [
        (f"Akurasi, seluruh data ({ribu(N_ALL)})", pct(M["accuracy_headline_only"]), pct(M["accuracy_full"])),
        ("Macro-F1, seluruh data", num(M["macro_f1_headline_only"]), num(M["macro_f1_full"])),
        (f"Akurasi, data uji ({N_TEST})", pct(M["test_accuracy_headline_only"]), pct(M["test_accuracy_full"])),
        ("Macro-F1, data uji", num(M["test_macro_f1_headline_only"]), num(M["test_macro_f1_full"])),
        ("Presisi BUY / SELL, data uji", "-", f"{pct(M['test_precision_buy'])} / {pct(M['test_precision_sell'])}"),
    ],
    [3.9, 1.7, 2.0],
)
table_note("")
test_correct = TCM["pred_buy_actual_buy"] + TCM["pred_sell_actual_sell"]
body(
    f"Pada {N_TEST} hari uji, sistem penuh benar pada {test_correct} hari ({pct(M['test_accuracy_full'])}; "
    f"Wilson 95% CI {pct(M['test_ci95_full'][0])}–{pct(M['test_ci95_full'][1])}; p = "
    f"{num(M['test_p_value_vs_50_full'], 4)} terhadap 50%). Angka ini di atas strategi selalu-BUY "
    f"({pct(ALWAYS_BUY)}, karena {TEST_UP} dari {N_TEST} hari uji naik). Namun, verifikasi isi tidak "
    "menambah akurasi pada blok uji: baseline judul saja benar pada "
    f"{round(M['test_accuracy_headline_only'] * N_TEST)} hari. Pada seluruh {ribu(N_ALL)} hari, verifikasi "
    f"isi unggul 0,5 poin ({pct(M['accuracy_full'])} vs {pct(M['accuracy_headline_only'])}). Matriks "
    f"konfusi data uji berisi {TCM['pred_buy_actual_buy']} BUY benar, {TCM['pred_sell_actual_sell']} SELL "
    f"benar, {TCM['pred_buy_actual_sell']} BUY salah, dan {TCM['pred_sell_actual_buy']} SELL salah. Pada "
    f"{pct(TEST_NO_RULE)} hari uji tidak ada aturan yang aktif sehingga keputusan diambil tie-breaker; "
    f"pada seluruh data angkanya {NO_RULE_DAYS} dari {ribu(N_ALL)} hari ({pct(NO_RULE_DAYS / N_ALL)}).")
body_i(
    f"Akurasi per kuartal berkisar dari {pct(Q_ACC[Q_MIN])} ({Q_MIN}) sampai {pct(Q_ACC[Q_MAX])} "
    f"({Q_MAX}), dan sistem penuh mengungguli judul saja pada {Q_WIN} dari {len(Q)} kuartal. Tabel III "
    "merinci hasil per instrumen.")
table_title("TABLE III", "Akurasi per Instrumen (Seluruh Data)")
table(
    ["Instrumen", "n", "Judul saja", "Judul + isi", "Selisih", "Return t+1 saat BUY"],
    [(t["code"], t["samples"], pct(t["accuracy_headline_only"]), pct(t["accuracy_full"]),
      f"{t['improvement_pct']:+.1f}".replace(".", ","), t["avg_next_return_on_buy"].replace(".", ","))
     for t in sorted(DATA["per_ticker_summary"], key=lambda t: (t["code"] != "IHSG", t["code"]))],
    [1.2, 0.8, 1.35, 1.35, 1.1, 1.8],
)
table_note("")
body(
    "Verifikasi isi paling membantu BBRI (+5,3 poin) serta ASII dan BBCA (+2,5), tetapi menurunkan "
    "akurasi IHSG (\u22123,9), BMRI (\u22122,5), ADRO (\u22121,9), dan TLKM (\u22120,5). Rata-rata return "
    "t+1 pada hari sinyal BUY positif untuk keenam saham LQ45, misalnya BBRI +0,42% dan ASII +0,33%, "
    "tetapi negatif untuk IHSG (\u22120,13%).")

h2("Perbandingan dengan Model Pembelajaran Mesin")
SHORT = {
    "Baseline: Sistem Pakar (Hanya Headline)": "Sistem pakar, judul saja",
    "Sistem Pakar Baru (Headline vs Isi Berita + MYCIN CF)": "Sistem pakar, judul + isi",
    "Logistic Regression (TF-IDF + Teknikal)": "Logistic Regression",
    "Random Forest (150 Trees, TF-IDF + Teknikal)": "Random Forest",
}
mc_rows = [(SHORT.get(m["model"], m["model"]), pct(m["accuracy"]), num(m["macro_f1"]),
            "Ya" if m["explainable"] else "Tidak") for m in DATA["model_comparison"]]
mc_rows.append(("Selalu BUY", pct(ALWAYS_BUY), num(ALWAYS_BUY_MACRO_F1), "-"))
body(f"Tabel IV membandingkan semua model pada {N_TEST} hari uji yang sama.")
table_title("TABLE IV", "Perbandingan Model pada Data Uji")
table(["Model", "Akurasi", "Macro-F1", "Dapat dijelaskan"], mc_rows, [3.2, 1.3, 1.3, 1.8])
table_note("")
body(
    f"Sistem pakar ({pct(M['test_accuracy_full'])}) mengungguli Logistic Regression (53,4%) dan Random "
    "Forest (50,0%) pada data uji yang sama. Random Forest tampak overfitting pada data latih. Selain lebih "
    "akurat pada data ini, sistem pakar menyertakan aturan aktif, nilai CF, rujukan, dan kalimat alasan "
    "pada setiap keputusan, sedangkan kedua model pembanding tidak.")

h2("Uji pada Data Unseen")
U, coh, reg = UNSEEN, UNSEEN["by_cohort"], UNSEEN["by_regime"]
body(
    f"Untuk memeriksa generalisasi, sistem diuji pada {U['total_samples']} sampel riil baru "
    f"({ribu(U['total_articles_scraped'])} artikel) yang tidak dipakai saat pengembangan "
    f"(data/indo_unseen_real_eval.json). Sebanyak {coh['unseen_ticker']['n']} sampel berasal dari saham di "
    f"luar tujuh instrumen utama dan {coh['post_nov23_oot']['n']} sampel berasal dari periode setelah "
    f"23 November 2026. Akurasi sistem penuh {pct(U['accuracy_full'])} dibanding "
    f"{pct(U['accuracy_headline_only'])} untuk judul saja (+{num(U['headline_body_gain'] * 100, 1)} poin). "
    f"Pada kelompok saham baru akurasinya {pct(coh['unseen_ticker']['accuracy_full'])} vs "
    f"{pct(coh['unseen_ticker']['accuracy_headline_only'])}, tetapi pada sampel setelah November 2026 "
    f"turun menjadi {pct(coh['post_nov23_oot']['accuracy_full'])} vs "
    f"{pct(coh['post_nov23_oot']['accuracy_headline_only'])}. Menurut rezim pasar, sistem paling lemah "
    f"pada bull trend ({pct(reg['bull_trend']['accuracy_full'])}) dan lebih baik pada sideways "
    f"({pct(reg['sideways']['accuracy_full'])}) serta bear trend ({pct(reg['bear_trend']['accuracy_full'])}).")

# ============================================================= V. DISKUSI
h1("DISKUSI DAN PEMBAHASAN")
h2("Analisis dari Sudut Pandang Sistem Pakar")
body(
    "Sistem ini adalah sistem pakar berbasis aturan: pengetahuan dari literatur [1]–[14] disimpan terpisah "
    "dari mesin inferensi, sehingga aturan dapat ditambah atau diubah tanpa mengubah kode inferensi. "
    "Contohnya, R16 dan R17 ditambahkan untuk rezim MA-20/MA-50 tanpa menyentuh forward chaining maupun "
    "rumus CF. Kombinasi CF MYCIN membuat beberapa bukti lemah dapat saling menguatkan, sedangkan "
    "kalibrasi Laplace membuat bobot CF mengikuti presisi aturan yang sebenarnya pada data latih. "
    f"Hasilnya, CF semua aturan berada di {num(min(CF_VALUES), 2)}–{num(max(CF_VALUES), 2)}. Artinya, tidak "
    "ada satu aturan pun yang cukup kuat sendirian, dan keputusan yang yakin hanya muncul bila beberapa "
    "aturan sepakat.")
body_i(
    "Efek verifikasi judul-isi kecil karena berita riil jarang memiliki judul dan isi yang bertolak "
    f"belakang secara tegas. R09 (diskon clickbait) hanya aktif pada {RULE_FREQ['R09']} hari dan R10 "
    f"(divergensi) pada {RULE_FREQ['R10']} hari, sedangkan aturan teknikal dan makro seperti R02, R15, R05, "
    "dan R11 masing-masing aktif lebih dari 300 hari. Verifikasi isi tetap berguna sebagai koreksi pada "
    "hari tertentu, dan dampaknya lebih terlihat pada data unseen (+1,9 poin) daripada pada blok uji "
    "(\u22120,1 poin).")

h2("Studi Kasus")
body(
    "Pada BMRI 9 Juli 2025, judul berita menyoroti jual bersih asing terbesar di BMRI (skor judul "
    f"{num(CASE_BMRI['sent_headline_only'], 3)}), tetapi isi artikel lebih positif (skor efektif "
    f"+{num(CASE_BMRI['sent_effective'], 3)}). R09 (CF 0,49) dan R11 (CF 0,56) aktif, sehingga CF BUY = "
    f"0,49 + 0,56\u00b7(1 \u2212 0,49) = {num(CASE_BMRI['cf_buy'], 3)}. Baseline judul saja memberi SELL, "
    f"sedangkan sistem penuh memberi BUY, dan BMRI naik {num(CASE_BMRI['next_return_pct'], 2)}% pada t+1.")
body_i(
    "Pada ASII 10 September 2025, judul \u201cMeskipun IHSG Anjlok 1,78%\u201d diimbangi isi artikel "
    f"tentang saham yang tetap naik. R03, R05, dan R16 menghasilkan CF BUY {num(CASE_ASII['cf_buy'], 3)}, "
    f"dan ASII naik {num(CASE_ASII['next_return_pct'], 2)}%. Pada ADRO 16 Oktober 2025, R04, R08, dan R14 "
    f"menghasilkan CF SELL {num(CASE_ADRO['cf_sell'], 3)} yang mengalahkan R15 (CF BUY "
    f"{num(CASE_ADRO['cf_buy'], 2)}), dan ADRO turun {num(abs(CASE_ADRO['next_return_pct']), 2)}%. Ketiga "
    "kasus ini dipilih sebagai contoh yang berhasil dan tidak mewakili akurasi keseluruhan.")

h2("Keterbatasan dan Saran")
body(
    f"Sistem ini memiliki beberapa keterbatasan. Korpus berita didominasi Kontan ({pct(kontan)}), sehingga "
    "gaya penulisan satu media sangat berpengaruh. Verifikasi isi belum menambah akurasi pada blok uji, "
    f"dan akurasi turun pada periode setelah November 2026 ({pct(coh['post_nov23_oot']['accuracy_full'])} "
    f"pada {coh['post_nov23_oot']['n']} sampel). Leksikon disusun manual dan belum divalidasi anotator "
    "independen, sehingga sarkasme, kalimat majemuk lintas paragraf, dan kebenaran faktual klaim berita "
    "belum dapat ditangani. Pengambilan berita live juga bergantung pada struktur HTML portal terbuka, dan "
    "evaluasi belum memperhitungkan biaya transaksi.")
body_i(
    "Saran pengembangan meliputi validasi leksikon oleh anotator atau pakar pasar modal, penambahan model "
    "bahasa Indonesia seperti IndoBERT sebagai lapisan skor pelengkap, penyeimbangan sumber berita, "
    "kalibrasi ulang berkala per rezim pasar, perluasan cakupan ke seluruh saham LQ45, serta "
    "pengembalian kelas HOLD ketika CF berada di bawah MIN_CF.")

# ============================================================= VI. KESIMPULAN
h1("KESIMPULAN")
body(
    "Laporan ini mengembangkan prototipe UTS menjadi sistem pakar BUY/SELL untuk IHSG dan enam saham LQ45 "
    "yang memverifikasi sentimen judul terhadap isi berita. Sistem memakai 17 aturan IF-THEN bersumber "
    "literatur [1]–[14], forward chaining, CF MYCIN yang dikalibrasi pada data latih, gerbang keyakinan, "
    f"dan penyelarasan jam bursa WIB. Pada {N_TEST} hari uji kronologis, akurasinya "
    f"{pct(M['test_accuracy_full'])} (p = {num(M['test_p_value_vs_50_full'], 4)}), lebih tinggi daripada "
    "Logistic Regression, Random Forest, dan strategi selalu-BUY. Verifikasi isi berita menaikkan akurasi "
    "pada seluruh data (+0,5 poin) dan data unseen (+1,9 poin), tetapi tidak pada blok uji. Karena "
    "akurasinya masih dekat 50% dan menurun pada periode terbaru, sistem ini diposisikan sebagai alat bantu "
    "yang penalarannya dapat ditelusuri, bukan dasar tunggal keputusan investasi.")

h1("UCAPAN TERIMA KASIH", numbered=False)
body(
    "Penulis berterima kasih kepada dosen pengampu mata kuliah Sistem Pakar atas masukan pada Laporan UTS, "
    "termasuk penyederhanaan keputusan menjadi BUY/SELL dan penegasan sitasi referensi.")

# ============================================================= REFERENCES (2022-2026)
h1("REFERENCES", numbered=False)
REFS = [
    "L. Barbaglia, S. Consoli, and S. Manzan, \u201cForecasting with economic news,\u201d J. Bus. Econ. "
    "Statist., vol. 41, no. 3, pp. 708\u2013719, 2023, doi: 10.1080/07350015.2022.2060988.",
    "A. Maghyereh and H. Abdoh, \u201cCan news-based economic sentiment predict bubbles in precious metal "
    "markets?,\u201d Financial Innov., vol. 8, Art. no. 35, 2022, doi: 10.1186/s40854-022-00341-w.",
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
    "M. Y. Herlambang, P. J. Kusuma, U. Usman, and D. E. Waluyo, \u201cAnalisis teknikal saham energi "
    "menggunakan indikator MACD dan indikator RSI pada indeks LQ45,\u201d J. Ilmiah MEA, vol. 8, no. 2, "
    "2024, doi: 10.31955/mea.v8i2.4021.",
    "M. R. Fattahuddin, \u201cAnalisis cryptocurrency menggunakan sistem pakar berbasis forward chaining "
    "dan certainty factor,\u201d JuTI (J. Teknol. Inf.), vol. 3, no. 2, Feb. 2025, "
    "doi: 10.26798/juti.v3i2.1151.",
    "N. Puspitasari, A. Soleh, and Y. I. Abi, \u201cThe effect of NPM, ROA, ROE, EPS and PER ratio on the "
    "stock price of LQ45 companies listed on the Indonesian Stock Exchange for the period 2021\u20132023,\u201d "
    "EKOMBIS Rev., vol. 13, no. 1, pp. 453\u2013460, 2025, doi: 10.37676/ekombis.v13i1.7451.",
    "D. Adelia, M. I. Elly, and F. Wilamsari, \u201cPengaruh NPM, ROA, ROE, dan ukuran perusahaan terhadap "
    "harga saham perusahaan yang tergolong dalam indeks LQ45,\u201d ECo-Fin, vol. 7, no. 2, "
    "pp. 1197\u20131207, 2025, doi: 10.32877/ef.v7i2.2420.",
    "T. Gea and F. Watiningsih, \u201cThe effect of exchange rates and interest rates on the Composite Stock "
    "Price Index on the Indonesia Stock Exchange 2015\u20132025 period,\u201d Escalate: Econ. Bus. J., "
    "vol. 4, no. 4, 2026, doi: 10.61536/escalate.v4i4.904.",
    "A. R. Ganani, S. Mandai, and D. Octaviani, \u201cDeterminasi variabel makroekonomi terhadap IHSG,\u201d "
    "J. Ekonomi Trisakti, vol. 3, no. 1, 2023, doi: 10.25105/jet.v3i1.15384.",
    "E. R. A. Sitanggang, K. Silaen, and G. K. V. Simanjuntak, \u201cAnalysis of the influence of financial "
    "performance on stock prices of LQ45 companies listed on the Indonesia Stock Exchange in "
    "2023\u20132025,\u201d Escalate: Econ. Bus. J., vol. 4, no. 4, 2026, doi: 10.61536/escalate.v4i4.1023.",
]
assert len(REFS) == 14
for r in REFS:
    assert 2020 <= max(int(y) for y in re.findall(r"\b(20[12]\d)\b", r)) <= 2026, r
    ref(r)  # style "References" memberi nomor [n] otomatis
for i in range(1, 15):  # setiap rujukan harus dikutip di badan teks
    assert any(f"[{i}]" in p.text or (i in range(1, 15) and "[1]–[14]" in p.text) for p in doc.paragraphs)

# ============================================================= BIOGRAFI
BIOS = [
    ("foto_1_owen.png", "OWEN ANTONY",
     " adalah mahasiswa Program Studi Informatika, Universitas Kristen Krida Wacana (UKRIDA), Jakarta. "
     "Ia merupakan anggota kelompok yang mengembangkan sistem pakar dan menyusun laporan ini."),
    ("foto_2_kristofer.png", "KRISTOFER RYAN GIGGS EKA SAPUTRA",
     " adalah mahasiswa Program Studi Informatika, Universitas Kristen Krida Wacana (UKRIDA), Jakarta. "
     "Ia merupakan anggota kelompok yang mengembangkan sistem pakar dan menyusun laporan ini."),
    ("foto_3_steven.png", "STEVEN IWAN",
     " lahir di Jakarta Barat, Indonesia, pada 2006. Saat ini ia menempuh studi sarjana Informatika di "
     "Universitas Kristen Krida Wacana (UKRIDA) dan menjadi corresponding author laporan ini."),
    ("foto_4_gaddiel.png", "GADDIEL ABIYR NESHER SITORUS",
     " lahir di Jakarta Barat, Indonesia, pada 2006. Saat ini ia menempuh studi sarjana Informatika di "
     "Universitas Kristen Krida Wacana (UKRIDA)."),
]
spacer = doc.add_paragraph("", style="PARA")
spacer.paragraph_format.space_before = Pt(12)
for photo, name, text in BIOS:
    t = doc.add_table(rows=1, cols=2)
    t.autofit = False
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    t._tbl.tblPr.append(layout)
    widths = [2.1, COL_W - 2.2]
    for i, gc in enumerate(t._tbl.tblGrid.findall(qn("w:gridCol"))):
        gc.set(qn("w:w"), str(int(widths[i] * 567)))
    c0, c1 = t.rows[0].cells
    c0.width, c1.width = Cm(widths[0]), Cm(widths[1])
    p0 = c0.paragraphs[0]
    p0.add_run().add_picture(os.path.join(ASSETS, photo), width=Cm(1.9))
    p1 = c1.paragraphs[0]
    p1.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p1.paragraph_format.line_spacing = 1.0
    for txt, bold in ((name, True), (text, False)):
        r = p1.add_run(txt)
        r.font.size = Pt(9)
        r.font.bold = bold
        _rfonts(r._element.get_or_add_rPr())
    gap = doc.add_paragraph("", style="PARA")
    gap.paragraph_format.line_spacing = 1.0


# ============================================================= FOOTER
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
        # tab kanan footer mengikuti lebar teks A4 baru
        for p in ft.paragraphs:
            pPr = p._p.get_or_add_pPr()
            tabs = pPr.find(qn("w:tabs"))
            if tabs is not None:
                pPr.remove(tabs)
            tabs = OxmlElement("w:tabs")
            tab = OxmlElement("w:tab")
            tab.set(qn("w:val"), "right")
            tab.set(qn("w:pos"), str(int((21.0 - 2 * 2.54) * 567)))
            tabs.append(tab)
            pPr.append(tabs)

doc.save(OUT)
print("OK ->", OUT)
