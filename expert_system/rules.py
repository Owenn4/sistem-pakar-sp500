"""
Knowledge Base (Basis Pengetahuan) Sistem Pakar Saham Indonesia (IHSG & LQ45)
Berisi 17 Aturan Produksi IF-THEN untuk Keputusan Murni BUY vs SELL
(Termasuk aturan adaptif rezim pasar R16 & R17 untuk menangani Bull Trend Pullback dan Bear Trend Bounce).

Setiap aturan dilengkapi:
1. ID dan Nama Aturan
2. Fungsi Kondisi (Premis IF)
3. Keputusan (BUY atau SELL) — sesuai arahan penyederhanaan keputusan dosen
4. Bobot Certainty Factor (CF Pakar) [0.0 - 1.0] terkalibrasi empiris pada split latih kronologis
5. Referensi Pakar / Literatur Akademik & Buku Investasi Saham ([1] s/d [14])
6. Template Kondisi IF
7. Penjelasan Alasan Bahasa Manusia (Reason to Buy / Reason to Sell)
"""

from typing import List, Tuple, Callable, Dict, Any

ACADEMIC_REFERENCES: List[Dict[str, str]] = [
    {
        "id": "[1]",
        "authors": "L. Barbaglia, S. Consoli, and S. Manzan (2023)",
        "title": "Forecasting with Economic News",
        "venue": "Journal of Business & Economic Statistics, vol. 41, no. 3, pp. 708–719",
        "role": "Landasan hubungan berita aspek makroekonomi, moneter, dan inflasi terhadap pergerakan pasar."
    },
    {
        "id": "[2]",
        "authors": "A. Maghyereh and H. Abdoh (2022)",
        "title": "Can news-based economic sentiment predict bubbles in precious metal markets?",
        "venue": "Financial Innovation, vol. 8, art. no. 35",
        "role": "Landasan aturan pelonggaran moneter dan risiko gelembung harga (overextended/euforia)."
    },
    {
        "id": "[3]",
        "authors": "S. Consoli, L. Barbaglia, and S. Manzan (2022)",
        "title": "Fine-grained, aspect-based sentiment analysis on economic and financial lexicon",
        "venue": "Knowledge-Based Systems, vol. 247, art. no. 108781",
        "role": "Landasan metode FiGAS (Tokens of Interest, jendela kata ±5, dan pembalikan arah polaritas)."
    },
    {
        "id": "[4]",
        "authors": "J. Bi (2022)",
        "title": "Stock Market Prediction Based on Financial News Text Mining and Investor Sentiment Recognition",
        "venue": "Mathematical Problems in Engineering, vol. 2022, art. no. 2427389",
        "role": "Landasan penggabungan sentimen berita harian dan indikator tren harga saham."
    },
    {
        "id": "[5]",
        "authors": "A. Wildan and R. Sari (2022)",
        "title": "Metode Certainty Factor pada Sistem Pakar Identifikasi Penyakit Mental",
        "venue": "Journal of Informatics and Information Security (JIFORTY), vol. 1, no. 1, doi: 10.31599/1n4z9070",
        "role": "Landasan metode rumus kombinasi keyakinan MYCIN: CF_gab = CF1 + CF2 * (1 - CF1) pada mesin inferensi."
    },
    {
        "id": "[6]",
        "authors": "A. K. Aprianto, I. Permadi, and B. Wijayanto (2023)",
        "title": "Expert System for Diagnosing Cat Diseases Using Forward Chaining Method on Telegram Bot",
        "venue": "Jurnal Teknik Informatika (JUTIF), vol. 4, no. 4, pp. 857–866",
        "role": "Landasan metode arsitektur mesin inferensi Forward Chaining berbasis aturan produksi IF-THEN."
    },
    {
        "id": "[7]",
        "authors": "K. Du, F. Xing, R. Mao, and E. Cambria (2024)",
        "title": "Financial sentiment analysis: Techniques and applications",
        "venue": "ACM Computing Surveys, vol. 56, no. 9, Art. no. 220",
        "role": "Landasan penyaringan bias sensasionalisme/clickbait judul berita vs ekstraksi isi artikel."
    },
    {
        "id": "[8]",
        "authors": "J. J. Murphy (1999)",
        "title": "Technical Analysis of the Financial Markets",
        "venue": "New York Institute of Finance",
        "role": "Buku rujukan pakar analisis teknikal untuk konfirmasi tren Moving Average (MA-20) dan momentum."
    },
    {
        "id": "[9]",
        "authors": "J. W. Wilder Jr. (1978)",
        "title": "New Concepts in Technical Trading Systems",
        "venue": "Trend Research, Greensboro, NC",
        "role": "Buku pencipta indikator Relative Strength Index (RSI-14) dan ambang jenuh beli/jenuh jual."
    },
    {
        "id": "[10]",
        "authors": "B. Graham (2003, Rev. Ed.)",
        "title": "The Intelligent Investor",
        "venue": "HarperBusiness, New York",
        "role": "Buku klasik investasi nilai: margin of safety, kualitas laba fundamental, dan kewaspadaan risiko neraca."
    },
    {
        "id": "[11]",
        "authors": "W. J. O'Neil (2009, 4th Ed.)",
        "title": "How to Make Money in Stocks",
        "venue": "McGraw-Hill, New York",
        "role": "Buku metodologi CAN SLIM: akselerasi laba emiten (C/A) yang wajib selaras dengan arah tren pasar (M)."
    },
    {
        "id": "[12]",
        "authors": "E. May (2013, cet. ulang 2017)",
        "title": "Smart Traders Not Gamblers",
        "venue": "Gramedia Pustaka Utama, Jakarta",
        "role": "Buku praktisi pasar modal Indonesia: disiplin psikologi trader, menghindari FOMO overbought, dan konfirmasi pembalikan arah."
    },
    {
        "id": "[13]",
        "authors": "D. Wira (2015, Ed. 3)",
        "title": "Analisis Teknikal untuk Profit Maksimal",
        "venue": "Exceed, Jakarta",
        "role": "Buku praktisi teknikal Indonesia: kombinasi MA-20, RSI-14, dan larangan menangkap pisau jatuh tanpa konfirmasi rebound."
    },
    {
        "id": "[14]",
        "authors": "R. Filbert (2014, Ed. Updated 2016)",
        "title": "Bandarmology: Membeli Saham Gaya Bandar Bursa",
        "venue": "Elex Media Komputindo, Jakarta",
        "role": "Buku praktisi BEI: pelacakan arus dana institusi/asing (foreign net buy/sell) dan stabilitas kurs Rupiah."
    },
]

