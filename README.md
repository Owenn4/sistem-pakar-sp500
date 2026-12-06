# Sistem Pakar Rekomendasi Saham Indonesia (IHSG & LQ45) — Headline vs Isi Berita & MYCIN CF

Sistem Pakar berbasis aturan (*rule-based expert system*) yang menghasilkan rekomendasi **BUY** atau **SELL** pada **Indeks Harga Saham Gabungan (`^JKSE`)** dan saham LQ45 Bursa Efek Indonesia (`BBCA.JK`, `BBRI.JK`, `BMRI.JK`, `TLKM.JK`, `ASII.JK`, `ADRO.JK`, serta kode saham BEI lainnya yang diminta pengguna). Sistem membandingkan sentimen **judul berita (*headline*)** dengan sentimen **isi artikel (*body*)**, lalu menggabungkannya dengan indikator teknikal dari harga historis (`yfinance`).

---

## 1. Alur Program Singkat

```
Berita (RSS + isi artikel) ─┐
                            ├─► make_facts ─► fuzzify ─► infer (15 aturan + CF MYCIN) ─► BUY / SELL + alasan
Harga yfinance (MA-20, RSI) ┘
```

1. **Akuisisi data** (`indo_market.py`): harga 2 tahun lewat yfinance untuk menghitung Tren vs MA-20, RSI-14, dan Volatilitas 20 hari. Berita diambil dari Bing News RSS (berita per emiten dan kata kunci Reuters) serta RSS CNBC Indonesia Market. Isi artikel diambil dari halaman CNBC Indonesia, Detik, Antara, dan Kontan. Hasil di-*cache* 10 menit.
2. **Analisis teks** (`nlp.py`): tiap artikel diberi skor judul dan skor isi dengan kamus sentimen bilingual (Indonesia + Inggris). Selisih keduanya menentukan status verifikasi dan bobot judul vs isi.
3. **Agregasi dan fuzzifikasi** (`fuzzification.py`): artikel digabung (65% berita emiten + 35% berita makro IHSG, berbobot sumber), lalu angka dipetakan ke label linguistik (`very_neg … very_pos`, `oversold … overextended`, dan seterusnya).
4. **Inferensi** (`rules.py`, `inference.py`): *forward chaining* pada 15 aturan IF–THEN. Keyakinan tiap aksi dihitung dengan kombinasi CF MYCIN. Hasil akhir lolos gerbang `MIN_CF = 0.25` dan `MIN_MARGIN = 0.05`. Jika tidak lolos, *tie-breaker* menentukan BUY atau SELL.
5. **Penjelasan**: setiap keputusan disertai aturan yang menyala, langkah perhitungan CF, serta alasan dalam bahasa manusia (*Reason to Buy / Reason to Sell*).

---

## 2. Fitur Utama

1. **Perbandingan *Headline* vs *Isi Berita*** (`analyze_article_headline_vs_body`). Status verifikasi menentukan bobot:

   | Status | Kondisi | Bobot judul : isi |
   |---|---|---|
   | `CLICKBAIT_EXAGGERATED` | Judul jauh lebih ekstrem dari isi, atau memuat kata sensasional | 20 : 80 |
   | `DIVERGENT_CONTENT` | Arah sentimen judul berlawanan dengan isi | 15 : 85 |
   | `CONFIRMED_CONSISTENT` | Judul dan isi searah | 35 : 65 |
   | `HEADLINE_ONLY` | Isi tidak tersedia | 100 : 0 |

2. **Kamus sentimen bilingual berbasis 7 aspek (FiGAS)**: sekitar 390 kata dan 80 frasa ekonomi (Indonesia dan Inggris/Reuters) dengan bobot `[-1.0, +1.0]`. Aspeknya: moneter & suku bunga, rupiah & arus modal asing, keuangan emiten, inflasi, komoditas & sektor riil, makroekonomi, dan sentimen bursa. Kamus menangani penguat (*sangat*), pelemah (*tipis*), negasi, dan pembalikan polaritas (misal "inflasi melandai" bernilai positif).

3. **Keputusan biner BUY / SELL dengan 15 aturan ber-referensi (`R01`–`R15`)**: tiap aturan memiliki rujukan literatur `[1]`–`[14]` dan alasan bahasa manusia. CF aturan dikalibrasi sebagai presisi terhaluskan Laplace, `CF = (benar + 3) / (menyala + 6)`, pada data latih kronologis. Hasilnya berkisar **0,44–0,56**.

4. **Pembobotan sesi bursa** (`market_hours.py`): berita diklasifikasikan menurut jam terbit (*pre-market*, *intraday*, *after-hours*, *non-trading*) dan diberi bobot peluruhan waktu. Modul ini dipakai pada eksperimen dan evaluasi, dan tidak dipanggil oleh endpoint live di `main.py`.

