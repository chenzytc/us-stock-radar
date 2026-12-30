import concurrent.futures
import io
import json
import logging
import re
import warnings
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests
import yfinance as yf

warnings.filterwarnings("ignore", category=FutureWarning)
logging.getLogger("yfinance").setLevel(logging.CRITICAL)

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "docs" / "data"

CUSTOM_WATCHLIST = [
    "NVDA", "AAPL", "MSFT", "GOOGL", "META", "AMZN", "TSLA",
    "ANET", "MU", "KLAC", "LRCX", "AVGO", "AMD", "PLTR",
    "OKTA", "NET", "FTNT", "ISRG", "TSM", "SPCX", "QQQ", "SPY", "IWM",
]

# 主题池 1：数据中心产业链（运营商/REITs/Neocloud/液冷供电/核电/光模块/核心算力含台积电 TSM）
THEME_DATACENTER = [
    "EQIX", "DLR", "IRM", "AMT",
    "CRWV", "NBIS", "APLD", "IREN", "CIFR", "WULF", "CORZ", "HUT", "CLSK", "GLXY",
    "VRT", "ETN", "GEV", "PWR", "EME", "FIX", "MOD", "NVT", "TT", "JCI", "POWL",
    "CEG", "VST", "TLN", "NRG", "OKLO", "SMR", "BE", "CCJ",
    "TSM", "NVDA", "AVGO", "AMD", "MRVL", "MU", "ANET", "SMCI", "DELL", "HPE", "CLS",
    "COHR", "LITE", "ALAB", "CRDO", "FN", "AAOI", "GLW", "WDC", "STX", "SNDK",
]

# 主题池 2：火箭 / 商业航天 / 卫星 / 无人机 / 低空 eVTOL（含 SpaceX SPCX）
THEME_SPACE_DRONE = [
    "SPCX", "RKLB", "FLY", "VOYG", "KRMN", "LUNR", "RDW",
    "ASTS", "PL", "BKSY", "SPIR", "GSAT", "IRDM", "SATS", "VSAT",
    "AVAV", "KTOS", "RCAT", "UMAC", "ONDS", "DPRO", "ZENA",
    "JOBY", "ACHR", "EH", "EVEX",
    "LMT", "NOC", "LHX", "RTX", "BA",
]

# 补充全球核心非美 ADR（不在 S&P500 / IWM 的大市值龙头）
GLOBAL_LEADERS = [
    "TSM", "ASML", "ARM", "BABA", "PDD", "MELI", "SPOT", "SE",
    "NVO", "SAP", "SONY", "SHOP", "NU", "CLS", "IREN", "CCJ",
]

SECTOR_ETFS = [
    ("XLK", "科技"),
    ("SMH", "半导体"),
    ("XLC", "通信服务"),
    ("XLY", "可选消费"),
    ("XLP", "必需消费"),
    ("XLF", "金融"),
    ("XLV", "医疗健康"),
    ("XLI", "工业"),
    ("XLE", "能源"),
    ("XLB", "原材料"),
    ("XLU", "公用事业"),
    ("XLRE", "房地产"),
]

GICS_TO_CN = {
    "Information Technology": "科技",
    "Communication Services": "通信服务",
    "Consumer Discretionary": "可选消费",
    "Consumer Staples": "必需消费",
    "Financials": "金融",
    "Health Care": "医疗健康",
    "Industrials": "工业",
    "Energy": "能源",
    "Materials": "原材料",
    "Utilities": "公用事业",
    "Real Estate": "房地产",
}

FALLBACK_NDX = [
    "AAPL", "ABNB", "ADBE", "ADI", "ADP", "ADSK", "AEP", "AMAT", "AMD", "AMGN",
    "AMZN", "APP", "ARM", "ASML", "AVGO", "AXON", "AZN", "BIIB", "BKNG", "BKR",
    "CCEP", "CDNS", "CDW", "CEG", "CHTR", "CMCSA", "COST", "CPRT", "CRWD", "CSCO",
    "CSGP", "CSX", "CTAS", "CTSH", "DASH", "DDOG", "DXCM", "EA", "EXC", "FANG",
    "FAST", "FTNT", "GEHC", "GFS", "GILD", "GOOG", "GOOGL", "HON", "IDXX", "INTC",
    "INTU", "ISRG", "KDP", "KHC", "KLAC", "LIN", "LRCX", "LULU", "MAR", "MCHP",
    "MDLZ", "MELI", "META", "MNST", "MRVL", "MSFT", "MSTR", "MU", "NFLX", "NVDA",
    "NXPI", "ODFL", "ON", "ORLY", "PANW", "PAYX", "PCAR", "PDD", "PEP", "PLTR",
    "PYPL", "QCOM", "REGN", "ROP", "ROST", "SBUX", "SHOP", "SNPS", "TEAM", "TMUS",
    "TSLA", "TTD", "TTWO", "TXN", "VRSK", "VRTX", "WBD", "WDAY", "XEL", "ZS",
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
    )
}


def _fetch_table_tickers(sources: list[tuple[str, str]], min_rows: int, label: str) -> list[str]:
    for name, url in sources:
        try:
            resp = requests.get(url, headers=HEADERS, timeout=20)
            resp.raise_for_status()
            tables = pd.read_html(io.StringIO(resp.text))
            for tbl in tables:
                cols = [str(c).strip().lower() for c in tbl.columns]
                ticker_col = None
                for idx, c in enumerate(cols):
                    if c in ("ticker", "symbol"):
                        ticker_col = tbl.columns[idx]
                        break
                if ticker_col is not None and len(tbl) >= min_rows:
                    raw = tbl[ticker_col].dropna().astype(str).str.strip().tolist()
                    tickers, seen = [], set()
                    for t in raw:
                        t_clean = t.upper().replace(".", "-")
                        if t_clean and t_clean not in seen:
                            seen.add(t_clean)
                            tickers.append(t_clean)
                    if len(tickers) >= min_rows:
                        print(f"Fetched {len(tickers)} {label} tickers from {name}.")
                        return tickers
        except Exception as e:
            print(f"[Warn] Failed {label} from {name}: {e}")
    return []


