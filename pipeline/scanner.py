"""Escáner de todo el mercado de EE. UU. (CAN SLIM + Minervini).

1. Universo: todas las acciones de Nasdaq, NYSE y AMEX (listas oficiales de Nasdaq Trader), sin ETF ni warrants.
2. Liquidez (se renueva cada semana): precio >= 10 $ y volumen medio >= 5 M$/día.
3. RS Rating 1-99 (percentil de la rentabilidad ponderada 40/20/20/20 frente a todo el universo líquido).
4. Filtro: Trend Template completo (RS Rating >= 70 como 8.º criterio), RS Rating >= 80 y a <= 25% del máximo de 52 semanas.
5. Base, pivot, VCP y volumen de acumulación de cada finalista; fundamentales (Yahoo) y capitalización >= 500 M$.

Escribe site/data/scanner.json, scanner_summary.json y scanner_prices.json.
"""
from __future__ import annotations

import io
import json
import os
import sys
import time
from datetime import date, datetime, timezone

import numpy as np
import pandas as pd
import requests
import yfinance as yf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import update as U  # noqa: E402  (reutiliza descarga, escritura y utilidades)

MIN_PRICE = 10.0
MIN_DOLLAR_VOL = 5e6
MIN_MCAP = 5e8
MIN_RS = 80
SHOW_PRICES = 60          # acciones con velas en la web
UNIVERSE_CACHE = os.path.join(U.CFG, "scanner_universe.json")
HISTORY = os.path.join(U.CFG, "scanner_history.json")
BAD_WORDS = ("warrant", " rights", " units", "- unit", "preferred", "notes due", "debenture", "%", "acquisition corp",
             "blank check")


def listed_symbols():
    """Todas las acciones cotizadas (Nasdaq Trader)."""
    out = {}
    srcs = [("https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqlisted.txt", "Symbol", "Nasdaq"),
            ("https://www.nasdaqtrader.com/dynamic/SymDir/otherlisted.txt", "ACT Symbol", None)]
    for url, col, exch in srcs:
        txt = requests.get(url, headers=U.UA, timeout=60).text
        df = pd.read_csv(io.StringIO(txt), sep="|", dtype=str).dropna(subset=[col])
        df = df[~df[col].str.startswith("File Creation")]
        df = df[(df.get("Test Issue", "N") == "N") & (df.get("ETF", "N") == "N")]
        for _, r in df.iterrows():
            sym, name = str(r[col]).strip(), str(r.get("Security Name", ""))
            low = name.lower()
            if any(w in low for w in BAD_WORDS) or "$" in sym or len(sym) > 5:
                continue
            ex = exch or {"N": "NYSE", "A": "NYSE American", "P": "NYSE Arca", "Z": "Cboe", "V": "IEX"}.get(r.get("Exchange", ""), "Otro")
            out[sym.replace(".", "-")] = {"name": name.split(" - ")[0].strip()[:60], "exchange": ex}
    return out


SECTOR_ES = {"Technology": "Tecnología", "Health Care": "Salud", "Finance": "Financiero", "Consumer Discretionary": "Consumo discrecional",
             "Consumer Staples": "Consumo básico", "Industrials": "Industria", "Energy": "Energía", "Utilities": "Utilities",
             "Real Estate": "Inmobiliario", "Basic Materials": "Materiales", "Telecommunications": "Telecomunicaciones",
             "Miscellaneous": "Otros"}