5. **Pembanding *headline-only***: endpoint analisis live juga menghitung keputusan jika hanya judul yang dibaca, sehingga pengaruh pembacaan isi berita terlihat di UI.

---

## 3. Data & Evaluasi

### 3.1 Dataset historis
Dataset dibuat oleh `scripts/build_indo_2y_dataset.py` dan disimpan di `data/indo_historical_2y_dataset.json`.

| Item | Nilai |
|---|---|
| Periode | 7 Jan 2025 – 23 Nov 2026 |
| Instrumen | 7: IHSG, BBCA, BBRI, BMRI, TLKM, ASII, ADRO |
| Sampel (hari bursa × instrumen) | **2.650** (BMRI 445, BBCA 439, BBRI 434, TLKM 396, ASII 359, ADRO 322, IHSG 255) |
| Artikel di cache | 10.761 entri, **5.090 artikel unik** (satu artikel dapat dipakai di beberapa hari karena jendela berita `[t-3, t]`) |
| Artikel yang dianalisis | 10.743 |
| Cakupan artikel | 7.009 spesifik emiten, 3.752 makro IHSG |
| Median panjang isi artikel | 1.131 karakter |
| Berita sintetis | Tidak (`is_synthetic_news = false`) |

**Sumber berita historis**: Google News RSS dengan jendela tanggal (`after:` / `before:`), ditambah pencarian langsung di Kontan dan Detik Finance sebagai cadangan. Isi artikel penuh diambil dari portal terbuka. Reuters, Bloomberg, WSJ, FT, dan media sosial sengaja dikecualikan.

**Komposisi sumber** (cache): Kontan sekitar 82%, detikFinance 688, CNBC Indonesia 386, IDNFinancials 217, sisanya Ajaib, Investor.id, Liputan6, Kompas, dan lain-lain. Karena sangat condong ke Kontan, hasil evaluasi lebih mencerminkan gaya satu media.

**Tanpa kebocoran waktu**: artikel yang dipasangkan dengan hari bursa `t` memiliki tanggal terbit ≤ `t`. Pemilihan artikel tidak melihat label `t+1`.

### 3.2 Protokol evaluasi (Revisi-3)
Prediksi hari `t` diuji terhadap arah harga penutupan hari bursa berikutnya (`t+1`). Pembagian data bersifat kronologis:

| Split | Porsi | Sampel | Kegunaan |
|---|---|---|---|
| Tuning | 0–55% | 1.457 | Kalibrasi CF aturan |
| Validasi | 55–70% | 397 | Memilih skema CF, gerbang keputusan, ambang fuzzifikasi, dan tie-breaker |
| **Uji (out-of-sample)** | 70–100% | **796** | Dipakai sekali untuk angka akhir (2 Jun – 23 Nov 2026) |

Latih (tuning + validasi) = 1.854 sampel. Skrip: `scripts/evaluate_revisi3.py` dan `scripts/tune_revisi3_stage2_4.py`. Hasilnya tersimpan di `data/revisi3_evaluation.json` dan `data/revisi3_stage2_4.json`.

### 3.3 Hasil

| Cakupan | Headline + Isi | Headline saja |
|---|---|---|
| Seluruh data (2.650) | **53,0%** (Macro-F1 0,530) | 52,3% (Macro-F1 0,522) |
| **Uji out-of-sample (796)** | **56,7%** (Macro-F1 0,565) | 56,4% (Macro-F1 0,564) |
| Latih (1.854) | 51,5% (Macro-F1 0,514) | tidak dilaporkan |

Pada data uji, interval kepercayaan Wilson 95% untuk akurasi Headline + Isi adalah **53,2%–60,1%**, dan uji binomial satu sisi terhadap 50% menghasilkan p = 0,0001. Presisi sinyal pada data uji: BUY 58,5%, SELL 54,5%.

Perbandingan model pada data uji yang sama:

| Model | Akurasi | Macro-F1 | Dapat dijelaskan |
|---|---|---|---|
| **Sistem Pakar (Headline + Isi + MYCIN CF)** | **56,7%** | 0,565 | Ya |
| Sistem Pakar (Headline saja) | 56,4% | 0,564 | Ya |
| Logistic Regression (TF-IDF + teknikal) | 53,4% | 0,531 | Tidak |
| Random Forest (150 pohon, TF-IDF + teknikal) | 50,0% | 0,499 | Tidak |

