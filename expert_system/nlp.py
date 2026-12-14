"""
Modul NLP Sistem Pakar Saham Indonesia (Bilingual FiGAS: Bahasa Indonesia & Inggris)
Dilengkapi mekanisme:
1. Analisis Sentimen Berbasis Aspek (7 Aspek Pasar Modal Indonesia & Makroekonomi)
2. Penanganan Negasi, Penguat (Intensifiers), Pelemah (Dampeners), dan Pembalikan Polaritas Arah (Directional Flip)
3. Perbandingan Headline vs Isi Berita (Sensationalism / Clickbait Discount & Content Verification)

Referensi Akademik:
- [1] Barbaglia, Consoli, & Manzan (2023) - Forecasting with Economic News
- [3] Consoli, Barbaglia, & Manzan (2022) - Fine-grained, aspect-based sentiment analysis (FiGAS)
- [4] Bi (2022) - Stock Market Prediction Based on Financial News Text Mining
- [7] Du, Xing, Mao, & Cambria (2024) - Financial Sentiment Analysis: Techniques and Applications
"""

import re
import math
from typing import Dict, List, Tuple, Optional, Any
import numpy as np

# =====================================================================
# 1. KAMUS SENTIMEN KEUANGAN BILINGUAL (BAHASA INDONESIA + INGGRIS)
# =====================================================================
LEXICON: Dict[str, float] = {
    # --- BAHASA INDONESIA: POSITIF ---
    'menguat': 0.55, 'penguatan': 0.50, 'melonjak': 0.75, 'lonjakan': 0.65,
    'melesat': 0.80, 'meroket': 0.85, 'terbang': 0.70, 'naik': 0.45,
    'kenaikan': 0.40, 'tumbuh': 0.55, 'pertumbuhan': 0.50, 'meningkat': 0.50,
    'peningkatan': 0.45, 'laba': 0.55, 'untung': 0.55, 'keuntungan': 0.55,
    'cuan': 0.60, 'dividen': 0.55, 'surplus': 0.55, 'ekspansi': 0.55,
    'optimis': 0.60, 'optimisme': 0.60, 'optimistis': 0.60, 'positif': 0.45,
    'hijau': 0.45, 'cerah': 0.45, 'bergairah': 0.55, 'sumringah': 0.55,
    'kokoh': 0.50, 'solid': 0.55, 'kuat': 0.50, 'tangguh': 0.55,
    'pulih': 0.55, 'pemulihan': 0.55, 'bangkit': 0.55, 'rekor': 0.60,
    'tertinggi': 0.50, 'borong': 0.65, 'diborong': 0.65, 'akumulasi': 0.55,
    'apresiasi': 0.50, 'stimulus': 0.55, 'insentif': 0.50, 'pelonggaran': 0.50,
    'efisiensi': 0.45, 'stabil': 0.35, 'terkendali': 0.40, 'kondusif': 0.45,
    'prospek': 0.35, 'peluang': 0.40, 'unggulan': 0.45, 'primadona': 0.55,
    'menarik': 0.40, 'rekomendasibeli': 0.65, 'netbuy': 0.65, 'inflow': 0.55,
    'zonahijau': 0.55, 'bertumbuh': 0.50, 'terjaga': 0.35, 'undervalued': 0.45,
    'menggeliat': 0.45, 'menghijau': 0.50, 'melesatnya': 0.75, 'mengungguli': 0.50,
    'inflows': 0.55, 'dovish': 0.50, 'ratecut': 0.65, 'oversubscribed': 0.60,
    'buyback': 0.55, 'melampaui': 0.55, 'moncer': 0.65, 'kinclong': 0.60,
    'mendorong': 0.45, 'dorong': 0.45, 'didukung': 0.40, 'dukung': 0.40,
    'rebound': 0.60, 'melejit': 0.75, 'melambung': 0.70, 'ngebut': 0.65,
    'terkerek': 0.50, 'terdongkrak': 0.55, 'terangkat': 0.50, 'terdorong': 0.45,
    'serok': 0.55, 'diserok': 0.55, 'prospektif': 0.50, 'meledak': 0.65,
    'pangkas': -0.25, 'memangkas': -0.25, 'dipangkas': -0.25,
    'turunkan': -0.35, 'menurunkan': -0.35, 'diturunkan': -0.35,
    'naikkan': 0.35, 'menaikkan': 0.35, 'dinaikkan': 0.35,

    # --- BAHASA INDONESIA: NEGATIF ---
    'melemah': -0.55, 'pelemahan': -0.50, 'anjlok': -0.80, 'ambruk': -0.85,
    'rontok': -0.80, 'tumbang': -0.75, 'terjun': -0.80, 'terperosok': -0.75,
    'ambles': -0.75, 'jeblok': -0.75, 'nyungsep': -0.75, 'longsor': -0.75,
    'terpuruk': -0.70, 'tergerus': -0.55, 'terpukul': -0.60, 'terseret': -0.55,
    'tergelincir': -0.50, 'terpangkas': -0.50, 'terkontraksi': -0.60, 'kontraksi': -0.55,
    'terbebani': -0.50, 'terhambat': -0.45, 'merugi': -0.70, 'goyah': -0.55,
    'rentan': -0.45, 'kiamat': -0.80, 'hancur': -0.80, 'ngeri': -0.65,
    'menyedihkan': -0.60, 'dibuang': -0.55, 'tradinghalt': -0.85, 'terjunbebas': -0.85,
    'merosot': -0.65, 'turun': -0.45, 'penurunan': -0.45, 'terkoreksi': -0.50,
    'koreksi': -0.45, 'tertekan': -0.55, 'tekanan': -0.45, 'loyo': -0.55,
    'lesu': -0.55, 'melambat': -0.55, 'perlambatan': -0.55, 'menyusut': -0.55,
    'rugi': -0.70, 'kerugian': -0.70, 'boncos': -0.75, 'defisit': -0.55,
    'utang': -0.35, 'beban': -0.40, 'bengkak': -0.50, 'membengkak': -0.55,
    'macet': -0.65, 'gagalbayar': -0.85, 'pailit': -0.85, 'bangkrut': -0.85,
    'krisis': -0.80, 'resesi': -0.80, 'panik': -0.85, 'kepanikan': -0.80,
    'takut': -0.55, 'kekhawatiran': -0.50, 'khawatir': -0.50, 'waswas': -0.45,
    'cemas': -0.50, 'risiko': -0.35, 'ancaman': -0.55, 'terancam': -0.55,
    'gejolak': -0.55, 'bergejolak': -0.55, 'ketidakpastian': -0.50, 'merah': -0.45,
    'kebakaran': -0.75, 'berdarah': -0.80, 'suram': -0.65, 'pesimis': -0.60,
    'negatif': -0.45, 'buruk': -0.55, 'memburuk': -0.65, 'terendah': -0.55,
    'depresiasi': -0.55, 'netsell': -0.65, 'outflow': -0.60, 'outflows': -0.60,
    'kabur': -0.60, 'hengkang': -0.60, 'lepas': -0.35, 'obral': -0.50,
    'phk': -0.65, 'pengangguran': -0.55, 'sanksi': -0.60, 'denda': -0.50,
    'korupsi': -0.75, 'skandal': -0.75, 'mundur': -0.55, 'resign': -0.55,
    'tersangka': -0.75, 'diperiksa': -0.45, 'dirombak': -0.35, 'auditkhusus': -0.50,
    'pencabutanizin': -0.80, 'pengetatan': -0.45, 'hawkish': -0.50,
    'ratehike': -0.60, 'inflasi': -0.35, 'mahal': -0.35, 'konflik': -0.55,
    'perang': -0.65, 'tarif': -0.30, 'suspend': -0.70, 'suspensi': -0.70,
    'zonamerah': -0.55, 'rekomendasijual': -0.60, 'cutloss': -0.55, 'overvalued': -0.45,
    'melorot': -0.60, 'memerah': -0.50, 'menggerus': -0.50, 'terkikis': -0.45,

    # --- ENGLISH (REUTERS & GLOBAL): POSITIVE ---
    'rally': 0.65, 'rallies': 0.65, 'rallied': 0.65, 'surge': 0.70, 'surges': 0.70,
    'surged': 0.70, 'soar': 0.80, 'soars': 0.80, 'soared': 0.80, 'jump': 0.55,
    'jumps': 0.55, 'jumped': 0.55, 'gain': 0.50, 'gains': 0.50, 'gained': 0.50,
    'rise': 0.40, 'rises': 0.40, 'rose': 0.40, 'rising': 0.40, 'climb': 0.50,
    'climbs': 0.50, 'climbed': 0.50, 'higher': 0.40, 'up': 0.20, 'advance': 0.45,
    'advances': 0.45, 'record': 0.55, 'boom': 0.70, 'booming': 0.70, 'strong': 0.50,
    'stronger': 0.60, 'strength': 0.50, 'robust': 0.60, 'upbeat': 0.60,
    'optimism': 0.60, 'optimistic': 0.60, 'bullish': 0.70, 'bull': 0.50,
    'recovery': 0.60, 'recover': 0.55, 'recovers': 0.55, 'rebound': 0.60,
    'rebounds': 0.60, 'growth': 0.50, 'expansion': 0.50, 'expand': 0.45,
    'profit': 0.55, 'profits': 0.55, 'beat': 0.50, 'beats': 0.50, 'upgrade': 0.55,
    'upgrades': 0.55, 'upgraded': 0.55, 'confidence': 0.45, 'improve': 0.50,
    'improves': 0.50, 'improved': 0.50, 'improving': 0.50, 'easing': 0.45,
    'positive': 0.45, 'resilient': 0.55, 'resilience': 0.55, 'boost': 0.55,
    'boosts': 0.55, 'boosted': 0.55, 'outperform': 0.55, 'relief': 0.50,
    'lift': 0.45, 'lifts': 0.45, 'steady': 0.25, 'stable': 0.35, 'stabilize': 0.45,
    'stabilizes': 0.45, 'upside': 0.50, 'breakout': 0.55, 'healthy': 0.50,
    'cheer': 0.45, 'cheers': 0.45, 'jobgain': 0.55, 'bullmarket': 0.70,

    # --- ENGLISH (REUTERS & GLOBAL): NEGATIVE ---
    'plunge': -0.80, 'plunges': -0.80, 'plunged': -0.80, 'crash': -0.90,
    'crashes': -0.90, 'crashed': -0.90, 'collapse': -0.90, 'collapses': -0.90,
    'tumble': -0.70, 'tumbles': -0.70, 'tumbled': -0.70, 'slump': -0.70,
    'slumps': -0.70, 'sink': -0.60, 'sinks': -0.60, 'sank': -0.60,
    'drop': -0.50, 'drops': -0.50, 'dropped': -0.50, 'fall': -0.50,
    'falls': -0.50, 'fell': -0.50, 'falling': -0.50, 'decline': -0.50,
    'declines': -0.50, 'declined': -0.50, 'lower': -0.40, 'down': -0.25,
    'loss': -0.55, 'losses': -0.55, 'lose': -0.50, 'loses': -0.50, 'lost': -0.50,
    'slide': -0.50, 'slides': -0.50, 'slid': -0.50, 'sell-off': -0.70,
    'selloff': -0.70, 'selling': -0.35, 'weak': -0.50, 'weaker': -0.60,
    'weakness': -0.50, 'weakens': -0.55, 'weakened': -0.55, 'fear': -0.60,
    'fears': -0.60, 'worry': -0.50, 'worries': -0.50, 'worried': -0.50,
    'concern': -0.45, 'concerns': -0.45, 'panic': -0.90, 'crisis': -0.80,
    'recession': -0.80, 'bear': -0.50, 'bearish': -0.70, 'pessimism': -0.60,
    'slowdown': -0.60, 'slowing': -0.50, 'contraction': -0.60, 'shrink': -0.55,
    'shrinks': -0.55, 'downgrade': -0.55, 'downgrades': -0.55, 'downgraded': -0.55,
    'miss': -0.45, 'misses': -0.45, 'risk': -0.35, 'risks': -0.35,
    'volatile': -0.40, 'volatility': -0.35, 'turmoil': -0.70, 'default': -0.75,
    'defaults': -0.75, 'bankruptcy': -0.85, 'layoffs': -0.60, 'layoff': -0.60,
    'fraud': -0.75, 'warning': -0.50, 'warns': -0.50, 'threat': -0.50,
    'threatens': -0.50, 'uncertainty': -0.50, 'negative': -0.45, 'bubble': -0.50,
    'correction': -0.50, 'downside': -0.50, 'pressure': -0.35, 'shock': -0.60,
    'dismal': -0.70, 'grim': -0.65, 'worst': -0.80, 'worse': -0.60,
    'hike': -0.25, 'hikes': -0.25, 'rout': -0.80, 'wipeout': -0.80,
    'tank': -0.70, 'tanks': -0.70, 'deteriorate': -0.60, 'sluggish': -0.45,
    'jitters': -0.45, 'fail': -0.60, 'failure': -0.70, 'bearmarket': -0.70,
    'npa': -0.50, 'npl': -0.50, 'deficit': -0.45, 'dip': -0.40, 'dips': -0.40,
    'slip': -0.40, 'slips': -0.40, 'slipped': -0.40, 'softens': -0.40,
}