def nasdaq_profiles():
    """Sector, industria y capitalización de todas las acciones de EE. UU. (screener de nasdaq.com, una sola consulta)."""
    url = "https://api.nasdaq.com/api/screener/stocks?tableonly=true&limit=10000&download=true"
    hdr = {"Accept": "application/json, text/plain, */*", "Origin": "https://www.nasdaq.com", "Referer": "https://www.nasdaq.com/"}
    try:
        from curl_cffi import requests as creq
        resp = creq.get(url, headers=hdr, impersonate="chrome", timeout=60)
    except Exception:  # noqa: BLE001
        resp = requests.get(url, headers={**hdr, "User-Agent": "Mozilla/5.0"}, timeout=60)
    rows = resp.json()["data"]["rows"]
    out = {}
    for r in rows:
        sym = str(r.get("symbol", "")).strip().replace("/", "-").replace(".", "-")
        try:
            mc = float(r.get("marketCap") or 0) or None
        except ValueError:
            mc = None
        ind = (r.get("industry") or "").strip()
        sec = (r.get("sector") or "").strip()
        if sym and (ind or sec):
            out[sym] = {"industry": ind or "—", "sector": SECTOR_ES.get(sec, sec or "—"), "mcap": mc}
    U.log(f"  perfiles de nasdaq.com: {len(out)} acciones con sector e industria")
    return out


def add_profiles(cache):
    """Añade sector/industria/capitalización al universo si faltan (se guardan con la copia semanal)."""
    if cache.get("profiles"):
        return cache
    try:
        prof = nasdaq_profiles()
        cache["profiles"] = {tk: prof[tk] for tk in cache["tickers"] if tk in prof}
        with open(UNIVERSE_CACHE, "w") as f:
            json.dump(cache, f, ensure_ascii=False)
    except Exception as e:  # noqa: BLE001
        U.log("  no se pudieron leer los perfiles de nasdaq.com:", e)
        U.WARN.append("Grupos industriales no disponibles hoy (nasdaq.com no respondió).")
    return cache


def liquid_universe():
    """Lista de acciones líquidas; se recalcula si la copia tiene más de 6 días."""
    cache = U.load_json(UNIVERSE_CACHE)
    if cache and (date.today() - date.fromisoformat(cache["date"])).days < 7:
        U.log(f"  universo líquido de la copia del {cache['date']}: {len(cache['tickers'])} acciones")
        return add_profiles(cache)
    U.log("  renovando universo (puede tardar unos minutos)…")
    try:
        syms = listed_symbols()
    except Exception as e:  # noqa: BLE001
        U.log("  no se pudo descargar la lista de valores:", e)
        if cache:
            U.WARN.append("Escáner: no se pudo renovar el universo; se usa la copia anterior.")
            return cache
        raise
    U.log(f"  {len(syms)} acciones cotizadas; midiendo liquidez…")
    px = U.download(list(syms), period="3mo")
    liquid = {}
    for tk, df in px.items():
        df = df.iloc[-50:]
        if len(df) < 30:
            continue
        dv = float((df["close"] * df["volume"]).mean())
        if df["close"].iloc[-1] >= MIN_PRICE and dv >= MIN_DOLLAR_VOL:
            liquid[tk] = syms[tk]
    res = {"date": date.today().isoformat(), "listed": len(syms), "tickers": liquid}
    with open(UNIVERSE_CACHE, "w") as f:
        json.dump(res, f, ensure_ascii=False)
    U.log(f"  universo líquido: {len(liquid)} de {len(syms)}")
    return add_profiles(res)


def weighted_perf(c: pd.Series):
    p = lambda n: c.iloc[-1] / c.iloc[-1 - n] - 1
    return 0.4 * p(63) + 0.2 * p(126) + 0.2 * p(189) + 0.2 * p(252)


def contractions(b: pd.DataFrame):
    b = b.reset_index(drop=True)
    piv, mode, hi_i, lo_i = [], "H", 0, 0
    for i in range(len(b)):
        if mode == "H":
            if b.high[i] >= b.high[hi_i]:
                hi_i = i
            elif b.low[i] <= b.high[hi_i] * 0.95:
                piv.append(("H", hi_i)); mode = "L"; lo_i = i
        else:
            if b.low[i] <= b.low[lo_i]:
                lo_i = i
            elif b.high[i] >= b.low[lo_i] * 1.05:
                piv.append(("L", lo_i)); mode = "H"; hi_i = i
    piv.append(("H", hi_i) if mode == "H" else ("L", lo_i))
    return [round((b.high[a[1]] - b.low[z[1]]) / b.high[a[1]] * 100, 1)
            for a, z in zip(piv, piv[1:]) if a[0] == "H" and z[0] == "L"][-4:]