### 3.4 Catatan interpretasi
- **Keunggulan membaca isi berita masih kecil.** Pada data uji selisihnya 0,25 poin persentase (2 prediksi benar dari 796), dan pada seluruh data 0,7 poin. Selisih sekecil itu belum dapat dibedakan dari kebetulan.
- **Hasil per instrumen beragam.** Membaca isi berita lebih baik pada ASII (+4,7), BBRI (+4,1), dan BBCA (+1,4) poin. Hasilnya sama pada ADRO, dan lebih buruk pada BMRI (−1,6), TLKM (−1,3), dan IHSG (−3,9) poin. Rincian ada di `per_ticker_summary` pada dataset.
- **Akurasi latih (51,5%, p = 0,11) tidak berbeda nyata dari 50%.** Angka 56,7% pada data uji berasal dari satu periode (Jun–Nov 2026), jadi sebaiknya tidak dianggap sebagai ukuran performa jangka panjang.
- Sebagian pilihan konfigurasi (aturan `R15`, bobot tie-breaker, ambang fuzzifikasi) dipilih lewat akurasi validasi. Data uji hanya dipakai sekali setelah konfigurasi dikunci.
- Sekitar 23% sampel uji tidak memicu aturan apa pun, sehingga keputusannya ditentukan oleh *tie-breaker*.
- Sistem ini adalah alat bantu belajar dan tidak boleh dipakai sebagai saran investasi.

---

## 4. Struktur Repositori

```
.
├── expert_system/
│   ├── nlp.py                 # Kamus FiGAS bilingual & mesin perbandingan Headline vs Isi
│   ├── fuzzification.py       # Agregasi 2-tingkat (65% emiten + 35% makro) & fuzzifikasi
│   ├── rules.py               # 15 aturan IF-THEN (BUY vs SELL) + sitasi [1]-[14]
│   ├── inference.py           # Forward chaining, kombinasi CF MYCIN, tie-breaker & penjelasan
│   ├── indo_market.py         # Harga yfinance & scraper berita live (RSS)
│   ├── market_hours.py        # Klasifikasi sesi bursa & bobot peluruhan waktu
│   ├── test_cases.py          # 14 kasus regresi & 10 unit test NLP bilingual
│   └── benchmark.py           # Memuat dataset evaluasi untuk tab evaluasi
├── data/
│   ├── indo_historical_2y_dataset.json     # Dataset evaluasi (2.650 sampel)
│   ├── real_historical_news_cache.json     # Cache berita historis hasil scraping
│   ├── real_historical_news_cache.backup.json
│   ├── revisi3_evaluation.json             # Hasil kalibrasi CF & gerbang (Revisi-3)
│   └── revisi3_stage2_4.json               # Hasil tuning aturan, tie-breaker, ambang fuzzifikasi
├── scripts/
│   ├── build_indo_2y_dataset.py     # Scrape berita historis, bangun & evaluasi dataset
│   ├── enrich_news_timestamps.py    # Melengkapi jam terbit (WIB) pada cache berita
│   ├── evaluate_revisi3.py          # Evaluasi beku & kalibrasi CF (Tahap 0-1)
│   ├── tune_revisi3_stage2_4.py     # Tuning aturan, tie-breaker, fuzzifikasi (Tahap 2-4)
│   └── experiment_market_hours.py   # Eksperimen time-decay & penyelarasan jam bursa
├── notebooks/                       # Notebook pendamping (v1, Indonesia v4, India v31)
├── docs/                            # Laporan akhir, diagram alur (.drawio), skrip pembuat laporan
├── static/
│   ├── app.js                       # Controller UI
│   └── styles.css
├── templates/
│   └── index.html                   # Dashboard web
├── tests/
│   └── test_expert_system.py        # Pytest
├── main.py                          # Server FastAPI
└── requirements.txt
```

### Endpoint API

| Endpoint | Fungsi |
|---|---|
| `GET /` | Dashboard web |
| `POST /api/live-stock-analyze` | Analisis saham live (harga yfinance + berita RSS) |
| `POST /api/analyze` | Simulator dengan input judul/isi dan indikator manual |
| `GET /api/tickers` | Daftar saham unggulan |
| `GET /api/rules` | 15 aturan, referensi, dan metadata kalibrasi CF |
| `GET /api/test-cases`, `GET /api/unit-tests` | Menjalankan kasus regresi dan unit test |
| `GET /api/benchmarks`, `GET /api/historical-events` | Hasil evaluasi historis |
| `GET /api/lexicon` | Kamus sentimen |

---

## 5. Cara Menjalankan

```bash
pip install -r requirements.txt
python -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```
Buka di browser: **http://127.0.0.1:8000**

Pengujian otomatis:
```bash
python -m pytest tests/test_expert_system.py -v
```

Membangun ulang dataset dan evaluasi (membutuhkan internet; tanpa `--refresh` skrip memakai cache berita yang ada):
```bash
python scripts/build_indo_2y_dataset.py
python scripts/evaluate_revisi3.py            # laporan saja; tambahkan --apply untuk menulis ke dataset
python scripts/tune_revisi3_stage2_4.py
```

Jika yfinance atau RSS gagal saat mode live, API mengembalikan peringatan (`news_warning`). Indikator teknikal yang tampil pada kondisi itu adalah nilai cadangan, bukan data pasar sebenarnya.

---

## 6. Daftar Pustaka (Referensi Akademik & Buku Investasi Saham [1]–[14])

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