def fetch_qqq_constituents() -> list[str]:
    tickers = _fetch_table_tickers(
        [
            ("Slickcharts", "https://www.slickcharts.com/nasdaq100"),
            ("Wikipedia", "https://en.wikipedia.org/wiki/Nasdaq-100"),
        ],
        min_rows=90,
        label="QQQ",
    )
    return tickers if tickers else FALLBACK_NDX.copy()


def fetch_sp500_with_sectors() -> tuple[list[str], dict[str, str]]:
    """同时获取 S&P 500 成分股及其 GICS 中文板块映射"""
    sector_map: dict[str, str] = {}
    sp500_tickers: list[str] = []

    # 优先从 Wikipedia 获取带 GICS Sector 的完整表
    try:
        resp = requests.get("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies", headers=HEADERS, timeout=20)
        resp.raise_for_status()
        tables = pd.read_html(io.StringIO(resp.text))
        for tbl in tables:
            cols = [str(c).strip().lower() for c in tbl.columns]
            if "symbol" in cols and len(tbl) >= 450:
                sym_col = tbl.columns[cols.index("symbol")]
                sec_col = None
                for idx, c in enumerate(cols):
                    if "sector" in c:
                        sec_col = tbl.columns[idx]
                        break
                seen = set()
                for _, row in tbl.iterrows():
                    t_clean = str(row[sym_col]).strip().upper().replace(".", "-")
                    if t_clean and t_clean not in seen:
                        seen.add(t_clean)
                        sp500_tickers.append(t_clean)
                        if sec_col is not None and pd.notna(row[sec_col]):
                            sec_en = str(row[sec_col]).strip()
                            sector_map[t_clean] = GICS_TO_CN.get(sec_en, sec_en)
                if len(sp500_tickers) >= 450:
                    print(f"Fetched {len(sp500_tickers)} SP500 tickers + {len(sector_map)} sector tags from Wikipedia.")
                    return sp500_tickers, sector_map
    except Exception as e:
        print(f"[Warn] Failed SP500+sectors from Wikipedia: {e}")

    # 兜底：从 Slickcharts 获取代码
    sp500_tickers = _fetch_table_tickers(
        [("Slickcharts", "https://www.slickcharts.com/sp500")],
        min_rows=450,
        label="SP500",
    )
    return sp500_tickers, sector_map


def fetch_iwm_constituents() -> list[str]:
    cache_path = DATA_DIR / "iwm_cache.json"
    url = "https://investor.vanguard.com/vmf/api/VTWO/portfolio-holding/stock.json?start=1&count=2500"
    try:
        resp = requests.get(url, headers={**HEADERS, "Accept": "application/json"}, timeout=20)
        resp.raise_for_status()
        payload = resp.json()
        entities = payload.get("fund", {}).get("entity", [])
        tickers, seen = [], set()
        for item in entities:
            t_clean = str(item.get("ticker") or "").strip().upper().replace(".", "-").replace(" ", "-")
            if re.fullmatch(r"[A-Z]{1,5}(?:-[A-Z])?", t_clean) and t_clean not in seen:
                seen.add(t_clean)
                tickers.append(t_clean)
        if len(tickers) >= 1500:
            print(f"Fetched {len(tickers)} IWM (Russell 2000) tickers from Vanguard.")
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(json.dumps(tickers), encoding="utf-8")
            return tickers
    except Exception as e:
        print(f"[Warn] Failed live IWM fetch: {e}")

    if cache_path.exists():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(cached, list) and len(cached) >= 1000:
                print(f"Loaded {len(cached)} IWM tickers from cache.")
                return cached
        except Exception:
            pass
    return []


def detect_macd_bottom_divergence(df: pd.DataFrame) -> bool:
    if len(df) < 50:
        return False
    sub = df.tail(45)
    early, recent = sub.iloc[:30], sub.iloc[30:]
    idx1, idx2 = early["Low"].idxmin(), recent["Low"].idxmin()
    p1, p2 = float(early.loc[idx1, "Low"]), float(recent.loc[idx2, "Low"])
    d1, d2 = float(early.loc[idx1, "DIF"]), float(recent.loc[idx2, "DIF"])
    return (p2 <= p1 * 1.01) and (d2 > d1) and (d1 < 0)


def compute_weekly_status(df: pd.DataFrame) -> tuple[str, int]:
    try:
        w_df = df.resample("W-FRI").agg({
            "Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum",
        }).dropna(subset=["Close"])
        if len(w_df) < 12:
            return "数据不足", 0
        w_close = w_df["Close"]
        win = 20 if len(w_df) >= 22 else 10
        w_sma = w_close.rolling(win).mean()
        w_dif = w_close.ewm(span=12, adjust=False).mean() - w_close.ewm(span=26, adjust=False).mean()
        w_dea = w_dif.ewm(span=9, adjust=False).mean()
        above = float(w_close.iloc[-1]) > float(w_sma.iloc[-1])
        rising = float(w_sma.iloc[-1]) >= float(w_sma.iloc[-2])
        macd_bull = float(w_dif.iloc[-1]) > float(w_dea.iloc[-1])
        if above and rising and macd_bull:
            return "周线多头共振", 2
        if above or macd_bull:
            return "周线偏强", 1
        return "周线偏弱", 0
    except Exception:
        return "数据不足", 0