def analyse(tk, df, rs_rating, as_of):
    df = df[df.index <= as_of]
    c, v = df["close"], df["volume"]
    close = float(c.iloc[-1])
    ma50, ma150, ma200 = c.iloc[-50:].mean(), c.iloc[-150:].mean(), c.iloc[-200:].mean()
    ma200_prev = c.iloc[-222:-22].mean()
    last252 = df.iloc[-252:]
    hi52, lo52 = float(last252["high"].max()), float(last252["low"].min())
    tt = [close > ma150 and close > ma200, ma150 > ma200, ma200 > ma200_prev, ma50 > ma150 and ma50 > ma200,
          close > ma50, close >= lo52 * 1.30, close >= hi52 * 0.75, rs_rating >= 70]
    if not all(tt) or rs_rating < MIN_RS:
        return None

    # base: máximo de las últimas 26 semanas sin contar las 3 últimas sesiones
    win = df.iloc[-130:-3]
    i_hi = int(np.argmax(win["high"].values))
    base_high = float(win["high"].iloc[i_hi])
    base_start = win.index[i_hi]
    base = df[df.index >= base_start]
    base_len = len(base) - 1
    base_low = float(base["low"].min())
    depth = (base_high - base_low) / base_high * 100
    pivot = round(base_high + 0.10, 2)
    dist = (close / pivot - 1) * 100
    if base_len < 15:
        base_kind = "Sin base (en tendencia)"
    elif base_len < 25:
        base_kind = "Base corta (3–5 semanas)"
    elif depth <= 35:
        base_kind = "Base válida"
    else:
        base_kind = "Base demasiado profunda"
    status = ("Extendida" if dist > 5 else "En tendencia (sin base)" if base_len < 15 else
              "En zona de compra" if dist >= 0 else "Cerca de ruptura" if dist >= -5 else "Formando base")
    contr = contractions(base) if base_len >= 10 else []
    avg50v = float(v.iloc[-50:].mean())
    dry = float(v.iloc[-10:].min() / avg50v) if avg50v else 1.0
    dec = len(contr) >= 2 and all(y < x + 1.5 for x, y in zip(contr, contr[1:])) and contr[-1] < contr[0]
    vcp = ("VCP válido" if dec and contr[-1] <= 10 and dry < 0.6 else
           "VCP en formación" if len(contr) >= 2 and contr[-1] < contr[0] else "Sin VCP")
    d50 = df.iloc[-50:]
    up = d50["close"] > d50["close"].shift(1)
    ud = float(d50["volume"][up].sum() / max(1.0, d50["volume"][~up].sum()))
    return dict(ticker=tk, close=round(close, 2), rs_rating=int(rs_rating), hi52=round(hi52, 2),
                from_hi52=round((close / hi52 - 1) * 100, 1), from_lo52=round((close / lo52 - 1) * 100, 1),
                pivot=pivot, dist_pivot=round(dist, 1), status=status, base=base_kind, base_weeks=round(base_len / 5, 1),
                base_depth=round(depth, 1), base_start=base_start.strftime("%Y-%m-%d"), vcp=vcp,
                vcp_contractions=" → ".join(f"{x:.0f}%" for x in contr) if contr else "—", vol_dry=round(dry, 2),
                ud_ratio=round(ud, 2), avg_dollar_vol=round(float((d50["close"] * d50["volume"]).mean()) / 1e6, 1),
                vs_ma50=round((close / ma50 - 1) * 100, 1), chg_day=round((close / c.iloc[-2] - 1) * 100, 2),
                vol_ratio=round(float(v.iloc[-1]) / avg50v, 2) if avg50v else None)


SEC_UA = {"User-Agent": os.environ.get("SEC_USER_AGENT") or "Panel Inversion KIKE 10kike@users.noreply.github.com",
          "Accept-Encoding": "gzip, deflate", "Accept": "application/json"}
