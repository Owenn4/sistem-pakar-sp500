# Handoff & Changelog — Branch `Experiment` (User-First UI, Live NLP & News Hardening)

> **Audience:** Developer / Teammate & AI Coding Assistant continuing work on branch `Experiment`.
> **Branch Status:** Active on **`Experiment`** (branched from `Revisi-3` commit `02ef325`). Do **NOT** alter `Revisi-3` or `main` directly unless intentionally merging.
> **Latest Commit Covered:** `ab5c252` (following `98d3faa` and `39c6a98`).
> **Test Baseline:** `python -m pytest tests/test_expert_system.py -v` -> **`8 passed`**.

---

## 1. Pernyataan Gagasan & Alasan Perubahan (Product & Engineering Rationale)

Sebelum melanjutkan pengembangan, penting memahami **mengapa** perubahan terbaru (`98d3faa` → `39c6a98` → `ab5c252`) dilakukan:

1. **Pergeseran Audiens Utama: Showcase Dosen → Pengguna Ritel (User-First):**
   * Versi sebelumnya (`Revisi-3`) dirancang untuk mempresentasikan metodologi akademik ke dosen (*Certainty Factor MYCIN*, *Fuzzifikasi*, *MA20_50*, *17 Rules*, *Flowchart*, *Evaluasi Backtest 2 Tahun*) langsung di halaman utama `/`.
   * Bagi pengguna awam/investor ritel, istilah tersebut membingungkan dan membuat halaman terasa seperti laporan penelitian, bukan alat pantau saham.
   * **Gagasan:** Halaman `/` dirombak mengikuti kejelasan portal ritel modern (terinspirasi dari tata letak *DailyIHSG*): pencarian saham + *autocomplete*, grafik harga bersih, ringkasan 4 kartu berbahasa sehari-hari, serta daftar berita dengan penjelasan dampak praktis ke saham terkait. Seluruh fitur akademik **tidak dihapus**, melainkan dipindahkan ke rute khusus **`/research`** (`templates/research.html`).

2. **Kejujuran Sinyal: Berita Kejadian Nyata vs Prediksi/Opini & Label Non-Perintah:**
   * Banyak artikel bursa hanya berisi proyeksi analis atau daftar rekomendasi harian (*"diprediksi menguat"*, *"target harga"*, *"rekomendasi beli"*), berbeda sifatnya dengan kejadian faktual (*"Dirut mengundurkan diri"*, *"Laba turun 20%"*, *"BI Rate tetap"*).
   * Sistem berbasis leksikon tidak dapat memverifikasi kebenaran faktual sebuah berita, dan kata tata kelola negatif (`mundur`, `resign`, `tersangka`) sebelumnya bahkan belum ada di `LEXICON`.
   * **Gagasan:** Setiap artikel kini diklasifikasikan otomatis menjadi **`Fakta / Kejadian`** vs **`Opini / Prediksi`**. Dalam perhitungan skor live (`/api/live-stock-analyze`), artikel opini diberi bobot lebih ringan (**`0.60×`**), badge teratas memakai bahasa analitis non-perintah (**`Cenderung Positif`**, **`Waspada Tekanan`**, **`Campuran / Hati-Hati`**) disertai penafian transparan, dan kosakata tata kelola perusahaan ditambahkan ke `LEXICON`.

3. **Menutup 5 Kelemahan Nyata Pipeline Berita *Live*:**
   * **Jendela negasi 2 kata** terlalu sempit untuk kalimat panjang bahasa Indonesia (*"Perseroan membantah tegas kabar bahwa anak usaha mengalami gagal bayar"*), namun pelebaran naif bisa menembus tanda koma/konjungsi perlawanan (*"tidak turun, justru melesat"*).
   * **Kontaminasi kalimat pesaing & pertanyaan:** Kalimat yang menyebut bank pesaing anjlok ikut menurunkan skor saham target, dan judul clickbait berbentuk pertanyaan dihitung penuh.
   * **Bing News & Reuters RSS** sebelumnya hanya memakai deskripsi pendek RSS, dan filter `TICKER_SPECIFIC` memakai kata generik `["saham", "ihsg", "emiten"]` yang meloloskan berita emiten lain.
   * **Duplikasi lintas portal:** Satu peristiwa yang sama dari Kontan, CNBC, Detik, dan Antara terhitung 4 kali di skor harian.
   * **Absennya peluruhan waktu (`time_weight`) di mode live:** Modul `market_hours.py` sudah ada untuk riset historis, tetapi belum tersambung di `/api/live-stock-analyze` sehingga berita lama setara dengan berita hari ini.