def extract_atr_zigzag(df: pd.DataFrame) -> tuple[list[tuple[int, float, str]], float, float]:
    """返回 (pivots, rev_pct, atr14)"""
    sub = df.tail(260)
    highs = sub["High"].to_numpy(dtype=float)
    lows = sub["Low"].to_numpy(dtype=float)
    closes = sub["Close"].to_numpy(dtype=float)
    n = len(sub)
    if n < 60:
        return [], 0.08, 0.0
    prev_c = np.roll(closes, 1)
    prev_c[0] = closes[0]
    tr = np.maximum(highs - lows, np.maximum(np.abs(highs - prev_c), np.abs(lows - prev_c)))
    atr14 = float(np.mean(tr[-14:]))
    atr_pct = atr14 / max(1e-6, float(closes[-1]))
    rev = max(0.05, min(0.13, 2.8 * atr_pct))

    pivots: list[tuple[int, float, str]] = []
    direction = 0
    ext_idx, ext_high, ext_low, hi_idx, lo_idx = 0, highs[0], lows[0], 0, 0
    for i in range(1, n):
        if direction == 0:
            if highs[i] > ext_high:
                ext_high, hi_idx = highs[i], i
            if lows[i] < ext_low:
                ext_low, lo_idx = lows[i], i
            if ext_high >= ext_low * (1.0 + rev):
                if lo_idx < hi_idx:
                    pivots.append((lo_idx, ext_low, "L"))
                    direction, ext_idx, ext_high = 1, hi_idx, highs[hi_idx]
                else:
                    pivots.append((hi_idx, ext_high, "H"))
                    direction, ext_idx, ext_low = -1, lo_idx, lows[lo_idx]
        elif direction == 1:
            if highs[i] >= ext_high:
                ext_high, ext_idx = highs[i], i
            elif lows[i] <= ext_high * (1.0 - rev):
                pivots.append((ext_idx, ext_high, "H"))
                direction, ext_idx, ext_low = -1, i, lows[i]
        else:
            if lows[i] <= ext_low:
                ext_low, ext_idx = lows[i], i
            elif highs[i] >= ext_low * (1.0 + rev):
                pivots.append((ext_idx, ext_low, "L"))
                direction, ext_idx, ext_high = 1, i, highs[i]
    return pivots, rev, atr14


def analyze_elliott_wave(
    pivots: list[tuple[int, float, str]], rev: float, price: float, rsi: float, is_bottom_div: bool
) -> tuple[str, int, str]:
    try:
        if len(pivots) < 2:
            return "震荡/复杂浪", 0, "有效拐点不足"
        last_type = pivots[-1][2]

        if last_type == "L":
            if len(pivots) >= 5 and [p[2] for p in pivots[-5:]] == ["L", "H", "L", "H", "L"]:
                l0, h1, l2, h3, l4 = [p[1] for p in pivots[-5:]]
                if l2 > l0 and h3 > h1 and l4 > l2 and l4 >= h1 * 0.95 and price >= h3 * 0.97:
                    w5 = (price - l4) / max(1e-6, h1 - l0)
                    det = f"L0:{l0:.1f}→H1:{h1:.1f}→L2:{l2:.1f}→H3:{h3:.1f}→L4:{l4:.1f}→现价(W5/W1={w5:.2f}x)"
                    return ("5浪末段警惕", 0, det + " 高位防背离") if (rsi > 70 or w5 >= 1.2) else ("5浪推进", 1, det)
            if len(pivots) >= 3 and [p[2] for p in pivots[-3:]] == ["L", "H", "L"]:
                l0, h1, l2 = [p[1] for p in pivots[-3:]]
                if h1 > l0 * 1.05 and l2 > l0:
                    ret = (h1 - l2) / max(1e-6, h1 - l0)
                    ext = (price - l2) / max(1e-6, h1 - l0)
                    if 0.18 <= ret <= 0.85:
                        if price > h1:
                            return "3浪主升", 2, f"L0:{l0:.1f}→H1:{h1:.1f}→L2:{l2:.1f}(回撤{ret*100:.0f}%)→突破1浪顶(W3/W1={ext:.2f}x)"
                        if ext >= 0.45 and price >= l2 * 1.03:
                            return "3浪启动中", 2, f"L0:{l0:.1f}→H1:{h1:.1f}→L2:{l2:.1f}(回撤{ret*100:.0f}%)→上攻1浪顶({ext*100:.0f}%)"
                        if 0.25 <= ret <= 0.786 and price <= l2 * 1.08:
                            return "2浪回调企稳", 2, f"L0:{l0:.1f}→H1:{h1:.1f}→L2:{l2:.1f}(Fib回撤{ret*100:.0f}%企稳)"
            if len(pivots) >= 4 and [p[2] for p in pivots[-4:]] == ["H", "L", "H", "L"]:
                h0, la, hb, lc = [p[1] for p in pivots[-4:]]
                if hb < h0 and lc <= la * 1.03:
                    ca = (hb - lc) / max(1e-6, h0 - la)
                    reb = (price - lc) / max(1e-6, hb - lc)
                    det = f"H0:{h0:.1f}→LA:{la:.1f}→HB:{hb:.1f}→LC:{lc:.1f}(C/A={ca:.2f}x; 反弹{reb*100:.0f}%)"
                    if price > hb:
                        return "1浪反转突破", 2, det + " 突破B浪顶"
                    if is_bottom_div or reb >= 0.15:
                        return "C浪筑底(ABC)", 2, det
                    return "ABC调整末段", 1, det
            h_prev, l0 = pivots[-2][1], pivots[-1][1]
            if price >= l0 * (1.0 + rev * 0.5):
                return "1浪启动", 1, f"前高:{h_prev:.1f}→底:{l0:.1f}→反弹+{(price/l0-1)*100:.1f}%"
        else:
            if len(pivots) >= 4 and [p[2] for p in pivots[-4:]] == ["L", "H", "L", "H"]:
                l0, h1, l2, h3 = [p[1] for p in pivots[-4:]]
                if l2 > l0 and h3 > h1 and price >= h1 * 0.97:
                    w4 = (h3 - price) / max(1e-6, h3 - l2)
                    if 0.03 <= w4 <= 0.55:
                        return "4浪整理", 2, f"L0:{l0:.1f}→H1:{h1:.1f}→L2:{l2:.1f}→H3:{h3:.1f}→回撤W3的{w4*100:.0f}%(守1浪顶)"
            if len(pivots) >= 2 and [p[2] for p in pivots[-2:]] == ["L", "H"]:
                l0, h1 = pivots[-2][1], pivots[-1][1]
                if h1 > l0 * 1.08 and price > l0 * 1.02:
                    ret = (h1 - price) / max(1e-6, h1 - l0)
                    if 0.25 <= ret <= 0.72:
                        return "2浪回调(Fib)", 2, f"L0:{l0:.1f}→H1:{h1:.1f}→现价回撤{ret*100:.0f}%(Fib区)"
            if len(pivots) >= 3 and [p[2] for p in pivots[-3:]] == ["H", "L", "H"]:
                h0, la, hb = [p[1] for p in pivots[-3:]]
                if hb < h0:
                    ca = (hb - price) / max(1e-6, h0 - la)
                    if price <= la * 1.02 and is_bottom_div:
                        return "C浪筑底(ABC)", 2, f"H0:{h0:.1f}→LA:{la:.1f}→HB:{hb:.1f}→现价(C/A={ca:.2f}x; 底背离)"
                    return "ABC调整中", 0, f"H0:{h0:.1f}→LA:{la:.1f}→HB:{hb:.1f}→C浪下行(C/A={ca:.2f}x)"

        recent_txt = "→".join(f"{t}:{v:.1f}" for _, v, t in pivots[-4:])
        return "震荡/复杂浪", 0, f"近期拐点 {recent_txt}→现价:{price:.1f}"
    except Exception:
        return "震荡/复杂浪", 0, "浪型计算异常"