# Frasa multi-kata yang dinormalisasi menjadi satu token sebelum skoring
PHRASES: Dict[str, str] = {
    # Bahasa Indonesia
    'pangkas suku bunga': 'ratecut',
    'memangkas suku bunga': 'ratecut',
    'penurunan suku bunga': 'ratecut',
    'suku bunga turun': 'ratecut',
    'bi rate turun': 'ratecut',
    'turunkan suku bunga': 'ratecut',
    'menurunkan suku bunga': 'ratecut',
    'kenaikan suku bunga': 'ratehike',
    'menaikkan suku bunga': 'ratehike',
    'naikkan suku bunga': 'ratehike',
    'suku bunga acuan naik': 'ratehike',
    'suku bunga acuan turun': 'ratecut',
    'suku bunga naik': 'ratehike',
    'bi rate naik': 'ratehike',
    'suku bunga acuan': 'sukubunga',
    'suku bunga': 'sukubunga',
    'bi rate': 'birate',
    'beli bersih': 'netbuy',
    'net buy': 'netbuy',
    'foreign net buy': 'netbuy',
    'net foreign buy': 'netbuy',
    'asing borong': 'netbuy',
    'diborong asing': 'netbuy',
    'jual bersih': 'netsell',
    'net sell': 'netsell',
    'foreign net sell': 'netsell',
    'net foreign sell': 'netsell',
    'asing lepas': 'netsell',
    'dilepas asing': 'netsell',
    'dibuang asing': 'netsell',
    'asing jual': 'netsell',
    'asing keluar': 'outflow',
    'dana asing keluar': 'outflow',
    'modal keluar': 'outflow',
    'capital outflow': 'outflow',
    'asing masuk': 'inflow',
    'dana asing masuk': 'inflow',
    'modal masuk': 'inflow',
    'capital inflow': 'inflow',
    'trading halt': 'tradinghalt',
    'terjun bebas': 'terjunbebas',
    'gagal bayar': 'gagalbayar',
    'kredit macet': 'npl',
    'rasio kredit macet': 'npl',
    'non performing loan': 'npl',
    'mengundurkan diri': 'mundur',
    'audit khusus': 'auditkhusus',
    'pencabutan izin': 'pencabutanizin',
    'rekomendasi beli': 'rekomendasibeli',
    'rekomendasi jual': 'rekomendasijual',
    'zona hijau': 'zonahijau',
    'zona merah': 'zonamerah',
    'ditutup menguat': 'menguat',
    'ditutup melemah': 'melemah',
    'ditutup naik': 'naik',
    'ditutup turun': 'turun',
    'ditutup hijau': 'zonahijau',
    'ditutup merah': 'zonamerah',
    'cut loss': 'cutloss',
    'stop loss': 'cutloss',
    'window dressing': 'rally',
    'ambil untung': 'koreksi',
    'profit taking': 'koreksi',
    'bank indonesia': 'bi',
    'bursa efek indonesia': 'bei',
    'batu bara': 'batubara',
    'daya beli': 'dayabeli',
    'tenaga kerja': 'tenagakerja',
    'nilai tukar': 'kurs',
    # English (Reuters / Yahoo Finance)
    'rate cut': 'ratecut', 'rate cuts': 'ratecut', 'cuts rates': 'ratecut',
    'cut rates': 'ratecut', 'lower rates': 'ratecut', 'lowers rates': 'ratecut',
    'cuts policy rate': 'ratecut', 'cuts benchmark rate': 'ratecut',
    'rate hike': 'ratehike', 'rate hikes': 'ratehike', 'raises rates': 'ratehike',
    'raise rates': 'ratehike', 'higher rates': 'ratehike', 'hikes rates': 'ratehike',
    'raised its policy rates': 'ratehike', 'raises policy rate': 'ratehike',
    'bear market': 'bearmarket', 'bull market': 'bullmarket', 'sell off': 'sell-off',
    'all-time high': 'record', 'all time high': 'record', 'record high': 'record',
    'job cuts': 'layoffs', 'job losses': 'layoffs', 'jobs added': 'jobgain',
    'beats expectations': 'beat', 'misses expectations': 'miss',
    'better than expected': 'beat', 'worse than expected': 'miss',
}