4. **Mengubah User dari Penonton Pasif Menjadi Pengguna Aktif:**
   * Karena seluruh inferensi berjalan di server, halaman awal terasa statis. Ditambahkan fitur ringan bernilai langsung bagi user: grafik interaktif 4 rentang (`1B/3B/6B/1T`) dengan *hover crosshair tooltip*, *Watchlist* lokal (`localStorage`), pembanding 2 saham (`Bandingkan`), laci sederhana **`Cek Berita Sendiri`**, *trigger words* per berita, pembersihan potongan kutipan di singkatan `Tbk.`/`PT.`, dan umpan balik `👍/👎`.

---

## 2. Riwayat Commit pada Branch `Experiment`

### Tahap Sebelumnya (Kalibrasi Model & Evaluasi Unseen)
* `fb830d8` — *Fine Tune-1* (`vol` `(0.014, 0.025)`, metrik konsensus, pengetatan rule).
* `6ccf166` — Redaman `PURE_NEWS_RULES` saat `n <= 2` (`LOW_NEWS_CF_SCALE = 0.60`), tuning `TIE_WEIGHTS = (0.25, 0.60, 0.002)`.
* `160b060` — Filter kesegaran RSS + pencocokan kata `\b`, ekspansi NLP (`402` kata + `95` frasa), evaluasi OOT Des 2026.
* `4b37a94` — Detektor rezim kausal `MA20_50` (`±2.5%`), penyesuaian `R12` + penambahan `R16`/`R17` (`17 Rules`, `16 Test Cases`), serta benchmark `803` sampel riil *unseen* (`data/indo_unseen_real_eval.json`).

### Perubahan Terbaru yang Didokumentasikan di Sini
1. **`98d3faa` (`feat(ui): redesign homepage for retail users (DailyIHSG-inspired) and move research tabs to /research`)**
2. **`39c6a98` (`fix(live-nlp): clause negation window, target-sentence weighting, Bing unwrap+body fetch, cross-media dedup & live time-decay`)**
3. **`ab5c252` (`feat(ux): add interactive 1B-1T chart tooltip, watchlist, stock compare, custom news checker & clean snippets`)**

---

## 3. Spesifikasi Teknis Lengkap per File (Untuk Model / Developer)

### A. `expert_system/nlp.py`
1. **Kosakata Tata Kelola / Risiko Manajemen:**
   * Ditambahkan ke `LEXICON`: `'mundur': -0.55`, `'resign': -0.55`, `'tersangka': -0.75`, `'diperiksa': -0.45`, `'dirombak': -0.35`, `'auditkhusus': -0.50`, `'pencabutanizin': -0.80`.
   * Ditambahkan ke `PHRASES`: `'mengundurkan diri': 'mundur'`, `'audit khusus': 'auditkhusus'`, `'pencabutan izin': 'pencabutanizin'`.
2. **Jendela Negasi Berbasis Klausa (`_tokenize_clause_aware`, `_word_score`):**
   * Kalimat dipecah di `_CLAUSE_SPLIT_RE` (`. , ; ! ? : \n` serta kata sambung perlawanan `namun|tetapi|tapi|justru|melainkan|padahal|sedangkan|sebaliknya|akan tetapi|however|but|yet|although|despite`).
   * Dalam klausa yang sama, `_word_score(tokens, i, neg_window=8)` membalik polaritas jika terdapat kata dari `NEGATIONS` atau sufiks `n't` dalam jarak **1–8 token sebelum kata target**, tanpa pernah menyeberangi batas klausa.
   * `analyze_headline_detail()` menggunakan `_tokenize_clause_aware()` yang sama (menghilangkan duplikasi logika flip arah).
3. **Pembobotan Kalimat Fokus Target & Pertanyaan (`_sentence_target_weight`):**
   * `headline_sentiment(text, is_body=False, target_keywords=None)` dan `analyze_article_headline_vs_body(..., target_keywords=None)` menerima parameter opsional `target_keywords`.
   * Kalimat tanya (`?` atau awalan `apakah/akankah/benarkah/mungkinkah/bisakah/mengapa/kenapa`) diredam bobotnya ke **`0.25`**.
   * Jika `target_keywords` diberikan: kalimat yang menyebut alias saham target diberi bobot **`1.35×` (`min 1.45`)**; kalimat yang menyebut alias emiten lain di `_KNOWN_ISSUER_GROUPS` **tanpa** menyebut target diredam ke **`0.30×`**.
   * **Invarians Kompatibilitas:** `target_keywords=None` secara default sehingga seluruh test case regresi historis dan evaluasi offline berperilaku 100% deterministik seperti sebelumnya.