def compute_sectors(data_map: dict[str, pd.DataFrame], spy_ret_60: float) -> tuple[list[dict], set[str]]:
    """计算 12 个核心板块 ETF 的强弱排行，并返回前 4 强势板块中文名集合"""
    sector_rows = []
    for sym, cn_name in SECTOR_ETFS:
        df = data_map.get(sym)
        if df is None:
            continue
        df = df.dropna(subset=["Close", "High", "Low", "Volume"]).copy()
        if len(df) < 65:
            continue
        close = df["Close"]
        ret60 = float((close.iloc[-1] / close.iloc[-60] - 1) * 100)
        ret5 = float((close.iloc[-1] / close.iloc[-6] - 1) * 100)
        chg = float((close.iloc[-1] / close.iloc[-2] - 1) * 100)
        rs = ret60 - spy_ret_60
        wk_status, _ = compute_weekly_status(df)
        sector_rows.append({
            "t": sym,
            "name": cn_name,
            "p": round(float(close.iloc[-1]), 2),
            "chg": round(chg, 2),
            "ret5": round(ret5, 1),
            "rs": round(rs, 1),
            "wk": wk_status,
        })
    sector_rows.sort(key=lambda x: x["rs"], reverse=True)
    top_sector_names = {s["name"] for s in sector_rows[:4] if s["rs"] > 0}
    return sector_rows, top_sector_names