# Kata Penguat (Intensifiers), Pelemah (Dampeners), dan Negasi Bilingual
INTENSIFIERS: Dict[str, float] = {
    # Indonesia
    'sangat': 1.35, 'tajam': 1.45, 'drastis': 1.50, 'hebat': 1.45,
    'masif': 1.45, 'signifikan': 1.35, 'ekstrem': 1.50, 'parah': 1.45,
    'dalam': 1.30, 'tinggi': 1.25, 'besar': 1.25, 'kuat': 1.25,
    # English
    'sharply': 1.50, 'sharp': 1.40, 'steeply': 1.50, 'deeply': 1.40,
    'massive': 1.50, 'biggest': 1.40, 'huge': 1.40, 'more': 1.20,
    'very': 1.30, 'extremely': 1.50, 'rapid': 1.40, 'severe': 1.40,
}

DAMPENERS: Dict[str, float] = {
    # Indonesia
    'tipis': 0.55, 'sedikit': 0.60, 'terbatas': 0.60, 'wajar': 0.55,
    'moderat': 0.65, 'ringan': 0.60, 'sementara': 0.65, 'relatif': 0.70,
    # English
    'slightly': 0.60, 'modestly': 0.60, 'little': 0.60, 'mildly': 0.60,
    'marginally': 0.50, 'slight': 0.60, 'small': 0.70, 'edge': 0.65, 'edges': 0.65,
}

NEGATIONS = {
    # Indonesia
    'tidak', 'tak', 'bukan', 'belum', 'tanpa', 'batal', 'jangan',
    'hindari', 'terhindar', 'menepis', 'bantah', 'membantah',
    # English
    'not', 'no', 'never', 'without', "n't", 'nor', 'neither',
    'avoid', 'avoids', 'averts', 'avert',
}

# Kata hiperbolis khas clickbait media lokal (penanda sensasionalisme di Headline)
SENSATIONAL_WORDS = {
    'kebakaran', 'berdarah', 'ambruk', 'rontok', 'panik', 'kiamat', 'meledak',
    'meroket', 'terbang', 'hancur', 'menggila', 'geger', 'ngeri', 'boncos',
    'tumbang', 'crash', 'panic', 'wipeout', 'rout', 'collapse', 'soar',
}

