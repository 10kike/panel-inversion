"""Escáner de todo el mercado de EE. UU. (CAN SLIM + Minervini).

1. Universo: todas las acciones de Nasdaq, NYSE y AMEX (listas oficiales de Nasdaq Trader), sin ETF ni warrants.
2. Liquidez (se renueva cada semana): precio >= 10 $ y volumen medio >= 5 M$/día.
3. RS Rating 1-99 (percentil de la rentabilidad ponderada 40/20/20/20 frente a todo el universo líquido).
4. Filtro: Trend Template completo (RS Rating >= 70 como 8.º criterio), RS Rating >= 80 y a <= 25% del máximo de 52 semanas.
5. Base, pivot, VCP y volumen de cada finalista; capitalización >= 500 M$.
6. Ficha CAN SLIM: BPA y ventas trimestrales y anuales, ROE y acciones (Yahoo), institucionales (nasdaq.com) y mercado.

Escribe site/data/scanner.json, scanner_summary.json, scanner_prices.json y scanner_groups.json.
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


def analyse(tk, df, rs_rating, as_of, spx_close=None):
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
    # día de ruptura del pivot en las últimas 10 sesiones y su volumen
    bo_date, bo_vol = None, None
    if base_len >= 15:
        last10 = df.iloc[-11:]
        for i in range(len(last10) - 1, 0, -1):
            if last10["close"].iloc[i] > pivot >= last10["close"].iloc[i - 1]:
                bo_date = last10.index[i].strftime("%Y-%m-%d")
                bo_vol = round(float(last10["volume"].iloc[i]) / avg50v, 2) if avg50v else None
                break
    d50 = df.iloc[-50:]
    up = d50["close"] > d50["close"].shift(1)
    ud = float(d50["volume"][up].sum() / max(1.0, d50["volume"][~up].sum()))
    # línea RS (precio / S&P 500): máximo de 52 semanas en las 5 últimas sesiones, y si se adelanta al precio
    rs_hi, rs_lead = False, False
    if spx_close is not None:
        rl = (c / spx_close.reindex(c.index)).dropna()
        if len(rl) >= 200:
            rs_hi = bool(rl.iloc[-5:].max() >= rl.iloc[-252:].max() * 0.999)
            rs_lead = bool(rs_hi and close < hi52 * 0.98)
    # pocket pivot (Kacher y Morales) en las 5 últimas sesiones: sesión alcista con más volumen que cualquier
    # sesión bajista de las 10 anteriores, por encima de la media de 50 y sin alejarse de la de 10
    pp_date, pp_ratio = None, None
    ma10s, ma50s = c.rolling(10).mean(), c.rolling(50).mean()
    for j in range(len(df) - 1, len(df) - 6, -1):
        if c.iloc[j] <= c.iloc[j - 1]:
            continue
        w = df.iloc[j - 10:j]
        dn = w["volume"][w["close"] < w["close"].shift(1).fillna(df["close"].iloc[j - 11])]
        mx = float(dn.max()) if len(dn) else 0.0
        if mx > 0 and v.iloc[j] > mx and c.iloc[j] > ma50s.iloc[j] and df["low"].iloc[j] <= ma10s.iloc[j] * 1.02:
            pp_date, pp_ratio = df.index[j].strftime("%Y-%m-%d"), round(float(v.iloc[j]) / mx, 2)
            break
    return dict(rs_line_high=rs_hi, rs_line_lead=rs_lead, pocket_pivot=pp_date, pocket_ratio=pp_ratio,
                ticker=tk, close=round(close, 2), rs_rating=int(rs_rating), hi52=round(hi52, 2),
                from_hi52=round((close / hi52 - 1) * 100, 1), from_lo52=round((close / lo52 - 1) * 100, 1),
                pivot=pivot, dist_pivot=round(dist, 1), status=status, base=base_kind, base_weeks=round(base_len / 5, 1),
                base_depth=round(depth, 1), base_start=base_start.strftime("%Y-%m-%d"), vcp=vcp,
                vcp_contractions=" → ".join(f"{x:.0f}%" for x in contr) if contr else "—", vol_dry=round(dry, 2),
                ud_ratio=round(ud, 2), avg_dollar_vol=round(float((d50["close"] * d50["volume"]).mean()) / 1e6, 1),
                vs_ma50=round((close / ma50 - 1) * 100, 1), chg_day=round((close / c.iloc[-2] - 1) * 100, 2),
                vol_ratio=round(float(v.iloc[-1]) / avg50v, 2) if avg50v else None,
                breakout_date=bo_date, breakout_vol=bo_vol, near_high=bool(close >= hi52 * 0.97))


def _http_get(url, headers=None):
    try:
        from curl_cffi import requests as creq  # incluido con yfinance; imita a un navegador
        return creq.get(url, headers=headers, impersonate="chrome", timeout=12)
    except ImportError:
        return requests.get(url, headers={**(headers or {}), "User-Agent": "Mozilla/5.0"}, timeout=12)


YF_QUARTER = ["quarterlyDilutedEPS", "quarterlyBasicEPS", "quarterlyTotalRevenue"]
YF_OTHER = ["annualDilutedEPS", "annualBasicEPS", "annualTotalRevenue", "annualNetIncome", "annualStockholdersEquity",
            "quarterlyDilutedAverageShares"]


def _yahoo_series(tk, types, years):
    now = int(time.time())
    url = (f"https://query2.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/{tk}?symbol={tk}"
           f"&type={','.join(types)}&period1={now - years * 365 * 86400}&period2={now}")
    j = _http_get(url).json()
    out = {}
    for res in j.get("timeseries", {}).get("result", []):
        typ = (res.get("meta", {}).get("type") or [None])[0]
        if not typ:
            continue
        pts = {}
        for e in res.get(typ) or []:
            if e and e.get("reportedValue"):
                d = date.fromisoformat(e["asOfDate"])
                key = (d.year, (d.month - 1) // 3 + 1) if typ.startswith("quarterly") else d.year
                pts[key] = e["reportedValue"]["raw"]
        if pts:
            out[typ] = pts
    return out


TYPES_SEEN = {}
FAILS = {"yahoo": 0, "nasdaq": 0, "sa": 0}
SA_ERR = []
MAX_FAILS = 15   # tras 15 fallos seguidos se deja de consultar esa fuente (evita que el proceso se alargue)


def _yahoo_fund(tk):
    """Series de Yahoo (endpoint de series, no requiere sesión): trimestrales en una consulta y anuales en otra."""
    if FAILS["yahoo"] >= MAX_FAILS:
        raise RuntimeError("Yahoo no responde")
    try:
        out = _yahoo_series(tk, YF_QUARTER, 3)
        try:
            out.update(_yahoo_series(tk, YF_OTHER, 5))
        except Exception:  # noqa: BLE001
            pass
    except Exception:
        FAILS["yahoo"] += 1
        raise
    FAILS["yahoo"] = 0 if out else FAILS["yahoo"] + 1
    for k in out:
        TYPES_SEEN[k] = TYPES_SEEN.get(k, 0) + 1
    return out


def _yoy_list(series, n=3):
    """Crecimiento interanual de los n últimos trimestres (el más reciente primero)."""
    out = []
    for k in sorted(series, reverse=True)[:n]:
        prev = (k[0] - 1, k[1])
        if prev not in series:
            break
        a, b = series[k], series[prev]
        g = (None if a <= 0 else 999) if b <= 0 else round((a / b - 1) * 100)
        out.append({"q": f"{k[0]}T{k[1]}", "g": g})
    return out


def _annual_growth(series, n=3):
    out = []
    for y in sorted(series, reverse=True)[:n]:
        if y - 1 not in series:
            break
        a, b = series[y], series[y - 1]
        out.append({"y": y, "g": (None if a <= 0 else 999) if b <= 0 else round((a / b - 1) * 100)})
    return out


def _growth(series):
    """Crecimiento del último trimestre frente al mismo del año anterior."""
    lst = _yoy_list(series, 1)
    return (lst[0]["g"], lst[0]["q"]) if lst else (None, None)


MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def _num(x):
    t = str(x).replace(",", "").replace("$", "").replace("%", "").strip()
    if t in ("", "-", "—", "nan", "None") or not any(ch.isdigit() for ch in t):
        return None
    if t.startswith("(") and t.endswith(")"):
        t = "-" + t[1:-1]
    try:
        return float(t)
    except ValueError:
        return None


def _devalue(data):
    """Reconstruye el formato compacto de SvelteKit (cada valor es un índice dentro de una lista plana)."""
    memo = {}

    def h(i):
        if not isinstance(i, int) or i < 0:
            return None
        if i in memo:
            return memo[i]
        v = data[i]
        if isinstance(v, dict):
            out = {}
            memo[i] = out
            for k, j in v.items():
                out[k] = h(j)
            return out
        if isinstance(v, list):
            if v and isinstance(v[0], str):
                return v[1] if len(v) > 1 and v[0] == "Date" else None
            out = []
            memo[i] = out
            out.extend(h(j) for j in v)
            return out
        return v
    return h(0)


def _find_cols(obj, depth=0):
    """Busca el diccionario de columnas paralelas que contiene datekey y epsdil o revenue."""
    if depth > 8:
        return None
    if isinstance(obj, dict):
        if "datekey" in obj and ("epsdil" in obj or "revenue" in obj):
            return obj
        for v in obj.values():
            r = _find_cols(v, depth + 1)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = _find_cols(v, depth + 1)
            if r is not None:
                return r
    return None


def _sa_quarters(tk):
    """BPA diluido, ventas y acciones por trimestre fiscal (stockanalysis.com, hasta 5 años).

    Devuelve {"eps": {(año_fiscal, trimestre): valor}, "rev": {...}, "shares": {...}, "label": {(af, t): "oct-26"}}.
    """
    if FAILS["sa"] >= MAX_FAILS:
        raise RuntimeError("stockanalysis.com no responde")
    base = f"https://stockanalysis.com/stocks/{tk.lower().replace('-', '.')}/financials"
    try:
        cols, last_err = None, "sin columnas de datos"
        # desde dic-2026 la cuenta de resultados tiene su propia dirección; la antigua queda de reserva
        for url in (base + "/income-statement/__data.json?p=quarterly", base + "/__data.json?p=quarterly"):
            resp = _http_get(url, {"Accept": "application/json, text/plain, */*", "Accept-Language": "en-US,en;q=0.9"})
            if resp.status_code != 200:
                last_err = f"HTTP {resp.status_code}"
                continue
            for node in resp.json().get("nodes") or []:
                if isinstance(node, dict) and isinstance(node.get("data"), list) and node["data"]:
                    cols = _find_cols(_devalue(node["data"]))
                    if cols is not None:
                        break
            if cols is not None:
                break
        if cols is None:
            raise RuntimeError(last_err)
    except Exception:
        FAILS["sa"] += 1
        raise
    fq, fy, dk = cols.get("fiscalQuarter") or [], cols.get("fiscalYear") or [], cols.get("datekey") or []
    keys = []
    for i in range(len(dk)):
        try:
            q = int(str(fq[i]).upper().replace("Q", "").strip())
            y = int(str(fy[i]).strip()[:4])
        except (ValueError, IndexError, TypeError):
            keys.append(None)
            continue
        keys.append((y, q) if 1 <= q <= 4 else None)
    labels = {}
    for i, k in enumerate(keys):
        if k is None:
            continue
        d = str(dk[i])
        labels[k] = f"{MESES[int(d[5:7]) - 1]}-{d[2:4]}" if len(d) >= 7 and d[4] == "-" and d[5:7].isdigit() else f"T{k[1]} FY{k[0]}"
    sh_key = next((k for k in cols if k.startswith("shares") and "dil" in k), None) or next((k for k in cols if k.startswith("shares")), None)

    def series(name):
        vals = cols.get(name) or []
        out = {}
        for i, k in enumerate(keys):
            if k is not None and i < len(vals):
                v = _num(vals[i]) if vals[i] is not None else None
                if v is not None:
                    out[k] = v
        return out
    out = {"eps": series("epsdil") or series("eps"), "rev": series("revenue"), "shares": series(sh_key) if sh_key else {},
           "label": labels}
    if not out["eps"] and not out["rev"]:
        FAILS["sa"] += 1
        raise RuntimeError(f"columnas sin datos: {', '.join(list(cols)[:8])}")
    FAILS["sa"] = 0
    return out


def _fiscal_years(series):
    """Suma por año fiscal (solo años con los 4 trimestres)."""
    by = {}
    for (fy, q), v in series.items():
        by.setdefault(fy, {})[q] = v
    return {fy: sum(qs.values()) for fy, qs in by.items() if len(qs) == 4}


def _relabel(hist, labels):
    for h in hist:
        fy, q = int(h["q"].split("T")[0]), int(h["q"].split("T")[1])
        h["q"] = labels.get((fy, q), h["q"])
    return hist


def fundamentals(row):
    """C y A de CAN SLIM: BPA y ventas trimestrales (3 trimestres a/a), BPA anual, ROE y acciones en circulación.

    BPA, ventas y acciones: stockanalysis.com (trimestres fiscales). ROE y ventas de reserva: Yahoo.
    """
    tk = row["ticker"]
    row.update(eps_q=None, sales_q=None, roe=None, next_earnings=None, fq=None, eps_hist=[], sales_hist=[],
               eps_annual=[], eps_accel=False, sales_accel=False, shares_chg=None)
    notes = []
    sa = None
    try:
        sa = _sa_quarters(tk)
    except Exception as e:  # noqa: BLE001
        notes.append(f"stockanalysis: {str(e)[:40]}")
        if not SA_ERR:
            SA_ERR.append(f"{tk}: {str(e)[:80]}")
    f = {}
    try:
        f = _yahoo_fund(tk)
    except Exception as e:  # noqa: BLE001
        notes.append(f"Yahoo: {str(e)[:40]}")
    eh, sh = [], []
    if sa:
        eh = _relabel(_yoy_list(sa["eps"]), sa["label"])
        sh = _relabel(_yoy_list(sa["rev"]), sa["label"])
        row["eps_annual"] = [{"y": f"FY{x['y']}", "g": x["g"]} for x in _annual_growth(_fiscal_years(sa["eps"]))]
        shs = sa["shares"]
        if len(shs) >= 5:
            ks = sorted(shs)
            if shs[ks[-5]]:
                row["shares_chg"] = round((shs[ks[-1]] / shs[ks[-5]] - 1) * 100, 1)
    if not sh:
        sh = _yoy_list(f.get("quarterlyTotalRevenue", {}))
    if not eh:
        eh = _yoy_list(f.get("quarterlyDilutedEPS") or f.get("quarterlyBasicEPS") or {})
    if not row["eps_annual"]:
        row["eps_annual"] = _annual_growth(f.get("annualDilutedEPS") or f.get("annualBasicEPS") or {})
    row["eps_hist"], row["sales_hist"] = eh, sh
    if eh:
        row["eps_q"], row["fq"] = eh[0]["g"], eh[0]["q"]
    if sh:
        row["sales_q"] = sh[0]["g"]
        row["fq"] = row["fq"] or sh[0]["q"]

    def acc(h):
        gs = [x["g"] for x in h]
        return len(gs) >= 2 and all(g is not None for g in gs) and all(gs[i] > gs[i + 1] for i in range(len(gs) - 1))
    row["eps_accel"], row["sales_accel"] = acc(eh), acc(sh)
    ni, eq = f.get("annualNetIncome", {}), f.get("annualStockholdersEquity", {})
    if ni and eq:
        y = max(ni)
        e1, e0 = eq.get(y), eq.get(y - 1)
        base = (e1 + e0) / 2 if e1 and e0 else e1
        if base and base > 0:
            row["roe"] = round(ni[y] / base * 100)
    if row["shares_chg"] is None:
        shs = f.get("quarterlyDilutedAverageShares", {})
        if len(shs) >= 5:
            ks = sorted(shs)
            row["shares_chg"] = round((shs[ks[-1]] / shs[ks[-5]] - 1) * 100, 1)
    if not eh and not sh:
        notes.append("sin datos trimestrales")
    if notes:
        row["fund_note"] = "; ".join(notes)
    time.sleep(0.3)
    return row


def institutions(row):
    """I de CAN SLIM: propiedad institucional y cambios de posiciones (nasdaq.com, último trimestre de informes 13F)."""
    tk = row["ticker"]
    row.update(inst_pct=None, inst_holders=None, inst_increased=None, inst_decreased=None, inst_new=None, inst_soldout=None)
    if FAILS["nasdaq"] >= MAX_FAILS:
        row["inst_note"] = "nasdaq.com no responde"
        return row
    try:
        url = (f"https://api.nasdaq.com/api/company/{tk.replace('-', '.')}/institutional-holdings"
               f"?limit=1&type=TOTAL&sortColumn=marketValue")
        j = _http_get(url, {"Accept": "application/json, text/plain, */*", "Origin": "https://www.nasdaq.com",
                            "Referer": "https://www.nasdaq.com/"}).json()
        d = j.get("data") or {}

        def num(x):
            t = str(x).replace(",", "").replace("%", "").replace("$", "").strip()
            return float(t) if t else float("nan")
        osum = d.get("ownershipSummary") or {}
        pct = (osum.get("SharesOutstandingPCT") or {}).get("value")
        if pct not in (None, ""):
            row["inst_pct"] = round(num(pct), 1)

        def rows_of(block):
            b = d.get(block) or {}
            return (b.get("rows") or []) if isinstance(b, dict) else []
        held = 0
        for r in rows_of("activePositions") + rows_of("newSoldOutPositions"):
            name = str(r.get("positions", "")).lower()
            try:
                h = int(num(r.get("holders")))
            except Exception:  # noqa: BLE001
                continue
            if "increased" in name:
                row["inst_increased"] = h
            elif "decreased" in name:
                row["inst_decreased"] = h
            elif "held" in name:
                held = h
            elif "new" in name:
                row["inst_new"] = h
            elif "sold" in name:
                row["inst_soldout"] = h
        if row["inst_increased"] is not None:
            row["inst_holders"] = (row["inst_increased"] or 0) + (row["inst_decreased"] or 0) + held
            FAILS["nasdaq"] = 0
        else:
            FAILS["nasdaq"] += 1
    except Exception as e:  # noqa: BLE001
        FAILS["nasdaq"] += 1
        row["inst_note"] = f"sin datos ({str(e)[:40]})"
    time.sleep(0.25)
    return row


def canslim(r, market_score):
    """Veredicto por letra: 1 = cumple, 0,5 = a medias, 0 = no cumple, None = sin datos."""
    v, why = {}, {}
    e, sl = r.get("eps_q"), r.get("sales_q")
    if e is None:
        v["C"], why["C"] = None, "sin datos trimestrales"
    else:
        gs = [x["g"] for x in (r.get("eps_hist") or [])]
        strong = lambda g: g is not None and g >= 25
        two = len(gs) >= 2 and strong(gs[0]) and strong(gs[1])
        accel = bool(r.get("eps_accel")) and strong(gs[0] if gs else None)
        eok = two or accel
        sok = (sl is not None and sl >= 20) or (bool(r.get("sales_accel")) and sl is not None and sl > 0)
        v["C"] = 1 if eok and sok else 0.5 if eok or strong(e) or (e >= 10 and r.get("eps_accel")) else 0
        why["C"] = ("BPA " + ("2 trimestres seguidos ≥ 25%" if two else "acelerando" if accel else
                              "solo el último trimestre ≥ 25%" if strong(e) else "< 25%") +
                    ("; ventas " + ("≥ 20% o acelerando" if sok else "< 20% sin acelerar") if sl is not None else "; ventas sin dato"))
    ann, roe = r.get("eps_annual") or [], r.get("roe")
    if not ann and roe is None:
        v["A"], why["A"] = None, "sin datos anuales"
    else:
        gs = [x["g"] for x in ann if x["g"] is not None]
        aok = (len(gs) >= 2 and all(g >= 25 for g in gs[:3])) or (len(gs) == 1 and gs[0] >= 25)
        rok = roe is not None and roe >= 17
        v["A"] = 1 if aok and rok else 0.5 if aok or rok else 0
        why["A"] = ("BPA anual " + ("≥ 25%" if aok else "< 25% o irregular") + "; ROE " +
                    (f"{roe}%" if roe is not None else "sin dato"))
    st = r["status"]
    if st == "En zona de compra":
        v["N"] = 1 if (r.get("breakout_vol") or 0) >= 1.4 or r["vcp"] == "VCP válido" else 0.5
        why["N"] = "rompiendo el pivot" + (f" con volumen {r['breakout_vol']}× la media" if r.get("breakout_vol") else "")
    elif st == "Cerca de ruptura":
        v["N"], why["N"] = 0.5, "a menos del 5% del pivot: aún no ha roto"
    elif r.get("near_high"):
        v["N"], why["N"] = 0.5, "en máximos, pero sin base reciente o ya extendida"
    else:
        v["N"], why["N"] = 0, "lejos del pivot y de máximos"
    if r.get("pocket_pivot") and v["N"] == 0:
        v["N"], why["N"] = 0.5, "pocket pivot dentro de la base (entrada temprana)"
    elif r.get("pocket_pivot"):
        why["N"] += "; pocket pivot reciente"
    ud = r["ud_ratio"]
    v["S"] = 1 if ud >= 1.2 and (r.get("vol_dry", 1) < 0.6 or (r.get("breakout_vol") or 0) >= 1.4) else 0.5 if ud >= 1.0 else 0
    why["S"] = f"volumen alza/baja {ud}" + (f"; acciones en circulación {r['shares_chg']:+.1f}% en un año"
                                            if r.get("shares_chg") is not None else "")
    gpct = r["group_rank"] / r["group_total"] if r.get("group_rank") and r.get("group_total") else None
    v["L"] = 1 if r["rs_rating"] >= 80 and gpct is not None and gpct <= 0.5 else 0.5
    why["L"] = (f"RS {r['rs_rating']}" + (f"; grupo #{r['group_rank']} de {r['group_total']}" if gpct is not None else "; grupo sin clasificar") +
                ("; línea RS en máximos antes que el precio" if r.get("rs_line_lead") else "; línea RS en máximos" if r.get("rs_line_high") else ""))
    inc, dec = r.get("inst_increased"), r.get("inst_decreased")
    if inc is None or dec is None:
        v["I"], why["I"] = None, "sin datos de institucionales"
    else:
        more = inc > dec
        net_new = (r.get("inst_new") or 0) >= (r.get("inst_soldout") or 0)
        pct = r.get("inst_pct")
        sane = pct is None or 10 <= pct <= 95
        v["I"] = 1 if more and net_new and sane else 0.5 if more or net_new else 0
        why["I"] = (f"{pct}% en manos de instituciones; " if pct is not None else "") + f"{inc} aumentan y {dec} reducen posición"
    v["M"] = 1 if market_score >= 67 else 0.5 if market_score >= 34 else 0
    why["M"] = f"aguja del mercado {market_score}/100"
    stock = [v[k] for k in "CANSLI"]
    r["cs"] = v
    r["cs_why"] = why
    r["cs_score"] = round(sum(x for x in stock if x is not None), 1)
    r["cs_known"] = sum(1 for x in stock if x is not None)
    return r


def _find_key(obj, key, depth=0):
    if depth > 10:
        return None
    if isinstance(obj, dict):
        if key in obj and obj[key]:
            return obj[key]
        for v in obj.values():
            r = _find_key(v, key, depth + 1)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = _find_key(v, key, depth + 1)
            if r is not None:
                return r
    return None


def earnings_dates(rows, today):
    """Próxima presentación de resultados (stockanalysis.com). Si solo publica la última, se estima sumando trimestres."""
    fails = 0
    for r in rows:
        r["next_earnings"], r["earnings_est"] = None, False
        if fails >= MAX_FAILS:
            continue
        try:
            url = f"https://stockanalysis.com/stocks/{r['ticker'].lower().replace('-', '.')}/__data.json"
            resp = _http_get(url, {"Accept": "application/json, text/plain, */*"})
            if resp.status_code != 200:
                raise RuntimeError(f"HTTP {resp.status_code}")
            raw = None
            for node in resp.json().get("nodes") or []:
                if isinstance(node, dict) and isinstance(node.get("data"), list) and node["data"]:
                    raw = _find_key(_devalue(node["data"]), "earningsDate")
                    if raw:
                        break
            fails = 0
            if not raw:
                continue
            d = datetime.strptime(str(raw).split("(")[0].strip().replace(".", ""), "%b %d, %Y").date()
            est = d < today
            while d < today:
                d = date.fromordinal(d.toordinal() + 91)
            r["next_earnings"], r["earnings_est"] = d.isoformat(), est
        except Exception:  # noqa: BLE001
            fails += 1
        time.sleep(0.2)


def setup_score(r):
    s = 0.35 * r["rs_rating"]
    s += 15 if r["base"] == "Base válida" else 5 if r["base"].startswith("Base corta") else 0
    s += 15 if r["vcp"] == "VCP válido" else 7 if r["vcp"] == "VCP en formación" else 0
    if r["base_weeks"] >= 3:
        s += 15 if -5 <= r["dist_pivot"] <= 5 else 8 if -10 <= r["dist_pivot"] < -5 else 0
    e, sl = r.get("eps_q"), r.get("sales_q")
    s += 12 if e is not None and e >= 25 else 6 if e is not None and e >= 10 else 0
    s += 8 if sl is not None and sl >= 20 else 4 if sl is not None and sl >= 10 else 0
    s += 8 if r.get("rs_line_lead") else 4 if r.get("rs_line_high") else 0
    s += 5 if r.get("pocket_pivot") else 0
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
    # el mismo ranking de hace 4 semanas (20 sesiones), para ver qué grupos suben o bajan puestos
    perf_prev = {}
    for tk in perf:
        cc = px[tk]["close"]
        cc = cc[cc.index <= as_of].iloc[:-20]
        if len(cc) >= 253:
            perf_prev[tk] = weighted_perf(cc)
    gprev = {}
    if perf_prev:
        rs_prev = (pd.Series(perf_prev).rank(pct=True) * 98 + 1).round().clip(1, 99)
        gp = {}
        for tk in perf_prev:
            ind = prof.get(tk, {}).get("industry")
            if ind and ind != "—":
                gp.setdefault(ind, []).append(rs_prev[tk])
        gps = sorted(((ind, float(np.median(v))) for ind, v in gp.items() if len(v) >= 3), key=lambda x: -x[1])
        gprev = {ind: i + 1 for i, (ind, _) in enumerate(gps)}
    U.log(f"  {len(gstats)} grupos industriales con 3 o más acciones")
    rows, tt_count = [], 0
    for tk in perf:
        r = analyse(tk, px[tk], rs[tk], as_of, spx["close"])
        if r is not None:
            r["company"] = uni["tickers"][tk]["name"]
            r["exchange"] = uni["tickers"][tk]["exchange"]
            p = prof.get(tk, {})
            g = grank.get(p.get("industry"))
            r.update(group=p.get("industry") or "—", group_sector=p.get("sector") or "—",
                     group_rank=g[0] if g else None, group_total=len(gstats), group_rs=round(g[1]) if g else None,
                     group_size=g[2] if g else None,
                     group_rank_chg=(gprev[p.get("industry")] - g[0]) if g and p.get("industry") in gprev else None, mcap_nq=round(p["mcap"] / 1e9, 2) if p.get("mcap") else None)
            rows.append(r)
    tt_count = sum(1 for tk in perf if _tt_only(px[tk], rs[tk], as_of))
    U.log(f"  {len(perf)} con historia suficiente · {tt_count} cumplen el Trend Template · {len(rows)} con RS ≥ {MIN_RS}")

    U.log(f"Escáner 4/5 CAN SLIM de {len(rows)} finalistas (Yahoo y nasdaq.com)")
    for r in rows:
        fundamentals(r)
        institutions(r)
    U.log(f"  series de Yahoo recibidas: {TYPES_SEEN}")
    n_eps = sum(1 for r in rows if r['eps_q'] is not None)
    U.log(f"  con BPA: {n_eps} · con ventas: {sum(1 for r in rows if r['sales_q'] is not None)}")
    n_sa = sum(1 for r in rows if "stockanalysis" not in (r.get("fund_note") or ""))
    U.log(f"  con datos de stockanalysis.com: {n_sa}")
    if rows and (n_eps < len(rows) * 0.3 or n_sa < len(rows) * 0.5):
        U.WARN.append(f"BPA disponible para {n_eps} de {len(rows)} finalistas (historia larga de stockanalysis.com: {n_sa}). "
                      f"Primer error de stockanalysis.com: {SA_ERR[0] if SA_ERR else 'ninguno'}")
    for r in rows:
        if r.get("mcap") is None and r.get("mcap_nq"):
            r["mcap"] = r["mcap_nq"]
        if r.get("sector") in (None, "—"):
            r["sector"] = r["group_sector"]
        if r.get("industry") in (None, "—"):
            r["industry"] = r["group"]
    rows = [r for r in rows if r.get("mcap") is None or r["mcap"] * 1e9 >= MIN_MCAP]
    rows.sort(key=lambda r: -r["rs_rating"])
    today = as_of.date()
    earnings_dates(rows, today)
    U.log(f"  con fecha de resultados: {sum(1 for r in rows if r.get('next_earnings'))}")
    mk = U.load_json(os.path.join(U.OUT, "market.json"), {"rows": []}).get("rows", [])
    market_score = min((m["score"] for m in mk), default=50)
    U.log(f"  con institucionales: {sum(1 for r in rows if r.get('inst_increased') is not None)} · "
          f"con BPA anual: {sum(1 for r in rows if r.get('eps_annual'))} · con ROE: {sum(1 for r in rows if r.get('roe') is not None)}")
    for r in rows:
        canslim(r, market_score)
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
    src = f"Universo: Nasdaq Trader; precios: Yahoo Finance; BPA, ventas y fechas de resultados: stockanalysis.com y Yahoo; institucionales: nasdaq.com; cierre del {as_of_s}"
    U.write("scanner", rows, src)
    U.write("scanner_summary", summary, src)
    U.write("scanner_prices", prices, src)
    U.write("scanner_ibd", ibd_check(uni, perf, rs, px, rows, as_of),
            "Candidatos de config/candidates.json comparados con el escáner")
    U.write("scanner_groups", [dict(rank=r, industry=ind, rs_median=round(med), members=n, rank_4w=gprev.get(ind),
                                    chg_4w=(gprev[ind] - r) if ind in gprev else None) for ind, (r, med, n) in grank.items()],
            "Industrias de nasdaq.com; RS Rating mediano de sus acciones líquidas")
    U.log(f"Escáner listo en {summary[0]['minutes']} min.")


TT_LABELS = ["precio sobre MM150 y MM200", "MM150 sobre MM200", "MM200 subiendo", "MM50 sobre MM150 y MM200",
             "precio sobre MM50", "30% o más sobre el mínimo de 52 semanas", "a menos del 25% del máximo de 52 semanas",
             "RS Rating 70 o más"]


def _tt_parts(df, rs_rating, as_of):
    df = df[df.index <= as_of]
    c = df["close"]
    close = c.iloc[-1]
    ma50, ma150, ma200 = c.iloc[-50:].mean(), c.iloc[-150:].mean(), c.iloc[-200:].mean()
    ma200_prev = c.iloc[-222:-22].mean()
    last252 = df.iloc[-252:]
    hi52, lo52 = last252["high"].max(), last252["low"].min()
    return [bool(close > ma150 and close > ma200), bool(ma150 > ma200), bool(ma200 > ma200_prev),
            bool(ma50 > ma150 and ma50 > ma200), bool(close > ma50), bool(close >= lo52 * 1.30),
            bool(close >= hi52 * 0.75), bool(rs_rating >= 70)]


def _tt_only(df, rs_rating, as_of):
    return all(_tt_parts(df, rs_rating, as_of))


def ibd_check(uni, perf, rs, px, rows, as_of):
    """Para cada candidato del apartado 5 (lista inspirada en el IBD 50): ¿sale también en el escáner? Y si no, por qué."""
    cands = (U.load_json(os.path.join(U.CFG, "candidates.json"), {}) or {}).get("candidates", [])
    final = {r["ticker"]: r for r in rows}
    out = []
    for c in cands:
        tk = c["ticker"]
        d = dict(ticker=tk, company=c.get("company", ""), in_scanner=tk in final, rs_rating=None, tt_pass=None,
                 tt_fail=[], reason="", scan_rank=None, cs_score=None, status=None)
        if tk in final:
            r = final[tk]
            d.update(rs_rating=r["rs_rating"], tt_pass=8, scan_rank=r["rank"], cs_score=r.get("cs_score"), status=r["status"],
                     reason="sale en el escáner")
        elif tk not in uni["tickers"]:
            d["reason"] = "fuera del universo líquido (precio < 10 $ o menos de 5 M$ negociados al día)"
        elif tk not in perf:
            d["reason"] = "sin un año de cotización o sin dato del último cierre"
        else:
            parts = _tt_parts(px[tk], rs[tk], as_of)
            d.update(rs_rating=int(rs[tk]), tt_pass=sum(parts), tt_fail=[TT_LABELS[i] for i, ok in enumerate(parts) if not ok])
            if d["tt_fail"]:
                d["reason"] = f"no cumple el Trend Template ({sum(parts)} de 8)"
            elif rs[tk] < MIN_RS:
                d["reason"] = f"RS Rating {int(rs[tk])}, por debajo de {MIN_RS}"
            else:
                d["reason"] = "capitalización por debajo de 500 M$"
        out.append(d)
    return out


if __name__ == "__main__":
    main()