def analyze_dataframe(
    ticker: str,
    df: pd.DataFrame,
    spy_ret_60: float,
    source_tag: str,
    sector_cn: str,
    top_sectors: set[str],
    theme_tag: str = "",
):
    try:
        df = df.dropna(subset=["Close", "High", "Low", "Volume"]).copy()
        if df.empty or len(df) < 60:
            return None

        is_recent_ipo = len(df) < 200

        close = df["Close"]
        volume = df["Volume"]
        vol_60 = float(volume.tail(60).mean())
        price = float(close.iloc[-1])
        if price < 1.0 or vol_60 <= 0:
            return None

        # 1) 流动性：20日平均成交额（百万美元）
        dollar_vol_20m = float((close.tail(20) * volume.tail(20)).mean()) / 1e6
        day_chg = float((close.iloc[-1] / close.iloc[-2] - 1) * 100)
        vol_20 = float(volume.tail(20).mean())
        day_vol_ratio = float(volume.iloc[-1] / vol_20) if vol_20 > 0 else 1.0

        # 2) 均线与维加斯通道
        df["SMA50"] = close.rolling(50).mean()
        df["SMA200"] = close.rolling(200).mean()
        df["EMA12"] = close.ewm(span=12, adjust=False).mean()
        df["EMA144"] = close.ewm(span=144, adjust=False).mean()
        df["EMA169"] = close.ewm(span=169, adjust=False).mean()

        # 3) 布林带 (20日, 2倍标准差)
        df["BB_Mid"] = close.rolling(20).mean()
        bb_std = close.rolling(20).std()
        df["BB_Upper"] = df["BB_Mid"] + 2 * bb_std
        df["BB_Lower"] = df["BB_Mid"] - 2 * bb_std
        df["BB_Width"] = (df["BB_Upper"] - df["BB_Lower"]) / df["BB_Mid"]

        # 4) MACD (12, 26, 9)
        ema26 = close.ewm(span=26, adjust=False).mean()
        df["DIF"] = df["EMA12"] - ema26
        df["DEA"] = df["DIF"].ewm(span=9, adjust=False).mean()
        df["MACD_Hist"] = (df["DIF"] - df["DEA"]) * 2

        # 5) RSI (14)
        delta = close.diff()
        gain = delta.clip(lower=0).rolling(14).mean()
        loss = (-delta.clip(upper=0)).rolling(14).mean()
        df["RSI14"] = 100 - (100 / (1 + gain / loss.replace(0, np.nan)))

        # 6) 量比 & 60日相对强弱 RS
        vol_ratio = float(volume.tail(5).mean() / vol_60)
        rs_vs_spy = float((close.iloc[-1] / close.iloc[-60] - 1) * 100) - spy_ret_60

        recent_1y = df.tail(252)
        latest = df.iloc[-1]
        high_52w = float(recent_1y["High"].max())
        dist_high = (high_52w - price) / high_52w if high_52w > 0 else 0.0
        range_15d = float((df["High"].tail(15).max() - df["Low"].tail(15).min()) / price)

        sma50 = float(latest["SMA50"]) if pd.notna(latest["SMA50"]) else float(latest["BB_Mid"])
        sma200 = float(latest["SMA200"]) if pd.notna(latest["SMA200"]) else np.nan
        ema12 = float(latest["EMA12"])
        vegas_top = max(float(latest["EMA144"]), float(latest["EMA169"]))
        vegas_bot = min(float(latest["EMA144"]), float(latest["EMA169"]))
        bb_mid, bb_upper = float(latest["BB_Mid"]), float(latest["BB_Upper"])
        bb_width = float(latest["BB_Width"])
        dif, dea = float(latest["DIF"]), float(latest["DEA"])
        rsi = float(latest["RSI14"]) if pd.notna(latest["RSI14"]) else 50.0

        # 7) ATR14、ZigZag 浪型、乖离度与 2xATR 止损位
        pivots, rev, atr14 = extract_atr_zigzag(df)
        ext_atr = (price - bb_mid) / max(1e-6, atr14) if atr14 > 0 else 0.0
        stop_price = round(max(0.01, price - 2.0 * atr14), 2)
        stop_pct = round(-(2.0 * atr14 / price) * 100, 1) if price > 0 else 0.0

        weekly_status, weekly_bonus = compute_weekly_status(df)
        signals = []
        score = weekly_bonus
        if is_recent_ipo:
            signals.append("次新股(IPO)")
        if weekly_status == "周线多头共振":
            signals.append("周线多头共振")

        is_bull_ma = (price > bb_mid > sma50) if np.isnan(sma200) else (price > sma50 > sma200)
        if is_bull_ma:
            signals.append("多头趋势")
            score += 2

        is_vegas_bull = price > vegas_top and ema12 > vegas_top
        is_vegas_pullback = False
        if is_vegas_bull:
            signals.append("Vegas多头")
            score += 2
        elif vegas_bot <= price <= vegas_top * 1.02:
            is_vegas_pullback = True
            signals.append("回踩Vegas通道")
            score += 1

        golden_cross = any(
            df["DIF"].iloc[i] > df["DEA"].iloc[i] and df["DIF"].iloc[i - 1] <= df["DEA"].iloc[i - 1]
            for i in (-1, -2, -3)
        )
        is_water_above_gc = is_water_below_gc = is_hist_expanding = False
        if golden_cross:
            if dif > 0 and dea > 0:
                is_water_above_gc = True
                signals.append("MACD水上金叉")
                score += 3
            else:
                is_water_below_gc = True
                signals.append("MACD水下金叉")
                score += 2
        elif dif > dea and df["MACD_Hist"].iloc[-1] > df["MACD_Hist"].iloc[-2]:
            is_hist_expanding = True
            signals.append("MACD红柱放大")
            score += 1

        is_bottom_div = detect_macd_bottom_divergence(df)
        if is_bottom_div:
            signals.append("MACD底背离")
            score += 3

        if price > bb_upper:
            signals.append("突破布林上轨")
            score += 1
        elif bb_mid < price <= bb_upper:
            signals.append("布林上半区")
            score += 1
        if bb_width < 0.08:
            signals.append("布林收口(待变盘)")

        if 50 <= rsi <= 70:
            signals.append("RSI强势区")
            score += 2
        elif rsi > 70:
            signals.append("RSI超买警惕")
        elif rsi < 35:
            signals.append("RSI超卖")

        if rs_vs_spy > 5:
            signals.append(f"跑赢大盘(+{rs_vs_spy:.1f}%)")
            score += 2

        is_vcp = dist_high <= 0.15 and range_15d <= 0.10
        if is_vcp:
            signals.append("高位缩幅收敛(类VCP)")
            score += 2

        # 浪型识别
        wave_label, wave_bonus, wave_detail = analyze_elliott_wave(pivots, rev, price, rsi, is_bottom_div)
        score += wave_bonus
        if wave_label in ("3浪主升", "3浪启动中", "2浪回调(Fib)", "2浪回调企稳", "4浪整理", "C浪筑底(ABC)", "1浪反转突破", "5浪末段警惕"):
            signals.append(f"浪型:{wave_label}")

        # 精细量价区分：突破放量 vs 温和放量 vs 缩量洗盘(Dry-up) vs 放量下跌警惕
        is_dry_up = (vol_ratio <= 0.78) and (
            is_vcp or bb_width < 0.08 or wave_label in ("2浪回调(Fib)", "2浪回调企稳", "4浪整理")
        )
        if day_chg >= 1.5 and day_vol_ratio >= 1.5:
            signals.append(f"突破放量({day_vol_ratio:.1f}x)")
            score += 2
        elif day_chg <= -2.0 and day_vol_ratio >= 1.8:
            signals.append(f"放量下跌警惕({day_vol_ratio:.1f}x)")
            score -= 1
        elif vol_ratio >= 1.3:
            signals.append(f"温和放量({vol_ratio:.1f}x)")
            score += 2
        elif is_dry_up:
            signals.append(f"缩量洗盘({vol_ratio:.2f}x)")
            score += 2

        # 乖离率防追高 / 贴线买点
        if ext_atr >= 3.0:
            signals.append(f"偏离过大({ext_atr:.1f}ATR勿追)")
            score -= 2
        elif -0.5 <= ext_atr <= 1.2 and (is_bull_ma or is_vegas_bull):
            signals.append("贴线买点")
            score += 1

        # 强势板块共振
        if sector_cn and sector_cn in top_sectors:
            signals.append(f"强势板块({sector_cn})")
            score += 1

        score = max(0, int(score))

        if is_bottom_div or wave_label == "C浪筑底(ABC)":
            style = "底背离反转"
        elif is_vcp and (is_bull_ma or is_vegas_bull):
            style = "VCP收敛待突破"
        elif (is_bull_ma and is_vegas_bull and (is_water_above_gc or is_hist_expanding)) or wave_label in ("3浪主升", "3浪启动中"):
            style = "趋势主升"
        elif is_vegas_pullback or wave_label in ("2浪回调(Fib)", "2浪回调企稳", "4浪整理"):
            style = "回踩Vegas支撑"
        elif is_water_below_gc:
            style = "超跌金叉反弹"
        elif score >= 12:
            style = "趋势强势"
        else:
            style = "震荡/观望"

        return {
            "t": ticker,
            "src": source_tag,
            "sec": sector_cn,
            "th": theme_tag,
            "wk": weekly_status,
            "wv": wave_label,
            "st": style,
            "p": round(price, 2),
            "chg": round(day_chg, 2),
            "rs": round(rs_vs_spy, 1),
            "rsi": round(rsi, 1),
            "v": round(vol_ratio, 2),
            "dv": round(dollar_vol_20m, 1),
            "bb": round(bb_width * 100, 1),
            "dh": round(-dist_high * 100, 1),
            "ext": round(ext_atr, 1),
            "sp": stop_price,
            "spp": stop_pct,
            "ed": "",
            "edays": -1,
            "sc": score,
            "sig": " | ".join(signals) if signals else "弱势/震荡",
            "wd": wave_detail,
        }
    except Exception:
        return None


