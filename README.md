# Sistem Pakar Rekomendasi Saham Indonesia (IHSG & LQ45) — Headline vs Isi Berita & MYCIN CF

Sistem Pakar berbasis aturan (*rule-based expert system*) yang menghasilkan rekomendasi keputusan **BUY** atau **SELL** pada **Indeks Harga Saham Gabungan (`^JKSE`)** dan **Saham Unggulan LQ45 Bursa Efek Indonesia (`BBCA.JK`, `BBRI.JK`, `BMRI.JK`, `TLKM.JK`, `ASII.JK`, `ADRO.JK`, serta request kode saham BEI lainnya)** dengan membandingkan sentimen **Judul Berita (*Headline*) vs Isi Artikel (*Full Body Text*)** dari portal berita nasional & internasional (**Reuters**) serta indikator harga historis 2 tahun terakhir (`yfinance`).

---

## 1. Inovasi Utama & Jawaban atas Evaluasi Dosen

1. **Data Pasar Modal Indonesia Terbaru (Rentang 2 Tahun Terakhir: 2024–2026)**
   - Fokus pada **IHSG (`^JKSE`)** dan saham *Blue Chip* Indonesia (`BBCA.JK`, `BBRI.JK`, `BMRI.JK`, `TLKM.JK`, `ASII.JK`, `ADRO.JK`, plus fitur *Custom Ticker Request*).
   - Mengambil data harga saham harian selama 2 tahun terakhir secara *real-time* melalui `yfinance` untuk menghitung **Tren vs MA-20**, **RSI-14**, dan **Volatilitas 20 Hari**.
   - Mengambil 10–15 berita harian dari sumber nasional (**CNBC Indonesia Market, Antara Ekonomi, Detik Finance, Kontan**) dan internasional (**Reuters**) secara etis (*Polite RSS & Article Body Extraction* dengan *rate-limiting* dan *caching*).

2. **Inovasi Perbandingan *Headline* vs *Isi Berita* (*Clickbait Discount & Content Verification*)**
   - Mengatasi masalah judul berita finansial yang sering dilebih-lebihkan (*clickbait/hiperbolis*) dengan membandingkan skor sentimen judul ($S_{\text{head}}$) terhadap skor sentimen isi berita lengkap ($S_{\text{body}}$):
     - **Headline Hiperbolis / Clickbait (`CLICKBAIT_EXAGGERATED`)**: Bobot judul didiskon menjadi **20%**, dan bobot isi berita dinaikkan menjadi **80%**.
     - **Divergensi Judul vs Isi (`DIVERGENT_CONTENT`)**: Ketika judul tampak netral/optimistis namun isi berita mengungkap risiko negatif (utang bengkak, rugi, *outflow*), sistem memprioritaskan **85% bobot pada isi berita**.
     - **Terkonfirmasi Fakta Isi (`CONFIRMED_CONSISTENT`)**: Kombinasi seimbang **35% Judul + 65% Isi Berita**.

3. **Kamus Sentimen Bilingual (Bahasa Indonesia + Inggris) Berbasis 7 Aspek (FiGAS)**
   - ~450 kata & frasa ekonomi dalam Bahasa Indonesia dan Bahasa Inggris (Reuters) dengan bobot `[-1.0, +1.0]`.
   - 7 Aspek Pasar Modal Indonesia: **Moneter & Suku Bunga (BI Rate/Fed)**, **Rupiah & Arus Modal Asing**, **Keuangan & Laba Emiten**, **Inflasi & Daya Beli**, **Komoditas & Sektor Riil**, **Makroekonomi & Fiskal**, serta **Sentimen Bursa/IHSG**.
   - Dilengkapi penanganan *Intensifiers*, *Dampeners*, *Negations*, dan *Directional Polarity Flip* (misal: `"inflasi melandai"` atau `"pengangguran turun"` bernilai **Positif (+)**, sedangkan `"suku bunga acuan naik"` bernilai **Negatif (-)**).

4. **Keputusan Biner Tegas (`BUY` vs `SELL`) & 14 Aturan Pakar Ber-Referensi ([1]–[14])**
   - Keputusan disederhanakan menjadi murni **BUY** dan **SELL** dengan gerbang keyakinan `MIN_CF = 0.25` dan `MIN_MARGIN = 0.05`.
   - 14 aturan produksi `IF–THEN` (`R01` s/d `R14`) dilengkapi rujukan literatur ilmiah & buku investasi saham (`[1]` s/d `[14]`), bobot CF MYCIN terkalibrasi empiris (`0.46–0.59`, *Laplace-smoothed precision* pada split latih kronologis), serta **Penjelasan Alasan Bahasa Manusia (*Reason to Buy / Reason to Sell*)**.

5. **Evaluasi Historis 2 Tahun (Jan 2025 – Nov 2026) Terhadap Harga Saham Asli ($t+1$)**
   - Menguji rekomendasi hari ke-$t$ langsung terhadap pergerakan harga penutupan asli pada hari bursa berikutnya ($t+1$) dari `yfinance` pada **224 hari bursa evaluasi** (**770 artikel berita historis riil** ter-scrape dengan `published_at <= t`, split kronologis **134 latih / 90 uji out-of-sample**):
     - **Keseluruhan (224 Hari)**: Headline+Isi **53,1%** (Macro-F1 `0.526`) vs Baseline Headline-Only **50,9%** (Macro-F1 `0.507`) — peningkatan **+2,2%**.
     - **Out-of-Sample Test (90 Hari Terakhir)**: Headline+Isi **45,6%** (Macro-F1 `0.447`) vs Baseline Headline-Only **43,3%** (Macro-F1 `0.432`) — peningkatan **+2,2%** (unggul di atas Random Forest `38,9%`, dan kompetitif terhadap Logistic Regression `50,0%` dengan transparansi penalaran penuh).