4. **Klasifikasi Fakta vs Opini & Metadata User (`classify_news_kind`, `build_user_article_meta`, `_build_impact_summary`):**
   * `analyze_article_headline_vs_body()` menambahkan field non-destruktif:
     * `news_kind`: `'FACTUAL_EVENT'` | `'SPECULATIVE_OPINION'`
     * `news_kind_label`: `'Fakta / Kejadian'` | `'Opini / Prediksi'`
     * `sentiment_bucket`: `'POSITIVE'` (`>= 0.08`) | `'NEGATIVE'` (`<= -0.08`) | `'NEUTRAL'`
     * `topic_label`: label aspek terkuat dalam bahasa Indonesia
     * `impact_score_10`: float skala `1.0 .. 10.0` (opini dikali `0.90`)
     * `is_clickbait_filtered`: bool (`CLICKBAIT_EXAGGERATED` atau `DIVERGENT_CONTENT`)
     * `impact_summary`: ringkasan 1–2 kalimat dampak ke saham + kutipan bukti isi.
5. **Perbaikan Ekstraktor Kutipan (`extract_key_evidence_sentence`):**
   * Melindungi singkatan umum (`PT.`, `Tbk.`, `Persero.`, `No.`, `Rp.`, `Dr.`, dll.) dengan token sementara `<DOT>` sebelum memecah kalimat, lalu mewajibkan kandidat kalimat minimal **`>= 45` karakter dan `>= 7` kata** agar potongan tidak berhenti di nama jabatan/perusahaan pembuka.

### B. `expert_system/indo_market.py` (dan ekspor di `expert_system/__init__.py`)
1. **Data Harga Grafik Multi-Rentang & Pulse Pasar:**
   * `fetch_stock_indicators()` kini mengembalikan `price_change`, `high_60d`, `low_60d`, `history_60d`, serta **`history_1y`** (hingga `250` hari bursa terakhir).
   * Fungsi baru **`fetch_market_pulse()`** mengambil ringkasan `IHSG (^JKSE)` dan `USD/IDR (USDIDR=X)` (di-cache 10 menit).
2. **Unwrap URL Bing, Fetch Isi Paralel, & Filter Ketat:**
   * `_unwrap_news_url(url)` mengekstrak URL portal asli dari tautan redirect `bing.com/news/apiclick.aspx?...&url=...`.
   * `_fetch_article_full_body_polite()` mendukung portal terbuka ID (`cnbcindonesia.com`, `detik.com`, `antaranews.com`, `kontan.co.id`, `bisnis.com`, `investor.id`, `katadata.co.id`, `kompas.com`, `liputan6.com`, `sindonews.com`, `okezone.com`, `tempo.co`, `idxchannel.com`).
   * Dalam `fetch_live_news_for_ticker()`:
     * Artikel `advertorial` disaring keluar.
     * Filter `TICKER_SPECIFIC` Bing tidak lagi memakai kata generik `["saham", "ihsg", "emiten"]`—harus cocok dengan `meta["keywords"]`.
     * Jendela prioritas **7 hari terakhir** (`max_age_days=7`), fallback ke 14 hari hanya jika artikel `< 3`.
     * Artikel dengan `len(body) < 260` (maks 12 artikel) diperkaya isi penuh secara **paralel** via `ThreadPoolExecutor(max_workers=4)`.
     * Untuk saham individual (`norm != "^JKSE"`), hingga separuh slot `max(4, max_articles // 2)` dicadangkan bagi berita `TICKER_SPECIFIC` terbaru agar tidak tergeser oleh banjir berita makro hari yang sama.
3. **Klasterisasi Duplikat Lintas Media & Waktu WIB:**
   * `_parse_pubdate_wib()` mengonversi tanggal RSS ke `UTC+7` (`published_at_wib` + format baca UI).
   * **`deduplicate_cross_media_articles()`** menggabungkan berita beririsan token judul & angka (Jaccard `>= 0.42` atau overlap `>= 0.65` minimal 4 token) dalam selisih tanggal `±1` hari menjadi 1 representasi utama, dengan metadata `cluster_size` dan `also_covered_by: List[str]`.