CF_CALIBRATION_METADATA: Dict[str, Any] = {
    "method": "Empirical Laplace-Smoothed Precision on Chronological Training Split (Zero Test Leakage)",
    "formula": "CF_rule = clip((correct_train + 3.0) / (fired_train + 6.0), 0.35, 0.85)",
    "train_samples": 1854,
    "prior_strength_k": 6,
    "prior_mean": 0.50,
    "bounds": [0.35, 0.85],
}

# Format Tuple RULES:
# (id, name, cond_fn, action, cf, academic_ref, if_text, human_reason)
RULES: List[Tuple[str, str, Callable[[Dict[str, Any]], bool], str, float, str, str, str]] = [
    (
        'R01',
        'Transmisi Pelonggaran Moneter (BI Rate / Fed Dovish)',
        lambda F: F['mon'] == 'pos' and (F['sent'] in ('pos', 'very_pos') or F['delta'] == 'improving') and F['trend'] != 'overextended' and F['rsi'] != 'overbought',
        'BUY',
        0.48,
        'Maghyereh & Abdoh (2022) [2]; Barbaglia et al. (2023) [1]; O\'Neil (2009) [11]',
        "IF aspek moneter = pos AND (sentimen_isi ∈ {pos, very_pos} OR delta = improving) AND tren ≠ overextended AND rsi ≠ overbought",
        "Penurunan suku bunga acuan (BI Rate / The Fed) atau sinyal moneter dovish yang terkonfirmasi sentimen positif menurunkan biaya modal emiten selama harga belum jenuh beli."
    ),
    (
        'R02',
        'Tekanan Inflasi & Pengetatan Suku Bunga (Hawkish)',
        lambda F: (F['infl'] == 'neg' and F['mon'] == 'neg') or (F['mon'] == 'neg' and F['rupiah'] == 'neg'),
        'SELL',
        0.55,
        'Barbaglia, Consoli & Manzan (2023) [1]; Consoli et al. (2022) [3]; Graham (2003) [10]',
        "IF (inflasi = neg AND moneter = neg) OR (moneter = neg AND rupiah = neg)",
        "Kenaikan suku bunga acuan (hawkish) akibat lonjakan inflasi atau tekanan kurs Rupiah memperberat beban bunga emiten dan menekan margin keamanan valuasi."
    ),
    (
        'R03',
        'Penguatan Rupiah & Akumulasi Modal Asing (Foreign Inflow)',
        lambda F: F['rupiah'] == 'pos' and F['sent'] in ('pos', 'very_pos') and F['rsi'] != 'overbought',
        'BUY',
        0.53,
        'Filbert (2016) [14]; Bi (2022) [4]; Du et al. (2024) [7]',
        "IF aspek rupiah_fx = pos AND sentimen_isi ∈ {pos, very_pos} AND rsi ≠ overbought",
        "Apresiasi nilai tukar Rupiah yang disertai arus modal asing masuk (foreign net buy) dan sentimen isi positif menandakan akumulasi institusional pada saham Blue Chip BEI."
    ),
    (
        'R04',
        'Depresiasi Rupiah & Arus Modal Asing Keluar (Capital Outflow)',
        lambda F: F['rupiah'] == 'neg' and F['sent'] in ('neg', 'very_neg') and F['trend'] == 'down',
        'SELL',
        0.44,
        'Filbert (2016) [14]; Bi (2022) [4]; Maghyereh & Abdoh (2022) [2]',
        "IF aspek rupiah_fx = neg AND sentimen_isi ∈ {neg, very_neg} AND tren = down",
        "Pelemahan nilai tukar Rupiah yang dibarengi aksi jual bersih investor asing (foreign net sell) dan terkonfirmasi harga yang sudah turun di bawah MA-20 mengindikasikan fase distribusi institusional pada bursa."
    ),
    (
        'R05',
        'Ekspansi Laba Emiten & Fundamental Perbankan Solid',
        lambda F: F['fin'] == 'pos' and F['sent'] in ('pos', 'very_pos') and F['econ'] != 'neg' and F['rsi'] != 'overbought',
        'BUY',
        0.52,
        'Graham (2003) [10]; O\'Neil (2009) [11]; Consoli et al. (2022) [3]',
        "IF aspek keuangan_emiten = pos AND sentimen_isi ∈ {pos, very_pos} AND makro ≠ neg AND rsi ≠ overbought",
        "Pertumbuhan laba bersih kuartalan, pembagian dividen, atau ekspansi kredit yang sehat membuktikan kualitas fundamental emiten (CAN SLIM & Margin of Safety) sedang bertumbuh kuat."
    ),
    (
        'R06',
        'Tekanan Kinerja Keuangan Emiten & Risiko Kredit',
        lambda F: F['fin'] == 'neg' and (F['econ'] == 'neg' or F['sent'] in ('neg', 'very_neg')),
        'SELL',
        0.52,
        'Graham (2003) [10]; Barbaglia et al. (2023) [1]; Consoli et al. (2022) [3]',
        "IF aspek keuangan_emiten = neg AND (makro = neg OR sentimen_isi ∈ {neg, very_neg})",
        "Penurunan laba bersih, kenaikan rasio kredit bermasalah (NPL), atau membengkaknya beban utang menggerus margin of safety dan menurunkan prospek valuasi saham."
    ),
    (
        'R07',
        'Momentum Positif Sektor Komoditas, Industri & Makro',
        lambda F: F['comm'] == 'pos' and F['econ'] != 'neg' and F['sent'] == 'very_pos' and F['trend'] != 'overextended' and F['rsi'] != 'overbought',
        'BUY',
        0.41,
        'Barbaglia, Consoli & Manzan (2023) [1]; O\'Neil (2009) [11]; Bi (2022) [4]',
        "IF sektor_komoditas = pos AND ekonomi ≠ neg AND sentimen_isi = very_pos AND tren ≠ overextended AND rsi ≠ overbought",
        "Penguatan harga komoditas ekspor utama Indonesia (batu bara, nikel, CPO) yang didukung kondisi makro stabil serta sentimen sangat positif mendorong akselerasi pendapatan emiten sektor riil."
    ),
    (
        'R08',
        'Perlambatan Sektor Komoditas, Manufaktur & Makroekonomi',
        lambda F: F['comm'] == 'neg' and F['econ'] == 'neg' and F['sent'] in ('neg', 'very_neg') and F['trend'] == 'down',
        'SELL',
        0.45,
        'Barbaglia et al. (2023) [1]; Consoli et al. (2022) [3]',
        "IF sektor_komoditas = neg AND ekonomi = neg AND sentimen_isi ∈ {neg, very_neg} AND tren = down",
        "Pelemahan harga komoditas global dan perlambatan makro yang terkonfirmasi sentimen negatif serta tren turun di bawah MA-20 menekan margin emiten sektor riil di BEI."
    ),
    (
        'R09',
        'Diskon Kepanikan Clickbait (Headline Negatif Lebay vs Isi Berita Stabil)',
        lambda F: F['sent_head'] in ('neg', 'very_neg') and F['sent'] in ('pos', 'very_pos', 'neutral') and F['credibility'] == 'clickbait_heavy',
        'BUY',
        0.49,
        'Du et al. (2024) [7]; Graham (2003) [10]; May (2017) [12]',
        "IF sentimen_headline ∈ {neg, very_neg} AND sentimen_isi ∈ {pos, very_pos, neutral} AND kredibilitas = clickbait_heavy",
        "Judul berita terdeteksi hiperbolis/clickbait menakut-nakuti pasar, tetapi verifikasi isi berita menunjukkan fundamental tetap stabil (peluang Buy on Weakness ala value investing)."
    ),
    (
        'R10',
        'Deteksi Risiko Tersembunyi di Isi Berita (Divergensi Judul vs Isi)',
        lambda F: F['sent'] in ('neg', 'very_neg') and F['sent_head'] in ('pos', 'very_pos', 'neutral') and F['trend'] == 'down',
        'SELL',
        0.44,
        'Du et al. (2024) [7]; Graham (2003) [10]; Consoli et al. (2022) [3]; Wira (2015) [13]',
        "IF sentimen_isi ∈ {neg, very_neg} AND sentimen_headline ∈ {pos, very_pos, neutral} AND tren = down",
        "Meskipun judul berita tampak netral/positif, pembacaan mendalam pada isi artikel mengungkap risiko fundamental negatif (utang, rugi, atau tekanan regulasi) yang sudah terkonfirmasi oleh harga turun di bawah MA-20."
    ),
    (
        'R11',
        'Peluang Rebound Teknikal pada Area Jenuh Jual (Oversold MA-20 / RSI-14)',
        lambda F: (F['trend'] == 'oversold' or F['rsi'] == 'oversold') and (F['sent'] in ('pos', 'very_pos') or F['delta'] == 'improving'),
        'BUY',
        0.56,
        'Wilder (1978) [9]; Murphy (1999) [8]; Wira (2015) [13]; May (2017) [12]',
        "IF (tren = oversold OR rsi = oversold) AND (sentimen_isi ∈ {pos, very_pos} OR delta = improving)",
        "Harga saham berada di area jenuh jual (RSI-14 ≤ 35 atau jauh di bawah MA-20) DAN mulai muncul konfirmasi perbaikan sentimen/momentum, menghindari jebakan menangkap pisau jatuh."
    ),
    (
        'R12',
        'Risiko Koreksi Ambil Untung pada Area Jenuh Beli (Overbought)',
        lambda F: (F['trend'] == 'overextended' or F['rsi'] == 'overbought') and (F['regime'] != 'bull_trend' or F['sent'] in ('neg', 'very_neg')) and (F['sent'] in ('neg', 'very_neg') or F['delta'] == 'deteriorating' or (F['rsi'] == 'overbought' and F['sent'] == 'very_pos')),
        'SELL',
        0.50,
        'Wilder (1978) [9]; Murphy (1999) [8]; May (2017) [12]; Maghyereh & Abdoh (2022) [2]',
        "IF (tren = overextended OR rsi = overbought) AND (rezim ≠ bull_trend OR sentimen_isi ∈ {neg, very_neg}) AND (sentimen_isi ∈ {neg, very_neg} OR delta = deteriorating OR (rsi = overbought AND sentimen_isi = very_pos))",
        "Harga saham telah naik melampaui MA-20 atau RSI-14 jenuh beli di luar rezim bull trend sehat (atau disertai sentimen negatif/euforia ekstrem), sehingga disiplin trader menyarankan ambil untung sebelum koreksi."
    ),
    (
        'R13',
        'Konfirmasi Tren Naik Sehat & Akselerasi Sentimen Positif',
        lambda F: F['sent'] == 'very_pos' and F['trend'] == 'up' and F['rsi'] not in ('bullish', 'overbought'),
        'BUY',
        0.35,
        'O\'Neil (2009) [11]; Murphy (1999) [8]; Wira (2015) [13]; Bi (2022) [4]',
        "IF sentimen_isi = very_pos AND tren = up AND rsi ∉ {bullish, overbought}",
        "Sentimen isi berita yang sangat positif terkonfirmasi oleh tren harga naik di atas MA-20 sementara RSI-14 masih memiliki ruang naik sebelum area jenuh beli."
    ),
    (
        'R14',
        'Konfirmasi Tren Turun & Sentimen Pasar Memburuk',
        lambda F: F['trend'] == 'down' and (F['sent'] in ('neg', 'very_neg') or F['delta'] == 'deteriorating'),
        'SELL',
        0.54,
        'Wira (2015) [13]; May (2017) [12]; Bi (2022) [4]',
        "IF tren = down AND (sentimen_isi ∈ {neg, very_neg} OR delta = deteriorating)",
        "Harga sudah turun di bawah MA-20 dan diperkuat sentimen berita negatif atau momentum sentimen yang memburuk, mengindikasikan tekanan jual pasar masih mendominasi sehingga disiplin cut-loss/defensif diprioritaskan."
    ),
    (
        'R15',
        'Kapitulasi Volatilitas Tinggi & Tren Turun (Panic Rebound)',
        lambda F: F['vol'] == 'high' and F['trend'] in ('down', 'oversold'),
        'BUY',
        0.52,
        'Maghyereh & Abdoh (2022) [2]; May (2017) [12]; Wira (2015) [13]',
        "IF volatilitas = high AND tren ∈ {down, oversold}",
        "Volatilitas harian tinggi (≥ 2,5%) di tengah tren turun atau jenuh jual mencerminkan kapitulasi jual jangka pendek dengan peluang pantulan teknikal (mean-reversion)."
    ),
    (
        'R16',
        'Pullback Sehat dalam Rezim Bull Trend (Buy on Dip)',
        lambda F: F['regime'] == 'bull_trend' and F['trend'] in ('down', 'flat') and F['sent'] not in ('neg', 'very_neg'),
        'BUY',
        0.54,
        'Murphy (1999) [8]; O\'Neil (2009) [11]; May (2017) [12]',
        "IF rezim = bull_trend AND tren ∈ {down, flat} AND sentimen_isi ∉ {neg, very_neg}",
        "Dalam rezim tren naik jangka menengah (MA-20 di atas MA-50), koreksi ringan atau konsolidasi datar tanpa berita negatif menjadi peluang beli saat turun (buy on dip)."
    ),
    (
        'R17',
        'Reli Sesaat dalam Rezim Bear Trend (Dead-Cat Bounce)',
        lambda F: F['regime'] == 'bear_trend' and F['trend'] == 'up' and F['sent'] not in ('pos', 'very_pos'),
        'SELL',
        0.56,
        'Murphy (1999) [8]; Wira (2015) [13]; May (2017) [12]',
        "IF rezim = bear_trend AND tren = up AND sentimen_isi ∉ {pos, very_pos}",
        "Dalam rezim tren turun jangka menengah (MA-20 di bawah MA-50), pantulan naik singkat tanpa dukungan sentimen positif rawan berbalik melemah (dead-cat bounce)."
    ),
]

MIN_CF = 0.25
MIN_MARGIN = 0.05

# Aturan yang murni bertumpu pada teks berita (diredam saat jumlah berita harian minim, n <= 2)
PURE_NEWS_RULES = frozenset({'R01', 'R02', 'R03', 'R04', 'R05', 'R06', 'R07', 'R08', 'R09', 'R10', 'R13'})
LOW_NEWS_CF_SCALE = 0.60