def _lookup_next_earnings(ticker: str, ref_date: date) -> tuple[str, str, int]:
    """查询单只股票未来 30 天内的财报日"""
    try:
        cal = yf.Ticker(ticker).calendar
        if not cal:
            return ticker, "", -1
        earn_dates = []
        if isinstance(cal, dict):
            raw = cal.get("Earnings Date")
            if isinstance(raw, (list, tuple)):
                earn_dates = list(raw)
            elif raw is not None:
                earn_dates = [raw]
        elif isinstance(cal, pd.DataFrame) and "Earnings Date" in cal.index:
            earn_dates = list(cal.loc["Earnings Date"].values)

        candidates = []
        for d in earn_dates:
            try:
                dt = pd.Timestamp(d).date()
                diff = (dt - ref_date).days
                if 0 <= diff <= 30:
                    candidates.append((diff, dt.isoformat()))
            except Exception:
                continue
        if candidates:
            candidates.sort()
            return ticker, candidates[0][1], candidates[0][0]
    except Exception:
        pass
    return ticker, "", -1


def enrich_earnings_warnings(items: list[dict], ref_date: date, top_n: int = 150):
    """并发为 Top 150 高分标的 + 全部自选股补充财报日雷区预警"""
    target_tickers = []
    seen = set()
    for it in items[:top_n]:
        if it["t"] not in seen:
            seen.add(it["t"])
            target_tickers.append(it["t"])
    for it in items:
        if "自选" in it["src"] and it["t"] not in seen:
            seen.add(it["t"])
            target_tickers.append(it["t"])

    print(f"Checking upcoming earnings for {len(target_tickers)} top/watchlist stocks...", flush=True)
    earn_map: dict[str, tuple[str, int]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        futs = [pool.submit(_lookup_next_earnings, t, ref_date) for t in target_tickers]
        for fut in concurrent.futures.as_completed(futs):
            t, ed_str, edays = fut.result()
            if edays >= 0:
                earn_map[t] = (ed_str, edays)

    warn_cnt = 0
    for it in items:
        if it["t"] in earn_map:
            ed_str, edays = earn_map[it["t"]]
            it["ed"] = ed_str
            it["edays"] = edays
            if edays <= 7:
                warn_cnt += 1
                tag = f"⚠财报临近({edays}天)"
                it["sig"] = f"{tag} | {it['sig']}" if it["sig"] else tag
    print(f"Found {len(earn_map)} stocks with earnings in 30d ({warn_cnt} within 7d warning).")


def download_batch(tickers: list[str], chunk_size: int = 100) -> dict[str, pd.DataFrame]:
    data_map: dict[str, pd.DataFrame] = {}
    total = (len(tickers) + chunk_size - 1) // chunk_size
    for idx, start in enumerate(range(0, len(tickers), chunk_size), 1):
        chunk = tickers[start : start + chunk_size]
        print(f"Downloading batch {idx}/{total} ({len(chunk)} tickers)...", flush=True)
        try:
            raw = yf.download(
                chunk, period="2y", interval="1d", group_by="ticker",
                auto_adjust=True, progress=False, threads=True,
            )
            if raw.empty:
                continue
            if len(chunk) == 1:
                df_t = raw.copy()
                if isinstance(df_t.columns, pd.MultiIndex):
                    df_t.columns = df_t.columns.get_level_values(0)
                data_map[chunk[0]] = df_t
            else:
                top_cols = set(raw.columns.get_level_values(0))
                for t in chunk:
                    if t in top_cols:
                        data_map[t] = raw[t].copy()
        except Exception as e:
            print(f"[Warn] Batch {idx} error: {e}")
    return data_map


def patch_missing_latest_bar(data_map: dict[str, pd.DataFrame], chunk_size: int = 100) -> None:
    """
    自愈补丁：部分交易日收盘后 Yahoo 日线 (1d) 接口会出现当日 Close/Adj Close 为 NaN 或尚未入库，
    但小时线 (1h) 已包含完整 09:30-16:00 美东交易数据。此处自动检测并聚合小时线补齐当日日 K 线。
    """
    try:
        spy_1h = yf.download("SPY", period="5d", interval="1h", auto_adjust=True, progress=False)
        if spy_1h.empty:
            return
        if isinstance(spy_1h.columns, pd.MultiIndex):
            spy_1h.columns = spy_1h.columns.get_level_values(0)
        spy_1h = spy_1h.dropna(subset=["Close"])
        if spy_1h.empty:
            return
        idx_ny = spy_1h.index.tz_convert("America/New_York") if spy_1h.index.tz is not None else spy_1h.index
        target_date = idx_ny[-1].date()
        target_ts = pd.Timestamp(target_date)
    except Exception as e:
        print(f"[Warn] Hourly probe failed: {e}")
        return

    missing: list[str] = []
    for t, df in data_map.items():
        if df is None or df.empty or "Close" not in df.columns:
            continue
        valid = df["Close"].dropna()
        if valid.empty:
            continue
        last_valid_date = pd.Timestamp(valid.index[-1]).date()
        if last_valid_date < target_date:
            missing.append(t)

    if not missing:
        return

    # 仅当 SPY 缺失当日收盘价，或缺失比例明显时批量拉取小时线修复（避免非异常日对少量停牌股浪费请求）
    if "SPY" not in missing and len(missing) < max(20, int(len(data_map) * 0.05)):
        return

    print(f"[Self-Heal] Detected {len(missing)} tickers missing {target_date} daily Close; patching from 1h bars...", flush=True)
    patched = 0
    total = (len(missing) + chunk_size - 1) // chunk_size
    for idx, start in enumerate(range(0, len(missing), chunk_size), 1):
        chunk = missing[start : start + chunk_size]
        print(f"  Healing batch {idx}/{total} ({len(chunk)} tickers)...", flush=True)
        try:
            raw_h = yf.download(
                chunk, period="5d", interval="1h", group_by="ticker",
                auto_adjust=True, progress=False, threads=True,
            )
            if raw_h.empty:
                continue
            top_cols = set(raw_h.columns.get_level_values(0)) if isinstance(raw_h.columns, pd.MultiIndex) else set()
            for t in chunk:
                if len(chunk) == 1:
                    h_df = raw_h.copy()
                    if isinstance(h_df.columns, pd.MultiIndex):
                        h_df.columns = h_df.columns.get_level_values(0)
                elif t in top_cols:
                    h_df = raw_h[t].copy()
                else:
                    continue
                if h_df.empty or "Close" not in h_df.columns:
                    continue
                h_df = h_df.dropna(subset=["Close"])
                if h_df.empty:
                    continue
                h_idx = h_df.index.tz_convert("America/New_York") if h_df.index.tz is not None else h_df.index
                day_bars = h_df[h_idx.date == target_date]
                if day_bars.empty:
                    continue
                o_val = float(day_bars["Open"].dropna().iloc[0]) if not day_bars["Open"].dropna().empty else float(day_bars["Close"].iloc[0])
                h_val = float(day_bars["High"].max())
                l_val = float(day_bars["Low"].min())
                c_val = float(day_bars["Close"].iloc[-1])
                v_val = float(day_bars["Volume"].sum())

                # 若原日线行已有更大的全天汇总成交量则保留较大值
                orig_df = data_map[t]
                if target_ts in orig_df.index and "Volume" in orig_df.columns:
                    orig_v = orig_df.loc[target_ts, "Volume"]
                    if pd.notna(orig_v) and float(orig_v) > v_val:
                        v_val = float(orig_v)

                orig_df.loc[target_ts, "Open"] = o_val
                orig_df.loc[target_ts, "High"] = h_val
                orig_df.loc[target_ts, "Low"] = l_val
                orig_df.loc[target_ts, "Close"] = c_val
                orig_df.loc[target_ts, "Volume"] = v_val
                data_map[t] = orig_df.sort_index()
                patched += 1
        except Exception as e:
            print(f"[Warn] Heal batch {idx} error: {e}")
    print(f"[Self-Heal] Successfully patched {patched}/{len(missing)} tickers for {target_date}.", flush=True)


def fetch_market_hot_lists() -> tuple[dict, list[str]]:
    """拉取 Yahoo Finance 当日美股涨幅榜前20、成交最活跃前15、实时热搜焦点"""
    gainers: list[dict] = []
    actives: list[dict] = []
    trending_syms: list[str] = []
    name_map: dict[str, str] = {}
    mcap_map: dict[str, float] = {}

    def _parse_screen(screen_name: str, limit: int) -> list[dict]:
        rows: list[dict] = []
        try:
            res = yf.screen(screen_name, count=limit + 10)
            for q in res.get("quotes", []):
                sym = str(q.get("symbol", "")).strip().upper().replace(".", "-")
                if not sym or "^" in sym or "=" in sym:
                    continue
                price = float(q.get("regularMarketPrice") or 0)
                if price <= 0:
                    continue
                chg = float(q.get("regularMarketChangePercent") or 0)
                vol_m = round(float(q.get("regularMarketVolume") or 0) / 1e6, 2)
                mcap_b = round(float(q.get("marketCap") or 0) / 1e9, 1)
                short_name = str(q.get("shortName") or q.get("longName") or "").strip()[:32]
                if short_name:
                    name_map[sym] = short_name
                if mcap_b > 0:
                    mcap_map[sym] = mcap_b
                rows.append({
                    "t": sym,
                    "name": short_name,
                    "p": round(price, 2),
                    "chg": round(chg, 2),
                    "vol": vol_m,
                    "mcap": mcap_b,
                })
                if len(rows) >= limit:
                    break
        except Exception as e:
            print(f"[Warn] Failed Yahoo screen '{screen_name}': {e}")
        return rows

    gainers = _parse_screen("day_gainers", 20)
    actives = _parse_screen("most_actives", 15)

    try:
        resp = requests.get(
            "https://query1.finance.yahoo.com/v1/finance/trending/US?count=25",
            headers=HEADERS,
            timeout=15,
        )
        resp.raise_for_status()
        quotes = resp.json().get("finance", {}).get("result", [{}])[0].get("quotes", [])
        seen_tr = set()
        for q in quotes:
            raw_sym = str(q.get("symbol", "")).strip().upper()
            # 过滤指数(^)、期货(=)、非美后缀(.)及加密货币(-USD/-EUR)
            if not raw_sym or raw_sym.startswith("^") or "=" in raw_sym or "." in raw_sym:
                continue
            if raw_sym.endswith("-USD") or raw_sym.endswith("-EUR"):
                continue
            if raw_sym not in seen_tr:
                seen_tr.add(raw_sym)
                trending_syms.append(raw_sym)
            if len(trending_syms) >= 15:
                break
    except Exception as e:
        print(f"[Warn] Failed Yahoo trending/US: {e}")

    hot_tickers, seen_h = [], set()
    for sym in [r["t"] for r in gainers] + [r["t"] for r in actives] + trending_syms:
        if sym not in seen_h:
            seen_h.add(sym)
            hot_tickers.append(sym)

    print(
        f"Fetched market hot lists: {len(gainers)} day gainers, "
        f"{len(actives)} most actives, {len(trending_syms)} trending US symbols."
    )
    return {
        "gainers": gainers,
        "actives": actives,
        "trending_syms": trending_syms,
        "name_map": name_map,
        "mcap_map": mcap_map,
    }, hot_tickers


def finalize_hot_lists(hot_raw: dict, data_map: dict[str, pd.DataFrame]) -> dict:
    """用已下载的收盘行情补全实时热搜榜的价格、涨跌幅与成交量"""
    quote_lookup = {}
    for lst in (hot_raw.get("gainers", []), hot_raw.get("actives", [])):
        for row in lst:
            quote_lookup[row["t"]] = row

    trending_rows: list[dict] = []
    for sym in hot_raw.get("trending_syms", []):
        if sym in quote_lookup:
            trending_rows.append(dict(quote_lookup[sym]))
            continue
        df = data_map.get(sym)
        if df is None or df.empty or "Close" not in df.columns:
            continue
        valid = df.dropna(subset=["Close"])
        if len(valid) < 2:
            continue
        p = float(valid["Close"].iloc[-1])
        prev = float(valid["Close"].iloc[-2])
        if p <= 0 or prev <= 0:
            continue
        chg = (p / prev - 1) * 100
        vol_m = round(float(valid["Volume"].iloc[-1]) / 1e6, 2) if "Volume" in valid.columns and pd.notna(valid["Volume"].iloc[-1]) else 0.0
        trending_rows.append({
            "t": sym,
            "name": hot_raw.get("name_map", {}).get(sym, ""),
            "p": round(p, 2),
            "chg": round(chg, 2),
            "vol": vol_m,
            "mcap": hot_raw.get("mcap_map", {}).get(sym, 0.0),
        })

    return {
        "gainers": hot_raw.get("gainers", []),
        "trending": trending_rows,
        "actives": hot_raw.get("actives", []),
    }


def main():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    qqq = fetch_qqq_constituents()
    sp500, sector_map = fetch_sp500_with_sectors()
    iwm = fetch_iwm_constituents()
    hot_raw, hot_tickers = fetch_market_hot_lists()

    sector_etf_syms = [s[0] for s in SECTOR_ETFS]
    custom_set, qqq_set, sp500_set, iwm_set = set(CUSTOM_WATCHLIST), set(qqq), set(sp500), set(iwm)
    dc_set, space_set, global_set, hot_set = set(THEME_DATACENTER), set(THEME_SPACE_DRONE), set(GLOBAL_LEADERS), set(hot_tickers)

    all_tickers, seen = [], set()
    for t in (
        CUSTOM_WATCHLIST + THEME_DATACENTER + THEME_SPACE_DRONE + GLOBAL_LEADERS
        + hot_tickers + sector_etf_syms + qqq + sp500 + iwm
    ):
        if t not in seen:
            seen.add(t)
            all_tickers.append(t)
    if "SPY" not in seen:
        all_tickers.append("SPY")

    print(f"Scanning {len(all_tickers)} unique tickers (incl. Hot Lists, DataCenter, Space/Drone, Global ADRs & 12 sector ETFs)...")
    data_map = download_batch(all_tickers, chunk_size=100)
    patch_missing_latest_bar(data_map, chunk_size=100)

    spy_ret_60 = 0.0
    now_ny = datetime.now(ZoneInfo("America/New_York"))
    market_date = now_ny.strftime("%Y-%m-%d")
    spy_df = data_map.get("SPY")
    if spy_df is not None and not spy_df.dropna(subset=["Close"]).empty:
        spy_close = spy_df["Close"].dropna()
        market_date = pd.Timestamp(spy_close.index[-1]).strftime("%Y-%m-%d")
        if len(spy_close) >= 60:
            spy_ret_60 = float((spy_close.iloc[-1] / spy_close.iloc[-60] - 1) * 100)

    # 计算 12 大板块强弱榜
    sectors, top_sectors = compute_sectors(data_map, spy_ret_60)
    print("Top sectors:", [(s["t"], s["name"], f"{s['rs']:+.1f}%") for s in sectors[:5]])

    sector_etf_set = set(sector_etf_syms)
    items = []
    for t in all_tickers:
        if t in sector_etf_set and t not in custom_set:
            continue
        df_t = data_map.get(t)
        if df_t is None:
            continue
        tags = []
        if t in custom_set:
            tags.append("自选")
        if t in qqq_set:
            tags.append("QQQ")
        if t in sp500_set:
            tags.append("SP500")
        if t in iwm_set:
            tags.append("IWM")
        if not tags and t in global_set:
            tags.append("海外龙头")
        elif not tags and (t in dc_set or t in space_set):
            tags.append("主题池")
        elif not tags and t in hot_set:
            tags.append("市场热门")
        src = "+".join(tags) if tags else "其他"

        th_tags = []
        if t in dc_set:
            th_tags.append("数据中心")
        if t in space_set:
            th_tags.append("火箭无人机")
        theme_tag = "+".join(th_tags)

        res = analyze_dataframe(t, df_t, spy_ret_60, src, sector_map.get(t, ""), top_sectors, theme_tag)
        if res:
            items.append(res)

    items.sort(key=lambda x: (x["sc"], x["dv"], x["v"]), reverse=True)

    # 补充高分榜 + 自选股的财报日雷区预警
    ref_date = pd.Timestamp(market_date).date()
    enrich_earnings_warnings(items, ref_date, top_n=150)

    hot_lists = finalize_hot_lists(hot_raw, data_map)

    updated_et = now_ny.strftime("%Y-%m-%d %H:%M ET")
    payload = {
        "marketDate": market_date,
        "updatedAt": updated_et,
        "spyRet60": round(spy_ret_60, 2),
        "total": len(items),
        "defaultWatchlist": CUSTOM_WATCHLIST,
        "sectors": sectors,
        "hot": hot_lists,
        "items": items,
    }
    out_json = DATA_DIR / "latest.json"
    out_json.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Saved {len(items)} stocks + {len(sectors)} sectors to {out_json} (marketDate={market_date}, SPY 60d={spy_ret_60:+.2f}%).")


if __name__ == "__main__":
    main()