### C. `expert_system/fuzzification.py`
* `make_facts()` menambahkan 2 parameter opsional yang **default-nya menjaga perilaku lama 100%**:
  * `opinion_weight: float = 1.0` (mengalikan bobot artikel `SPECULATIVE_OPINION` di `_weighted_avg`).
  * `use_target_weighting: bool = False` (jika `True` dan `ticker != "^JKSE"`, meneruskan `meta["keywords"]` untuk artikel `TICKER_SPECIFIC`).
* Menambahkan `factual_count`, `opinion_count` di `raw_facts`, meneruskan `cluster_size`, `also_covered_by`, `is_cluster_duplicate`, dan mengecualikan `is_cluster_duplicate` dari bobot `_weighted_avg`.

### D. `main.py`
* `GET /`: Merender antarmuka user-first baru (`templates/index.html`).
* **`GET /research`**: Merender antarmuka showcase akademik 5-tab lama (`templates/research.html` + `static/app.js`).
* **`GET /api/market-pulse`**: Mengembalikan `fetch_market_pulse()`.
* `GET /api/tickers`: Menambahkan `all_searchable` (`featured` + `EXTRA_TICKERS_INFO`) dan mengubah `default` ke `"BMRI.JK"`.
* `POST /api/live-stock-analyze`:
  * Menjalankan `annotate_articles(..., w_fresh=1.0, w_same=0.75, decay=1.4, cutoff_at_close=False)` terhadap tanggal WIB terkini & mengurutkan artikel menurut `(time_weight, published_at_wib)` menurun.
  * Memanggil `make_facts(..., opinion_weight=0.60, use_target_weighting=True)`.
  * Menambahkan blok **`user_summary`** (berisi `overall_badge`, `badge_tone`, `signal_label`, `confidence_pct`, `confidence_tier`, `mood_label`, `mood_subtext`, `counts`, `plain_reasons`, `technical_plain`, `top_topics`, `disclaimer`).

### E. Frontend (`templates/index.html`, `templates/research.html`, `static/user_app.js`)
* **`templates/index.html` + `static/user_app.js`:**
  * Default **Light Mode** (`localStorage` key: `ps_user_theme`).
  * Pencarian emiten + *autocomplete* nama perusahaan & kode BEI.
  * Strip `IHSG` & `USD/IDR` di header.
  * Kontrol **Watchlist** (`localStorage` key: `ps_watchlist`, tombol `☆ Pantau` / bar pantauan atas).
  * Grafik SVG interaktif dengan pemilih rentang **`1B` (`22H`), `3B` (`60H`), `6B` (`125H`), `1T` (`250H`)** dan *hover crosshair tooltip* (`date`, `Rp`, `% harian`).
  * Modal **`Cek Berita Sendiri`** (`POST /api/analyze` tanpa slider teknikal).
  * Modal **`Bandingkan 2 Saham`** (`POST /api/live-stock-analyze` side-by-side).
  * Kartu berita berfilter (`ALL`, `POSITIVE`, `NEGATIVE`, `OPINION`, `CLICKBAIT`) dengan skor `/ 10`, badge `Fakta / Kejadian` vs `Opini / Prediksi`, `Segar`, `Judul Lebay · Fokus Isi`, `Diliput X media`, chip kata kunci pemicu (`headline_tokens`), ringkasan dampak, dan tombol feedback 👍/👎 (`localStorage` key: `ps_art_feedback`).
  * Footer memuat disclaimer investasi, **Batasan Sistem** secara terbuka, dan tautan ke `/research`.
* **`templates/research.html`:** Salinan dashboard 5-tab akademik dengan tombol kembali `&larr; Tampilan Pengguna` ke `/`.

### F. `tests/test_expert_system.py`
* Menambahkan `test_live_nlp_and_fetcher_hardening()` (6 tes) serta `test_url_security_ticker_detection_and_bei_session()` dan `test_check_news_link_and_track_record_endpoints()` (total menjadi **8 tes Pytest**): menguji negasi lintas klausa (8 token & batas `'justru'`), pembobotan target vs pesaing, peredam kalimat tanya, unwrap URL Bing, klasterisasi duplikat lintas media, proteksi URL/SSRF, deteksi emiten otomatis, sesi jam bursa BEI, endpoint `/api/check-news-link`, dan `/api/track-record`.