_SEC = {}


def sec_cik_map():
    if "map" not in _SEC:
        try:
            resp = requests.get("https://www.sec.gov/files/company_tickers.json", headers=SEC_UA, timeout=30)
            if resp.status_code != 200:
                U.log(f"  SEC respondió {resp.status_code}: {resp.text[:200]!r}")
            j = resp.json()
            _SEC["map"] = {v["ticker"].upper().replace(".", "-"): int(v["cik_str"]) for v in j.values()}
        except Exception as e:  # noqa: BLE001
            U.log("  SEC: no se pudo leer la tabla de tickers:", e)
            U.WARN.append("SEC EDGAR no respondió; crecimiento tomado de Yahoo.")
            _SEC["map"] = {}
    return _SEC["map"]


def _quarterly(facts, tags, unit):
    """Serie trimestral {(año, trimestre): valor} a partir de los 'frames' CYaaaaQn; deriva el Q4 de FY − 9 meses."""
    best = None
    for tag in tags:
        f = facts.get(tag, {}).get("units", {}).get(unit)
        if not f:
            continue
        q, fy = {}, {}
        for e in f:
            fr = e.get("frame", "")
            if fr.startswith("CY") and len(fr) == 8 and fr[6] == "Q":
                q[(int(fr[2:6]), int(fr[7]))] = e["val"]
            elif fr.startswith("CY") and len(fr) == 6:
                fy[int(fr[2:6])] = e["val"]
        for y, v in fy.items():
            if (y, 4) not in q and all((y, k) in q for k in (1, 2, 3)):
                q[(y, 4)] = v - q[(y, 1)] - q[(y, 2)] - q[(y, 3)]
        if q and (best is None or max(q) > max(best)):
            best = q
    return best or {}


def _growth(series):
    if not series:
        return None, None
    last = max(series)
    prev = (last[0] - 1, last[1])
    if prev not in series or series[prev] is None:
        return None, f"{last[0]}T{last[1]}"
    a, b = series[last], series[prev]
    if b <= 0:
        return (None if a <= 0 else 999), f"{last[0]}T{last[1]}"
    return round((a / b - 1) * 100), f"{last[0]}T{last[1]}"