---

## 2. Struktur Repositori

```
.
├── expert_system/
│   ├── nlp.py                 # Bilingual FiGAS Lexicon (ID+EN) & Headline-vs-Body Discrepancy Engine
│   ├── fuzzification.py       # Agregasi 2-Tingkat (65% Emiten + 35% Makro IHSG) & Fuzzifikasi
│   ├── rules.py               # 14 Aturan IF-THEN (BUY vs SELL) + Sitasi Referensi [1]-[14]
│   ├── inference.py           # Forward Chaining, Kombinasi MYCIN CF & Natural Language Reasoning
│   ├── indo_market.py         # Akuisisi Harga 2 Tahun (yfinance) & Polite Multi-Source News Scraper
│   ├── test_cases.py          # 14 Regression Test Cases Indonesia & 10 Unit Tests Bilingual NLP
│   └── benchmark.py           # Evaluasi Historis 2 Tahun (2025-2026) vs Harga Asli t+1
├── data/
│   └── indo_historical_2y_dataset.json  # Dataset Evaluasi 2 Tahun (7 Instrumen BEI, 770 Artikel Riil)
├── scripts/
│   └── build_indo_2y_dataset.py         # Generator & Evaluator Dataset 2 Tahun (yfinance + Korpus Berita)
├── notebooks/
│   └── Sistem_Pakar_Saham_Indonesia_v4.ipynb  # Jupyter Notebook Pendamping Laporan
├── static/
│   ├── app.js                 # Controller UI 5-Tab (Live Stock Request, Simulator, Flowchart, Rules, Evaluasi)
│   └── styles.css             # Desain Editorial Minimalis
├── templates/
│   └── index.html             # Dashboard Web App Interaktif
├── tests/
│   └── test_expert_system.py  # Automated Pytest Suite
├── main.py                    # Server FastAPI
└── requirements.txt
```

---

## 3. Cara Menjalankan

```bash
pip install -r requirements.txt
python3 -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```
Buka di browser: **http://127.0.0.1:8000**

Untuk menjalankan pengujian otomatis:
```bash
python3 -m pytest tests/test_expert_system.py -v
```

---

## 4. Daftar Pustaka (Referensi Akademik & Buku Investasi Saham [1]–[14])

1. **[1] L. Barbaglia, S. Consoli, and S. Manzan (2023)**, “Forecasting with Economic News,” *Journal of Business & Economic Statistics*, vol. 41, no. 3, pp. 708–719.
2. **[2] A. Maghyereh and H. Abdoh (2022)**, “Can news-based economic sentiment predict bubbles in precious metal markets?,” *Financial Innovation*, vol. 8, art. no. 35.
3. **[3] S. Consoli, L. Barbaglia, and S. Manzan (2022)**, “Fine-grained, aspect-based sentiment analysis on economic and financial lexicon,” *Knowledge-Based Systems*, vol. 247, art. no. 108781.
4. **[4] J. Bi (2022)**, “Stock Market Prediction Based on Financial News Text Mining and Investor Sentiment Recognition,” *Mathematical Problems in Engineering*, vol. 2022, art. no. 2427389.
5. **[5] A. Wildan and R. Sari (2022)**, “Metode Certainty Factor pada Sistem Pakar Identifikasi Penyakit Mental,” *Journal of Informatics and Information Security (JIFORTY)*, vol. 1, no. 1, doi: 10.31599/1n4z9070 *(rujukan metode MYCIN CF)*.
6. **[6] A. K. Aprianto, I. Permadi, and B. Wijayanto (2023)**, “Expert System for Diagnosing Cat Diseases Using Forward Chaining Method on Telegram Bot,” *Jurnal Teknik Informatika (JUTIF)*, vol. 4, no. 4, pp. 857–866 *(rujukan metode Forward Chaining)*.
7. **[7] K. Du, F. Xing, R. Mao, and E. Cambria (2024)**, “Financial sentiment analysis: Techniques and applications,” *ACM Computing Surveys*, vol. 56, no. 9, Art. no. 220.
8. **[8] J. J. Murphy (1999)**, *Technical Analysis of the Financial Markets*, New York Institute of Finance.
9. **[9] J. W. Wilder Jr. (1978)**, *New Concepts in Technical Trading Systems*, Trend Research, Greensboro, NC.
10. **[10] B. Graham (2003, Rev. Ed.)**, *The Intelligent Investor*, HarperBusiness, New York.
11. **[11] W. J. O'Neil (2009, 4th Ed.)**, *How to Make Money in Stocks*, McGraw-Hill, New York.
12. **[12] E. May (2013, cet. ulang 2017)**, *Smart Traders Not Gamblers*, Gramedia Pustaka Utama, Jakarta.
13. **[13] D. Wira (2015, Ed. 3)**, *Analisis Teknikal untuk Profit Maksimal*, Exceed, Jakarta.
14. **[14] R. Filbert (2014, Ed. Updated 2016)**, *Bandarmology: Membeli Saham Gaya Bandar Bursa*, Elex Media Komputindo, Jakarta.