### G. Penambahan Terbaru (Link Checker + Radar 1-Layar + Incremental Live Sync)
* **`expert_system/indo_market.py` (+ ekspor di `__init__.py`):**
  * `validate_public_http_url()` & `extract_article_from_url()` (validasi skema `http`/`https`, blokir IP privat/loopback/SSRF, timeout 6 detik, batas 2 MB, fallback meta description).
  * `detect_ticker_from_text()` untuk mendeteksi kode emiten BEI dominan dari teks berita.
  * `get_current_bei_session()` (ditambahkan juga ke `/api/market-pulse` & `/api/live-stock-analyze`).
* **`scripts/update_dataset_live.py`:**
  * Sinkronisasi incremental `(last_date + 1 s/d hari ini)` ke file terpisah **`data/indo_live_rolling_dataset.json`** tanpa pernah mengubah benchmark beku `data/indo_historical_2y_dataset.json`.
  * Menyediakan `load_combined_track_record()` untuk menggabungkan rekam jejak live + ekor dataset 2 tahun.
* **`main.py`:**
  * Refactor pipeline live ke `_analyze_live_stock_core()`.
  * Endpoint baru: `POST /api/radar` (pemindaian paralel hingga 10 saham), `POST /api/check-news-link` (verifikasi berita dari URL/teks + konteks pasar `live` 65/35 IHSG atau skenario `crash`/`bullish`/`custom`), `GET /api/track-record`, `POST /api/sync-latest`, dan `GET /api/sync-status`.
* **`templates/index.html` + `static/user_app.js`:**
  * Status sesi jam bursa BEI live di strip header.
  * Upgrade modal **`Cek Berita / Link`** (tab Link URL vs Teks Manual, auto-deteksi saham, pemilih konteks *Pasar Live Hari Ini* / *Skenario Pasar Merah* / *Pasar Hijau* / *Slider Manual*, hasil 2 lapis).
  * Modal baru **`⚡ Radar Pasar Hari Ini`** (7 Unggulan BEI & Watchlist Saya + filter cepat).
  * Seksi baru **`Rekam Jejak Prediksi Terbaru`** (toggle Saham Ini vs Semua LQ45 + tombol `Perbarui s/d Hari Ini`).

---

## 4. Batasan Sistem yang Disepakati (Explicit Limitations)

1. **Pemahaman Entitas Lintas Klausa Kompleks:** Meskipun `_sentence_target_weight()` sudah meredam kalimat yang membahas pesaing, sistem berbasis kamus kata belum memakai *dependency parser* atau LLM/IndoBERT untuk membedakan secara mutlak siapa subjek/objek pada berita dengan struktur kalimat majemuk yang rumit.
2. **Sarkasme & Verifikasi Kebenaran Fakta:** Sistem menilai pola sentimen teks & pergerakan harga, tidak mengecek kebenaran faktual suatu klaim berita maupun sarkasme halus.
3. **Data *Live* Bergantung Portal Eksternal:** Ketersediaan artikel penuh bergantung pada struktur HTML portal terbuka (`_fetch_article_full_body_polite`) dan feed RSS; media ber-*paywall* (mis. Reuters full text) tetap menggunakan deskripsi RSS.

---

## 5. Panduan Cepat untuk Model / Developer Berikutnya

* **Jalankan Uji Regresi Wajib (Sebelum & Sesudah Edit):**
  ```powershell
  python -m pytest tests/test_expert_system.py -v
  ```
* **Jalankan Server Lokal untuk Verifikasi UI:**
  ```powershell
  python -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
  ```
  * Halaman Pengguna: `http://127.0.0.1:8000`
  * Halaman Akademik: `http://127.0.0.1:8000/research`
* **Guardrails Saat Melanjutkan:**
  * Jangan mengubah nilai default `opinion_weight=1.0`, `use_target_weighting=False`, atau `target_keywords=None` pada signature fungsi inti kecuali memang ingin mengubah skor dataset historis `data/indo_historical_2y_dataset.json` (yang diawasi oleh `test_2y_dataset_accuracy_and_clickbait_improvement`).
  * Jika ingin meningkatkan lebih lanjut ke tahap produksi, kandidat fitur berikutnya yang bernilai tinggi: (1) menyimpan feedback 👍/👎 user ke endpoint backend/SQLite, (2) menambahkan metrik fundamental ringkas (PER, PBV, Dividen Yield) jika tersedia sumber API stabil, dan (3) mengeksperimenkan IndoBERT *fine-tuned* hanya sebagai skor pelengkap bila infrastruktur GPU memadai.