def _yahoo_series(tk):
    """BPA y ventas trimestrales del endpoint de series de Yahoo (no requiere sesión)."""
    try:
        from curl_cffi import requests as creq  # incluido con yfinance; imita a un navegador
        get = lambda u: creq.get(u, impersonate="chrome", timeout=30)
    except Exception:  # noqa: BLE001
        get = lambda u: requests.get(u, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
    now = int(time.time())
    url = (f"https://query2.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/{tk}?symbol={tk}"
           f"&type=quarterlyDilutedEPS,quarterlyBasicEPS,quarterlyTotalRevenue&period1={now - 3 * 365 * 86400}&period2={now}")
    j = get(url).json()
    out = {}
    for res in j.get("timeseries", {}).get("result", []):
        typ = (res.get("meta", {}).get("type") or [None])[0]
        pts = {}
        for e in res.get(typ) or []:
            if e and e.get("reportedValue"):
                d = date.fromisoformat(e["asOfDate"])
                pts[(d.year, (d.month - 1) // 3 + 1)] = e["reportedValue"]["raw"]
        if pts:
            out[typ] = pts
    eps = out.get("quarterlyDilutedEPS") or out.get("quarterlyBasicEPS") or {}
    return eps, out.get("quarterlyTotalRevenue", {})


def fundamentals(row):
    """Crecimiento trimestral de BPA y ventas (SEC EDGAR), sector SIC y capitalización aproximada."""
    tk = row["ticker"]
    row.update(sector="—", industry="—", mcap=None, eps_q=None, sales_q=None, roe=None, next_earnings=None, fq=None)
    cik = sec_cik_map().get(tk)
    if not cik:
        try:
            eps, rev = _yahoo_series(tk)
            row["eps_q"], q1 = _growth(eps)
            row["sales_q"], q2 = _growth(rev)
            row["fq"] = q1 or q2
            row["fund_src"] = "Yahoo"
            if row["eps_q"] is None and row["sales_q"] is None:
                row["fund_note"] = "sin datos trimestrales"
        except Exception as e:  # noqa: BLE001
            row["fund_note"] = f"sin datos ({str(e)[:50]})"
        time.sleep(0.15)
        return row
    row["fund_src"] = "SEC"
    try:
        cf = requests.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json", headers=SEC_UA, timeout=30).json()
        g = cf.get("facts", {}).get("us-gaap", {})
        eps = _quarterly(g, ["EarningsPerShareDiluted", "EarningsPerShareBasic"], "USD/shares")
        rev = _quarterly(g, ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
                             "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet"], "USD")
        row["eps_q"], q1 = _growth(eps)
        row["sales_q"], q2 = _growth(rev)
        row["fq"] = q1 or q2
        sh = cf.get("facts", {}).get("dei", {}).get("EntityCommonStockSharesOutstanding", {}).get("units", {}).get("shares")
        if sh:
            row["mcap"] = round(sorted(sh, key=lambda e: e.get("end", ""))[-1]["val"] * row["close"] / 1e9, 2)
        time.sleep(0.12)
        sub = requests.get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", headers=SEC_UA, timeout=30).json()
        row["industry"] = (sub.get("sicDescription") or "—").title()
        row["sector"] = SIC_SECTOR(sub.get("sic"))
        time.sleep(0.12)
    except Exception as e:  # noqa: BLE001
        row["fund_note"] = f"error SEC: {str(e)[:60]}"
    return row


def SIC_SECTOR(sic):
    try:
        n = int(sic)
    except Exception:  # noqa: BLE001
        return "—"
    for lo, hi, name in [(100, 999, "Agricultura"), (1300, 1399, "Energía"), (1000, 1499, "Minería"), (1500, 1799, "Construcción"),
                         (2000, 2099, "Consumo básico"), (2830, 2836, "Salud"), (2800, 2899, "Materiales"), (2900, 2999, "Energía"),
                         (3570, 3579, "Tecnología"), (3600, 3699, "Tecnología"), (3800, 3899, "Salud"), (2000, 3999, "Industria"),
                         (4000, 4799, "Transporte"), (4800, 4899, "Comunicaciones"), (4900, 4999, "Utilities"),
                         (5000, 5999, "Consumo"), (6000, 6799, "Financiero"), (7370, 7379, "Tecnología"),
                         (8000, 8099, "Salud"), (7000, 8999, "Servicios")]:
        if lo <= n <= hi:
            return name
    return "—"


def earnings_dates(rows, limit=80):
    """Fecha de resultados (Yahoo) solo para las primeras; si Yahoo bloquea, se deja en blanco."""
    fails = 0
    for r in rows[:limit]:
        if fails >= 5:
            break
        try:
            cal = yf.Ticker(r["ticker"]).calendar
            d = cal.get("Earnings Date") if isinstance(cal, dict) else None
            if d:
                d = d[0] if isinstance(d, (list, tuple)) else d
                r["next_earnings"] = pd.Timestamp(d).strftime("%Y-%m-%d")
            fails = 0
        except Exception:  # noqa: BLE001
            fails += 1


def setup_score(r):
    s = 0.35 * r["rs_rating"]
    s += 15 if r["base"] == "Base válida" else 5 if r["base"].startswith("Base corta") else 0
    s += 15 if r["vcp"] == "VCP válido" else 7 if r["vcp"] == "VCP en formación" else 0
    if r["base_weeks"] >= 3:
        s += 15 if -5 <= r["dist_pivot"] <= 5 else 8 if -10 <= r["dist_pivot"] < -5 else 0
    e, sl = r.get("eps_q"), r.get("sales_q")
    s += 12 if e is not None and e >= 25 else 6 if e is not None and e >= 10 else 0
    s += 8 if sl is not None and sl >= 20 else 4 if sl is not None and sl >= 10 else 0
    return round(s)


def main():
    t0 = time.time()
    U.log("Escáner 1/5 Universo")
    uni = liquid_universe()
    tickers = list(uni["tickers"])
    U.log(f"Escáner 2/5 Precios de {len(tickers)} acciones líquidas")
    px = U.download(tickers + ["^GSPC"], period="15mo")
    spx = px.get("^GSPC")
    if spx is None:
        sys.exit("Sin datos del S&P 500: no se actualiza el escáner.")
    as_of = spx.index[-1]
    U.log("Escáner 3/5 RS Rating y Trend Template")
    perf = {}
    for tk in tickers:
        df = px.get(tk)
        if df is None:
            continue
        df = df[df.index <= as_of]
        if len(df) < 253 or df.index[-1] != as_of:
            continue
        perf[tk] = weighted_perf(df["close"])
    s = pd.Series(perf)
    rs = (s.rank(pct=True) * 98 + 1).round().clip(1, 99)
    # ranking de grupos industriales: RS Rating mediano de sus acciones líquidas (mínimo 3)
    prof = uni.get("profiles", {})
    groups = {}
    for tk in perf:
        ind = prof.get(tk, {}).get("industry")
        if ind and ind != "—":
            groups.setdefault(ind, []).append(rs[tk])
    gstats = sorted(((ind, float(np.median(v)), len(v)) for ind, v in groups.items() if len(v) >= 3), key=lambda x: -x[1])
    grank = {ind: (i + 1, med, n) for i, (ind, med, n) in enumerate(gstats)}
    U.log(f"  {len(gstats)} grupos industriales con 3 o más acciones")
    rows, tt_count = [], 0
    for tk in perf:
        r = analyse(tk, px[tk], rs[tk], as_of)
        if r is not None:
            r["company"] = uni["tickers"][tk]["name"]
            r["exchange"] = uni["tickers"][tk]["exchange"]
            p = prof.get(tk, {})
            g = grank.get(p.get("industry"))
            r.update(group=p.get("industry") or "—", group_sector=p.get("sector") or "—",
                     group_rank=g[0] if g else None, group_total=len(gstats), group_rs=round(g[1]) if g else None,
                     group_size=g[2] if g else None, mcap_nq=round(p["mcap"] / 1e9, 2) if p.get("mcap") else None)
            rows.append(r)
    tt_count = sum(1 for tk in perf if _tt_only(px[tk], rs[tk], as_of))
    U.log(f"  {len(perf)} con historia suficiente · {tt_count} cumplen el Trend Template · {len(rows)} con RS ≥ {MIN_RS}")

    U.log(f"Escáner 4/5 Fundamentales de {len(rows)} finalistas (SEC EDGAR)")
    for r in rows:
        fundamentals(r)
    n_eps = sum(1 for r in rows if r['eps_q'] is not None)
    U.log(f"  con BPA: {n_eps} · con ventas: {sum(1 for r in rows if r['sales_q'] is not None)}")
    if rows and n_eps < len(rows) * 0.3:
        U.WARN.append(f"Crecimiento disponible solo para {n_eps} de {len(rows)} finalistas.")
    for r in rows:
        if r.get("mcap") is None and r.get("mcap_nq"):
            r["mcap"] = r["mcap_nq"]
        if r.get("sector") in (None, "—"):
            r["sector"] = r["group_sector"]
        if r.get("industry") in (None, "—"):
            r["industry"] = r["group"]
    rows = [r for r in rows if r.get("mcap") is None or r["mcap"] * 1e9 >= MIN_MCAP]
    rows.sort(key=lambda r: -r["rs_rating"])
    earnings_dates(rows)
    today = as_of.date()
    for r in rows:
        r["score"] = setup_score(r)
        ne = r.get("next_earnings")
        r["earnings_days"] = (date.fromisoformat(ne) - today).days if ne else None

    hist = U.load_json(HISTORY, {}) or {}
    if hist and "first_seen" not in hist:  # formato antiguo: {ticker: fecha}
        hist = {"as_of": max(hist.values()), "first_seen": hist, "new": []}
    as_of_s = as_of.strftime("%Y-%m-%d")
    prev = hist.get("first_seen", {})
    same_day = hist.get("as_of") == as_of_s
    new_list = []
    for r in rows:
        tk = r["ticker"]
        r["first_seen"] = prev.get(tk, as_of_s)
        if not hist:
            r["is_new"] = False
        elif same_day:
            r["is_new"] = tk in hist.get("new", []) or tk not in prev
        else:
            r["is_new"] = tk not in prev
        if r["is_new"]:
            new_list.append(tk)
    with open(HISTORY, "w") as f:
        json.dump({"as_of": as_of_s, "first_seen": {r["ticker"]: r["first_seen"] for r in rows}, "new": new_list},
                  f, ensure_ascii=False, indent=0)
    rows.sort(key=lambda r: (-r["rs_rating"], -r["score"]))
    for i, r in enumerate(rows):
        r["rank"] = i + 1

    U.log("Escáner 5/5 Velas y resumen")
    show = [r["ticker"] for r in rows[:SHOW_PRICES]] + [r["ticker"] for r in rows[SHOW_PRICES:]
                                                         if r["is_new"] or (abs(r["dist_pivot"]) <= 5 and r["base_weeks"] >= 3)]
    prices = []
    for tk in list(dict.fromkeys(show))[:100]:
        df = px[tk][px[tk].index <= as_of]
        m50, m200 = df["close"].rolling(50).mean(), df["close"].rolling(200).mean()
        for d, rr in df.iloc[-126:].iterrows():
            prices.append(dict(ticker=tk, date=d.strftime("%Y-%m-%d"), open=U.r2(rr.open), high=U.r2(rr.high), low=U.r2(rr.low),
                               close=U.r2(rr.close), volume=int(rr.volume) if not pd.isna(rr.volume) else 0,
                               ma50=U.r2(m50.loc[d]), ma200=U.r2(m200.loc[d])))
    summary = [dict(as_of=as_of_s, listed=uni.get("listed"), liquid=len(tickers), analysed=len(perf), trend_template=tt_count,
                    tt_pct=round(tt_count / max(1, len(perf)) * 100, 1), finalists=len(rows),
                    near_pivot=sum(1 for r in rows if -5 <= r["dist_pivot"] <= 5 and r["base_weeks"] >= 3),
                    new_today=sum(1 for r in rows if r["is_new"]), universe_date=uni["date"], warnings=U.WARN,
                    minutes=round((time.time() - t0) / 60, 1))]
    src = f"Universo: Nasdaq Trader; precios: Yahoo Finance; crecimiento: SEC EDGAR o Yahoo; cierre del {as_of_s}"
    U.write("scanner", rows, src)
    U.write("scanner_summary", summary, src)
    U.write("scanner_prices", prices, src)
    U.write("scanner_groups", [dict(rank=r, industry=ind, rs_median=round(med), members=n) for ind, (r, med, n) in grank.items()],
            "Industrias de nasdaq.com; RS Rating mediano de sus acciones líquidas")
    U.log(f"Escáner listo en {summary[0]['minutes']} min.")


def _tt_only(df, rs_rating, as_of):
    df = df[df.index <= as_of]
    c = df["close"]
    close = c.iloc[-1]
    ma50, ma150, ma200 = c.iloc[-50:].mean(), c.iloc[-150:].mean(), c.iloc[-200:].mean()
    ma200_prev = c.iloc[-222:-22].mean()
    last252 = df.iloc[-252:]
    hi52, lo52 = last252["high"].max(), last252["low"].min()
    return bool(close > ma150 and close > ma200 and ma150 > ma200 and ma200 > ma200_prev and ma50 > ma150 and ma50 > ma200
                and close > ma50 and close >= lo52 * 1.30 and close >= hi52 * 0.75 and rs_rating >= 70)


if __name__ == "__main__":
    main()