# =====================================================================
# 2. 7 ASPEK EKONOMI & PASAR MODAL INDONESIA (Tokens of Interest - FiGAS)
# =====================================================================
ASPECTS: Dict[str, List[str]] = {
    'monetary': [
        'bi', 'sukubunga', 'birate', 'suku', 'bunga', 'ratecut', 'ratehike', 'moneter', 'likuiditas',
        'gwm', 'hawkish', 'dovish', 'fed', 'federal', 'powell', 'rates', 'rate',
        'fomc', 'easing', 'tightening', 'central', 'policy', 'acuan', 'bps'
    ],
    'rupiah_fx': [
        'rupiah', 'kurs', 'idr', 'dolar', 'dollar', 'usd', 'valas', 'asing',
        'netbuy', 'netsell', 'inflow', 'inflows', 'outflow', 'outflows',
        'foreign', 'fii', 'currency', 'yield', 'imbal', 'sbn', 'obligasi'
    ],
    'financial': [
        'bank', 'perbankan', 'kredit', 'laba', 'dividen', 'npl', 'ojk',
        'kinerja', 'kuartal', 'pendapatan', 'ekuitas', 'aset', 'dana', 'dpk',
        'bbca', 'bca', 'bbri', 'bri', 'bmri', 'mandiri', 'bbni', 'bni',
        'banks', 'banking', 'lender', 'lending', 'profit', 'profits', 'earnings', 'loans'
    ],
    'inflation': [
        'inflasi', 'harga', 'dayabeli', 'konsumsi', 'pangan', 'ihk', 'bbm',
        'tarif', 'ppn', 'subsidi', 'biaya', 'inflation', 'prices', 'cpi', 'ppi', 'costs'
    ],
    'commodity_sector': [
        'batubara', 'nikel', 'sawit', 'cpo', 'minyak', 'emas', 'tambang',
        'energi', 'manufaktur', 'otomotif', 'industri', 'pabrik', 'ekspor',
        'impor', 'komoditas', 'adro', 'adaro', 'antm', 'antam', 'asii', 'astra',
        'tlkm', 'telkom', 'goto', 'unvr', 'icbp', 'coal', 'nickel', 'oil',
        'gold', 'mining', 'manufacturing', 'factory', 'output', 'exports'
    ],
    'economy': [
        'ekonomi', 'makro', 'pdb', 'gdp', 'pertumbuhan', 'apbn', 'fiskal',
        'pajak', 'investasi', 'tenagakerja', 'phk', 'pengangguran', 'resesi',
        'defisit', 'surplus', 'economy', 'economic', 'growth', 'fiscal',
        'budget', 'unemployment', 'jobs', 'layoffs', 'recession'
    ],
    'market': [
        'ihsg', 'bursa', 'bei', 'idx', 'saham', 'lq45', 'indeks', 'pasar',
        'emiten', 'investor', 'perdagangan', 'sesi', 'kapitalisasi',
        'stocks', 'stock', 'market', 'markets', 'shares', 'index', 'equities', 'jakarta'
    ],
}

ASPECT_LABELS_ID: Dict[str, str] = {
    'monetary': 'Moneter & Suku Bunga (BI/Fed)',
    'rupiah_fx': 'Rupiah & Arus Modal Asing',
    'financial': 'Fundamental Perbankan & Laba Emiten',
    'inflation': 'Inflasi & Daya Beli',
    'commodity_sector': 'Sektor Riil, Komoditas & Industri',
    'economy': 'Makroekonomi & Fiskal',
    'market': 'Sentimen Bursa & IHSG',
}

TOI2ASPECT: Dict[str, str] = {w: a for a, ws in ASPECTS.items() for w in ws}
WINDOW = 5

# Kata arah yang membalikkan polaritas jika berdekatan dengan FLIP_TOI (misal "inflasi turun" -> positif)
DIRECTION = {
    # Indonesia
    'naik', 'kenaikan', 'melonjak', 'lonjakan', 'meningkat', 'peningkatan',
    'tinggi', 'bengkak', 'membengkak', 'naikkan', 'menaikkan', 'dinaikkan',
    'turun', 'penurunan', 'merosot', 'menyusut', 'melandai', 'rendah',
    'anjlok', 'terkendali', 'susut', 'pangkas', 'memangkas', 'dipangkas',
    'turunkan', 'menurunkan', 'diturunkan',
    # English
    'rise', 'rises', 'rose', 'rising', 'fall', 'falls', 'fell', 'falling',
    'drop', 'drops', 'dropped', 'decline', 'declines', 'declined', 'higher',
    'lower', 'jump', 'jumps', 'jumped', 'surge', 'surges', 'surged', 'climb',
    'climbs', 'climbed', 'plunge', 'plunges', 'slide', 'slides', 'sink', 'sinks',
    'ease', 'eases', 'eased', 'cool', 'cools', 'cooled', 'cut', 'cuts', 'hike', 'hikes',
}

# Konsep negatif bila naik, dan positif bila turun/melandai
FLIP_TOI = {
    'inflasi', 'pengangguran', 'phk', 'npl', 'utang', 'defisit', 'beban', 'biaya',
    'sukubunga', 'birate', 'bunga', 'rate', 'rates', 'tarif',
    'unemployment', 'jobless', 'inflation', 'cpi', 'ppi', 'prices', 'costs',
    'layoffs', 'layoff', 'claims', 'npa', 'deficit',
}

# Kata arah turun spesifik (apabila bertemu FLIP_TOI yang punya skor negatif bawaan, arahnya menjadi positif)
DOWN_WORDS = {
    'turun', 'penurunan', 'merosot', 'menyusut', 'melandai', 'rendah', 'terkendali', 'susut',
    'pangkas', 'memangkas', 'dipangkas', 'turunkan', 'menurunkan', 'diturunkan',
    'fall', 'falls', 'fell', 'falling', 'drop', 'drops', 'dropped', 'decline',
    'declines', 'declined', 'lower', 'ease', 'eases', 'eased', 'cool', 'cools', 'cooled',
    'cut', 'cuts',
}


_PHRASE_PATTERNS: List[Tuple[str, re.Pattern, str]] = [
    (k, re.compile(rf"\b{re.escape(k)}\b"), v)
    for k, v in sorted(PHRASES.items(), key=lambda kv: -len(kv[0]))
]
_TOKEN_RE = re.compile(r"s&p|[a-z]+(?:-[a-z]+)?(?:'t)?")
_DATELINE_RE = re.compile(
    r"^(?:[a-z0-9.\-]+\.co\.id|[a-z0-9.\-]+\.com|jakarta|surabaya|bandung|medan)\s*(?:\([^)]+\))?\s*[-–,:]\s*",
    re.IGNORECASE,
)
_BOILERPLATE_RE = re.compile(
    r"(?:baca juga|simak juga|lihat juga|artikel ini telah tayang|saksikan video|pilihan redaksi|halaman selanjutnya|disclaimer|editor\s*:|reporter\s*:|penulis\s*:|sumber\s*:).*$",
    re.IGNORECASE | re.DOTALL,
)


