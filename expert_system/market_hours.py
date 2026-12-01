"""
Penyelarasan Jam Publikasi Berita dengan Jam Bursa Efek Indonesia (Market Hours Alignment)
dan Pembobotan Peluruhan Waktu (Time-Decay).

Sesi (WIB):
  - pre_market  : < 09:00  -> diserap pada sesi hari itu juga
  - intraday    : 09:00 - 15:59 -> diserap (sebagian/seluruhnya) pada penutupan hari itu
  - after_hours : >= 16:00 -> baru bisa diserap pada pembukaan hari bursa berikutnya
  - non_trading : diterbitkan pada hari libur/akhir pekan -> diserap pada hari bursa berikutnya
  - unknown     : jam publikasi tidak tersedia (hanya tanggal)

"Hari penyerapan" (absorption day) adalah hari bursa pertama yang harganya dapat
merefleksikan berita tersebut. Untuk prediksi arah close(t) -> close(t+1):
  - lag = -1 : berita after-hours hari t (belum tercermin di close t, "fresh")
  - lag =  0 : berita yang diserap pada hari t (pre-market/intraday t, after-hours t-1)
  - lag >= 1 : berita lebih lama, bobot meluruh eksponensial
"""

import bisect
import math
from datetime import datetime, time
from typing import Collection, Dict, List, Optional

MARKET_OPEN = time(9, 0)
MARKET_CLOSE = time(16, 0)


def parse_wib(published_at_wib: str) -> Optional[datetime]:
    try:
        return datetime.strptime(published_at_wib, "%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return None


def classify_session(pub_dt: Optional[datetime], trading_days: Collection[str]) -> str:
    if pub_dt is None:
        return "unknown"
    td_set = trading_days if isinstance(trading_days, (set, frozenset)) else set(trading_days)
    if pub_dt.strftime("%Y-%m-%d") not in td_set:
        return "non_trading"
    t = pub_dt.time()
    if t < MARKET_OPEN:
        return "pre_market"
    if t < MARKET_CLOSE:
        return "intraday"
    return "after_hours"


def absorption_lag(
    pub_date: str,
    session: str,
    t_date: str,
    trading_days: List[str],
) -> int:
    """
    Selisih hari bursa antara hari t dan hari penyerapan berita.
    trading_days harus terurut naik (format YYYY-MM-DD).
    """
    # Hari bursa pertama >= pub_date
    i_abs = bisect.bisect_left(trading_days, pub_date)
    if session == "after_hours":
        i_abs += 1
    i_t = bisect.bisect_left(trading_days, t_date)
    return i_t - i_abs


def time_weight(
    lag: int,
    session: str,
    w_fresh: float = 1.0,
    w_same: float = 0.5,
    decay: float = 0.7,
) -> float:
    """
    Bobot berita berdasar posisi waktunya relatif terhadap penutupan hari t.
    - lag < 0  (after-hours t)         : w_fresh
    - lag == 0 (diserap pada hari t)   : w_same
    - lag >= 1                         : w_same * exp(-decay * lag)
    Berita tanpa jam ('unknown') diperlakukan sebagai diserap pada tanggal terbitnya.
    """
    if lag < 0:
        return w_fresh
    return w_same * math.exp(-decay * lag)


def annotate_articles(
    articles: List[Dict],
    t_date: str,
    trading_days: List[str],
    w_fresh: float = 1.0,
    w_same: float = 0.5,
    decay: float = 0.7,
    cutoff_at_close: bool = False,
) -> List[Dict]:
    """
    Mengembalikan salinan artikel dengan field tambahan: session, absorption_lag, time_weight.
    Jika cutoff_at_close=True, berita yang terbit setelah penutupan bursa hari t dibuang
    (information set yang benar-benar tersedia saat harga close t terbentuk).
    """
    out: List[Dict] = []
    td_set = set(trading_days)
    i_t = bisect.bisect_left(trading_days, t_date)
    for a in articles:
        pub_dt = parse_wib(a.get("published_at_wib", ""))
        pub_date = pub_dt.strftime("%Y-%m-%d") if pub_dt else a.get("published_at", t_date)
        session = classify_session(pub_dt, td_set)
        i_abs = bisect.bisect_left(trading_days, pub_date)
        if session == "after_hours":
            i_abs += 1
        lag = i_t - i_abs
        if cutoff_at_close and lag < 0:
            continue
        b = dict(a)
        b["session"] = session
        b["absorption_lag"] = lag
        b["time_weight"] = round(time_weight(lag, session, w_fresh, w_same, decay), 4)
        out.append(b)
    return out


def session_counts(articles: List[Dict]) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for a in articles:
        s = a.get("session", "unknown")
        counts[s] = counts.get(s, 0) + 1
    return counts