def _clean_article_body(text: str) -> str:
    """Membersihkan dateline media di awal dan boilerplate redaksi di akhir isi berita."""
    if not text:
        return ""
    cleaned = _DATELINE_RE.sub("", str(text).strip())
    cleaned = _BOILERPLATE_RE.sub("", cleaned).strip()
    return cleaned if len(cleaned) > 20 else str(text).strip()


def preprocess(text: str) -> List[str]:
    """Normalisasi teks, penggantian frasa multi-kata dengan batas kata, dan tokenisasi."""
    if not text:
        return []
    t = str(text).lower().replace("’", "'").replace("–", "-")
    for k, pat, v in _PHRASE_PATTERNS:
        if k in t:
            t = pat.sub(v, t)
    raw_tokens = _TOKEN_RE.findall(t)
    # Normalisasi sufiks posesif/nominal Bahasa Indonesia '-nya' (misal: melemahnya -> melemah)
    norm_tokens: List[str] = []
    for tok in raw_tokens:
        if tok not in LEXICON and tok not in TOI2ASPECT and len(tok) > 5 and tok.endswith("nya"):
            stem = tok[:-3]
            if stem in LEXICON or stem in TOI2ASPECT or stem in DIRECTION:
                norm_tokens.append(stem)
                continue
        norm_tokens.append(tok)
    return norm_tokens


_CLAUSE_SPLIT_RE = re.compile(
    r"[.,;!?:\n]+|\b(?:namun|tetapi|tapi|justru|melainkan|padahal|sedangkan|sebaliknya|akan tetapi|however|but|yet|although|despite)\b",
    re.IGNORECASE,
)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_QUESTION_START_RE = re.compile(
    r"^(?:apakah|akankah|benarkah|mungkinkah|bisakah|benarkah|mengapa|kenapa)\b",
    re.IGNORECASE,
)
_KNOWN_ISSUER_GROUPS: Dict[str, List[str]] = {
    "BBCA": ["bbca", "bca", "bank central asia"],
    "BBRI": ["bbri", "bri", "bank rakyat indonesia"],
    "BMRI": ["bmri", "mandiri", "bank mandiri"],
    "BBNI": ["bbni", "bni", "bank negara indonesia"],
    "TLKM": ["tlkm", "telkom", "telkomsel"],
    "ASII": ["asii", "astra", "astra international"],
    "ADRO": ["adro", "adaro", "alamtri"],
    "ANTM": ["antm", "antam", "aneka tambang"],
    "PTBA": ["ptba", "bukit asam"],
    "ICBP": ["icbp", "indofood cbp"],
    "INDF": ["indofood", "indf"],
    "PGAS": ["pgas", "perusahaan gas"],
    "GOTO": ["goto", "gojek", "tokopedia"],
    "UNVR": ["unvr", "unilever"],
    "BRIS": ["bris", "bsi", "bank syariah indonesia"],
}


def _word_score(tokens: List[str], i: int, neg_window: int = 8) -> float:
    """Hitung skor token ke-i dalam 1 klausa dengan penguat, pelemah, dan negasi hingga 8 kata sebelum token."""
    s = LEXICON.get(tokens[i], 0.0)
    if s == 0.0:
        return 0.0
    for j in range(max(0, i - 2), min(len(tokens), i + 2)):
        if j == i:
            continue
        w = tokens[j]
        if w in INTENSIFIERS:
            s *= INTENSIFIERS[w]
        elif w in DAMPENERS:
            s *= DAMPENERS[w]
    neg_start = max(0, i - neg_window)
    if any(tokens[j] in NEGATIONS or tokens[j].endswith("n't") for j in range(neg_start, i)):
        s *= -0.8
    return max(-1.0, min(1.0, s))


def _sentence_target_weight(sentence: str, target_keywords: Optional[List[str]]) -> float:
    """Memberi bobot lebih tinggi pada kalimat yang menyebut saham target, serta meredam kalimat tanya/pesaing."""
    s = (sentence or "").strip()
    if not s:
        return 1.0
    w = 1.0
    if s.endswith("?") or _QUESTION_START_RE.search(s):
        w *= 0.25

    if not target_keywords:
        return w

    low = s.lower()
    tgt_kws = [k.lower() for k in target_keywords if k and len(k.strip()) >= 2]
    has_target = any(re.search(rf"\b{re.escape(k)}\b", low) for k in tgt_kws)
    if has_target:
        return min(1.45, w * 1.35)

    # Cek apakah kalimat membahas emiten pesaing tanpa menyebut saham target
    tgt_set = set(tgt_kws)
    for aliases in _KNOWN_ISSUER_GROUPS.values():
        if any(a in tgt_set for a in aliases):
            continue
        if any(re.search(rf"\b{re.escape(a)}\b", low) for a in aliases):
            return w * 0.30
    return w


def _tokenize_clause_aware(
    text: str,
    target_keywords: Optional[List[str]] = None,
) -> Tuple[List[str], List[float], List[float], List[bool]]:
    """
    Tokenisasi per kalimat & klausa agar:
    1. Negasi dapat menjangkau hingga 6 kata ke belakang selama masih dalam 1 klausa (tidak menyeberangi koma/titik/'namun').
    2. Kalimat tanya & kalimat tentang emiten lain diredam bobotnya.
    """
    all_toks: List[str] = []
    all_raw: List[float] = []
    all_scores: List[float] = []
    all_flipped: List[bool] = []

    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(str(text or "")) if s.strip()]
    if not sentences:
        return all_toks, all_raw, all_scores, all_flipped

    for sent in sentences:
        sent_w = _sentence_target_weight(sent, target_keywords)
        clauses = [c.strip() for c in _CLAUSE_SPLIT_RE.split(sent) if c.strip()]
        if not clauses:
            clauses = [sent]
        for clause in clauses:
            ctok = preprocess(clause)
            if not ctok:
                continue
            craw = [LEXICON.get(w, 0.0) for w in ctok]
            csc = [_word_score(ctok, i, neg_window=8) for i in range(len(ctok))]
            cflip = [False] * len(ctok)

            # Pembalikan polaritas kata arah di sekitar FLIP_TOI dalam klausa yang sama
            for i, w in enumerate(ctok):
                if w in DIRECTION:
                    cands = [
                        (abs(j - i), j, ctok[j])
                        for j in range(max(0, i - WINDOW), min(len(ctok), i + WINDOW + 1))
                        if j != i and ctok[j] in TOI2ASPECT
                    ]
                    if cands:
                        dist, near_idx, near = min(cands, key=lambda c: (c[0], c[2] not in FLIP_TOI))
                        if near in FLIP_TOI and not any(c[0] == dist and c[2] not in FLIP_TOI for c in cands):
                            csc[i] = -csc[i] if csc[i] != 0 else (0.45 if w in DOWN_WORDS else -0.45)
                            cflip[i] = True
                            if w in DOWN_WORDS and csc[near_idx] < 0:
                                csc[near_idx] = abs(csc[near_idx]) * 0.5
                                cflip[near_idx] = True

            if sent_w != 1.0:
                csc = [sc * sent_w for sc in csc]

            all_toks.extend(ctok)
            all_raw.extend(craw)
            all_scores.extend(csc)
            all_flipped.extend(cflip)

    return all_toks, all_raw, all_scores, all_flipped


def headline_sentiment(
    text: str,
    is_body: bool = False,
    target_keywords: Optional[List[str]] = None,
) -> Tuple[float, Dict[str, float]]:
    """
    Menghitung (skor_sentimen_keseluruhan, {aspek: skor_aspek}) pada teks (Headline maupun Body).
    Mendukung jendela negasi per klausa (hingga 6 kata) serta pembobotan kalimat fokus target.
    """
    tok, _, scores, _ = _tokenize_clause_aware(text, target_keywords=target_keywords)
    if not tok:
        return 0.0, {}

    # Normalisasi sublinear untuk teks panjang agar isi berita tidak mengalami saturasi skala dibanding headline
    active_count = sum(1 for sc in scores if abs(sc) > 1e-6)
    if (is_body or len(tok) > 25) and active_count > 3:
        denom = max(1.0, math.sqrt(max(active_count * 2.2, 16)) * ((active_count / 3.0) ** 0.25))
    else:
        denom = max(1.0, math.sqrt(max(active_count * 2.2, min(len(tok), 16))))
    overall = float(np.clip(sum(scores) / denom, -1.0, 1.0))

    asp: Dict[str, List[float]] = {}
    for i, w in enumerate(tok):
        a = TOI2ASPECT.get(w)
        if a is None:
            continue
        lo, hi = max(0, i - WINDOW), min(len(tok), i + WINDOW + 1)
        self_score = scores[i] * 0.75
        neighbor_score = sum(scores[j] / (1 + abs(j - i)) for j in range(lo, hi) if j != i)
        asp.setdefault(a, []).append(self_score + neighbor_score)

    asp_final = {a: float(np.clip(np.mean(v) * 1.4, -1.0, 1.0)) for a, v in asp.items() if abs(np.mean(v)) > 1e-4}
    return overall, asp_final


def analyze_headline_detail(text: str) -> Dict[str, Any]:
    """Mengembalikan rincian token demi token untuk visualisasi inspeksi FiGAS di UI."""
    tok, raw_scores, adj_scores, flipped_flags = _tokenize_clause_aware(text)
    overall, asp = headline_sentiment(text)

    tokens_detail = []
    for i, w in enumerate(tok):
        tokens_detail.append({
            "token": w,
            "raw_score": round(raw_scores[i], 3),
            "adjusted_score": round(adj_scores[i], 3),
            "aspect": TOI2ASPECT.get(w),
            "is_toi": w in TOI2ASPECT,
            "is_intensifier": w in INTENSIFIERS,
            "is_dampener": w in DAMPENERS,
            "is_negation": w in NEGATIONS or w.endswith("n't"),
            "is_flipped": flipped_flags[i],
            "is_sensational": w in SENSATIONAL_WORDS,
        })

    return {
        "text": text,
        "overall_score": round(overall, 4),
        "aspect_scores": {k: round(v, 4) for k, v in asp.items()},
        "tokens": tokens_detail,
    }


def extract_key_evidence_sentence(body: str, headline: str = "") -> str:
    """
    Mengekstrak 1 kalimat paling padat fakta/sentimen dari isi berita (Body)
    tanpa terpotong di singkatan seperti 'Tbk.' atau 'PT.'.
    """
    if not body or not body.strip():
        return ""
    # Lindungi singkatan umum Indonesia sebelum memecah kalimat berdasarkan tanda baca akhir
    safe = re.sub(r"\b(PT|Tbk|Persero|No|Rp|Dr|H|Ir|Prof|Mr|Mrs)\.", r"\1<DOT>", body.strip(), flags=re.IGNORECASE)
    raw_sents = [s.replace("<DOT>", ".").strip() for s in re.split(r'(?<=[.!?])\s+|\n+', safe)]
    sentences = [s for s in raw_sents if len(s) >= 45 and len(s.split()) >= 7]
    if not sentences:
        sentences = [s for s in raw_sents if len(s) > 25]
    if not sentences:
        return body.strip()[:240]

    best_sent = sentences[0]
    best_weight = -1.0
    for s in sentences[:15]:
        toks = preprocess(s)
        toi_hits = sum(1 for w in toks if w in TOI2ASPECT)
        lex_hits = sum(abs(LEXICON.get(w, 0.0)) for w in toks)
        has_numbers = 1.25 if re.search(r'\d+(?:[.,]\d+)?%|\brp\s*\d+|\b\d+\s*(?:triliun|miliar|bps|poin|persen)\b', s.lower()) else 1.0
        weight = (toi_hits * 0.8 + lex_hits) * has_numbers
        if weight > best_weight:
            best_weight = weight
            best_sent = s
    if len(best_sent) <= 220:
        return best_sent
    cut = best_sent[:220].rsplit(" ", 1)[0].rstrip(",;:")
    return cut + "..."


def analyze_article_headline_vs_body(
    headline: str,
    body: str = "",
    source: str = "Media Finansial",
    url: str = "",
    published_at: str = "",
    scope: str = "MACRO_IHSG",
    target_keywords: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    INOVASI INTI: Membandingkan Skor Headline vs Skor Isi Berita (Body).
    Menghitung:
    - head_score: sentimen judul berita
    - body_score: sentimen isi berita lengkap
    - discrepancy: |head_score - body_score|
    - verification_status:
        1. 'CLICKBAIT_EXAGGERATED' -> Headline hiperbolis/lebay tetapi isi berita jauh lebih tenang/netral.
           Bobot headline didiskon menjadi 20%, isi berita 80%.
        2. 'DIVERGENT_CONTENT'     -> Headline dan isi berita berlawanan arah (misal judul optimis tapi isi memuat risiko utang/rugi).
           Bobot isi berita diprioritaskan 85%, headline 15%.
        3. 'CONFIRMED_CONSISTENT'  -> Headline dan isi berita searah & saling menguatkan dengan bukti fakta.
           Kombinasi 35% headline + 65% isi berita.
        4. 'HEADLINE_ONLY'         -> Jika hanya judul yang tersedia.
    """
    h_score, h_asp = headline_sentiment(headline, target_keywords=target_keywords)
    h_toks = preprocess(headline)
    sensational_hits = [w for w in h_toks if w in SENSATIONAL_WORDS]

    has_body = bool(body and len(body.strip()) > 30 and body.strip().lower() != headline.strip().lower())

    if not has_body:
        b_score, b_asp = h_score, dict(h_asp)
        discrepancy = 0.0
        status = "HEADLINE_ONLY"
        status_label = "Hanya Headline (Tanpa Isi)"
        explanation = "Isi berita terpisah tidak tersedia; menggunakan skor judul secara langsung."
        w_head, w_body = 1.0, 0.0
        cleaned_body = ""
    else:
        cleaned_body = _clean_article_body(body)
        b_score, b_asp = headline_sentiment(cleaned_body, is_body=True, target_keywords=target_keywords)
        discrepancy = abs(h_score - b_score)

        # Deteksi 1: Headline Clickbait / Hiperbolis (Judul jauh lebih ekstrem/sensasional dibanding substansi isi)
        is_hyperbolic = (
            (abs(h_score) >= 0.25 and (abs(h_score) - abs(b_score) >= 0.15))
            or (len(sensational_hits) > 0 and discrepancy >= 0.20)
        )
        # Deteksi 2: Divergensi Arah antara Judul dan Isi Berita (Judul tenang/optimis menyembunyikan risiko kuat di isi)
        is_divergent = (h_score * b_score < -0.015) and (abs(b_score) >= 0.12) and not is_hyperbolic

        if is_hyperbolic:
            status = "CLICKBAIT_EXAGGERATED"
            status_label = "Headline Hiperbolis / Clickbait Didiskon"
            w_head, w_body = 0.20, 0.80
            sens_str = f" (kata sensasional: {', '.join(sensational_hits)})" if sensational_hits else ""
            explanation = (
                f"Judul berita terdeteksi hiperbolis ({h_score:+.2f}){sens_str} dibanding substansi isi berita ({b_score:+.2f}). "
                f"Sistem menerapkan Clickbait Discount (20% Judul : 80% Isi)."
            )
        elif is_divergent:
            status = "DIVERGENT_CONTENT"
            status_label = "Divergensi Judul vs Isi (Prioritas Isi)"
            w_head, w_body = 0.15, 0.85
            explanation = (
                f"Judul ({h_score:+.2f}) berlawanan arah dengan fakta mendalam di isi berita ({b_score:+.2f}). "
                f"Sistem memprioritaskan 85% bobot pada isi artikel."
            )
        else:
            status = "CONFIRMED_CONSISTENT"
            status_label = "Terkonfirmasi Fakta Isi Berita"
            w_head, w_body = 0.35, 0.65
            explanation = (
                f"Sentimen judul ({h_score:+.2f}) konsisten dan didukung oleh penjabaran isi berita ({b_score:+.2f})."
            )

    effective_score = float(np.clip(w_head * h_score + w_body * b_score, -1.0, 1.0))

    # Gabungkan skor aspek dari headline dan body sesuai bobot (w_head, w_body)
    merged_aspects: Dict[str, float] = {}
    all_asp_keys = set(h_asp.keys()) | set(b_asp.keys())
    for k in all_asp_keys:
        if k in h_asp and k in b_asp:
            merged_aspects[k] = round(float(np.clip(w_head * h_asp[k] + w_body * b_asp[k], -1.0, 1.0)), 4)
        elif k in b_asp:
            merged_aspects[k] = round(float(b_asp[k] * (0.85 if has_body else 1.0)), 4)
        else:
            merged_aspects[k] = round(float(h_asp[k] * (w_head if has_body else 1.0)), 4)

    # Bobot Kredibilitas Sumber (Reuters, Antara, Kontan, CNBC Indonesia, Bisnis, Detik)
    src_lower = (source or "").lower()
    if "reuters" in src_lower:
        source_weight = 1.20
        source_tier = "Internasional / Reuters (Tier-1)"
    elif any(s in src_lower for s in ("antara", "kontan", "cnbc", "bisnis", "investor", "idx")):
        source_weight = 1.10
        source_tier = "Media Finansial Nasional (Tier-1)"
    else:
        source_weight = 1.00
        source_tier = "Media Berita Umum"

    evidence_snippet = extract_key_evidence_sentence(cleaned_body, headline) if has_body else headline
    fear_source = cleaned_body if has_body else headline
    has_fear_token = any(LEXICON.get(w, 0.0) <= -0.70 for w in preprocess(fear_source))

    return {
        "headline": headline,
        "body": body,
        "evidence_snippet": evidence_snippet,
        "has_fear_token": has_fear_token,
        "source": source,
        "source_tier": source_tier,
        "source_weight": source_weight,
        "url": url,
        "published_at": published_at,
        "scope": scope,  # 'TICKER_SPECIFIC' atau 'MACRO_IHSG'
        "headline_score": round(h_score, 4),
        "body_score": round(b_score, 4),
        "effective_score": round(effective_score, 4),
        "discrepancy": round(discrepancy, 4),
        "weights": {"headline": w_head, "body": w_body},
        "verification_status": status,
        "verification_label": status_label,
        "verification_explanation": explanation,
        "sensational_words": sensational_hits,
        "aspect_scores": merged_aspects,
        "headline_tokens": analyze_headline_detail(headline)["tokens"],
        **build_user_article_meta(
            headline=headline,
            body=cleaned_body if has_body else body,
            evidence_snippet=evidence_snippet,
            effective_score=effective_score,
            source_weight=source_weight,
            status=status,
            aspect_scores=merged_aspects,
            scope=scope,
        ),
    }


_OPINION_PATTERNS = re.compile(
    r"\b("
    r"prediksi|diprediksi|memprediksi|proyeksi|diproyeksikan|"
    r"berpotensi|potensi|diperkirakan|memperkirakan|perkiraan|"
    r"rekomendasi|simak rekomendasi|intip rekomendasi|saham pilihan|"
    r"target harga|analis|riset|outlook|skenario|peluang cuan|"
    r"diramal|bakal|akan menguji|level support|resistance"
    r")\b",
    re.IGNORECASE,
)

_FACT_EVENT_PATTERNS = re.compile(
    r"\b("
    r"resmi|mengumumkan|mengundurkan diri|mundur|resign|tersangka|diperiksa|"
    r"melaporkan|membukukan|mencatat|meraih|pembagian dividen|dividen|"
    r"rups|akuisisi|merger|suspensi|suspend|gagal bayar|sanksi|denda|"
    r"bi rate|ditetapkan|tahan suku bunga|pangkas suku bunga|naikkan suku bunga|"
    r"kuartal|semester|tahun buku|audit"
    r")\b",
    re.IGNORECASE,
)

_TOPIC_MAP_ID: Dict[str, str] = {
    "monetary": "Suku Bunga",
    "rupiah_fx": "Kurs Rupiah",
    "financial": "Keuangan & Laba",
    "inflation": "Inflasi",
    "commodity_sector": "Komoditas & Sektor",
    "economy": "Ekonomi Makro",
    "market": "Pasar Saham",
}


def classify_news_kind(headline: str, body: str = "") -> str:
    """Membedakan berita Fakta/Kejadian Nyata vs Opini/Prediksi Analis."""
    lead = f"{headline or ''} {(body or '')[:260]}"
    has_opinion = bool(_OPINION_PATTERNS.search(lead))
    has_fact = bool(_FACT_EVENT_PATTERNS.search(lead))
    if has_opinion and not has_fact:
        return "SPECULATIVE_OPINION"
    if has_fact:
        return "FACTUAL_EVENT"
    return "SPECULATIVE_OPINION" if _OPINION_PATTERNS.search(headline or "") else "FACTUAL_EVENT"


def _build_impact_summary(
    top_aspect: Optional[str],
    bucket: str,
    status: str,
    news_kind: str,
    evidence_snippet: str,
    scope: str,
) -> str:
    """Menyusun 1-2 kalimat dampak yang mudah dimengerti investor awam."""
    if status == "CLICKBAIT_EXAGGERATED":
        prefix = "Judul berita terdengar dramatis, namun isi beritanya lebih tenang."
    elif status == "DIVERGENT_CONTENT":
        prefix = "Isi berita berlawanan arah dengan judulnya sehingga penilaian mengikuti isi artikel."
    elif bucket == "POSITIVE":
        if top_aspect == "monetary":
            prefix = "Sinyal kebijakan suku bunga yang lebih ramah mendukung minat beli investor dan saham sensitif bunga."
        elif top_aspect == "rupiah_fx":
            prefix = "Penguatan Rupiah dan potensi masuknya dana asing cenderung menopang pergerakan saham."
        elif top_aspect == "financial":
            prefix = "Kabar kinerja keuangan/dividen yang positif memperkuat kepercayaan investor terhadap fundamental emiten."
        elif top_aspect == "commodity_sector":
            prefix = "Sentimen sektor dan komoditas yang membaik berpotensi mengangkat prospek pendapatan."
        else:
            prefix = "Sentimen berita secara keseluruhan mendukung iklim beli di pasar saham."
    elif bucket == "NEGATIVE":
        if top_aspect == "monetary":
            prefix = "Tekanan suku bunga tinggi berpotensi menaikkan biaya dana dan membebani valuasi saham."
        elif top_aspect == "rupiah_fx":
            prefix = "Pelemahan Rupiah dan risiko keluarnya dana asing dapat menekan pergerakan harga saham."
        elif top_aspect == "financial":
            prefix = "Tekanan pada kinerja keuangan, biaya, atau manajemen emiten berpotensi membuat investor lebih berhati-hati."
        elif top_aspect == "commodity_sector":
            prefix = "Pelemahan sektor/komoditas berpotensi menekan margin pendapatan emiten terkait."
        else:
            prefix = "Sentimen pasar atau faktor makro sedang memberi tekanan kehati-hatian bagi investor."
    else:
        prefix = "Nada berita cenderung berimbang atau netral sehingga dampaknya ke harga belum dominan."

    snippet = (evidence_snippet or "").strip()
    if snippet and len(snippet) > 35 and status != "HEADLINE_ONLY":
        if len(snippet) > 155:
            snippet = snippet[:152].rstrip(" ,;:") + "..."
        return f"{prefix} Sorotan isi: \"{snippet}\""
    if news_kind == "SPECULATIVE_OPINION":
        return f"{prefix} Catatan: artikel ini memuat proyeksi/opini analis, bukan kejadian yang sudah pasti."
    if scope == "MACRO_IHSG":
        return f"{prefix} Faktor ekonomi umum ini ikut memengaruhi pergerakan saham unggulan BEI."
    return prefix


def build_user_article_meta(
    headline: str,
    body: str,
    evidence_snippet: str,
    effective_score: float,
    source_weight: float,
    status: str,
    aspect_scores: Dict[str, float],
    scope: str,
) -> Dict[str, Any]:
    """Metadata ramah pengguna awam per artikel untuk tampilan portal."""
    news_kind = classify_news_kind(headline, body)
    news_kind_label = "Opini / Prediksi" if news_kind == "SPECULATIVE_OPINION" else "Fakta / Kejadian"
    sentiment_bucket = (
        "POSITIVE" if effective_score >= 0.08
        else "NEGATIVE" if effective_score <= -0.08
        else "NEUTRAL"
    )
    top_asp = max(aspect_scores.items(), key=lambda kv: abs(kv[1]))[0] if aspect_scores else None
    topic_label = _TOPIC_MAP_ID.get(top_asp, "Ekonomi Makro" if scope == "MACRO_IHSG" else "Berita Emiten")

    # Skala intuitif 1.0 - 10.0 seperti portal berita finansial modern
    raw_10 = 2.5 + min(1.0, abs(effective_score)) * 7.5 + max(0.0, source_weight - 1.0) * 2.5
    if news_kind == "SPECULATIVE_OPINION":
        raw_10 *= 0.90
    impact_score_10 = round(float(min(10.0, max(1.0, raw_10))), 1)

    return {
        "news_kind": news_kind,
        "news_kind_label": news_kind_label,
        "sentiment_bucket": sentiment_bucket,
        "topic_label": topic_label,
        "impact_score_10": impact_score_10,
        "is_clickbait_filtered": status in ("CLICKBAIT_EXAGGERATED", "DIVERGENT_CONTENT"),
        "impact_summary": _build_impact_summary(
            top_aspect=top_asp,
            bucket=sentiment_bucket,
            status=status,
            news_kind=news_kind,
            evidence_snippet=evidence_snippet,
            scope=scope,
        ),
    }
