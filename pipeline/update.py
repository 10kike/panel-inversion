"""Actualiza todos los datos del Panel de inversión de KIKE.

Descarga precios diarios (Yahoo Finance vía yfinance), recalcula la lectura de mercado
(días de distribución, intento de rally/FTD, aguja), amplitud del S&P 500 y del Nasdaq 100,
sectores, ranking de industrias y candidatos (CAN SLIM + Minervini) y escribe site/data/*.json.

Uso:  python pipeline/update.py
Config: config/candidates.json y config/agenda.json (se editan a mano).
"""
from __future__ import annotations

import io
import json
import math
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd
import requests
import yfinance as yf

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(ROOT, "config")
OUT = os.path.join(ROOT, "site", "data")
os.makedirs(OUT, exist_ok=True)

INDICES = {"^GSPC": ("spx", "S&P 500"), "^NDX": ("ndx", "Nasdaq 100"), "^DJI": ("dji", "Dow Jones"), "^RUT": ("rut", "Russell 2000")}
ETF_NAMES = {"XLK": "Tecnología", "XLF": "Financiero", "XLV": "Salud", "XLE": "Energía", "XLI": "Industrial",
             "XLY": "Consumo discrecional", "XLP": "Consumo básico", "XLU": "Utilities", "XLB": "Materiales",
             "XLRE": "Inmobiliario", "XLC": "Comunicaciones"}
MES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
try:
    yf.set_tz_cache_location(os.path.join(os.environ.get("RUNNER_TEMP", "/tmp"), "yf-cache"))
except Exception:  # noqa: BLE001
    pass
UA = {"User-Agent": "Mozilla/5.0 (panel-inversion; GitHub Actions)"}
WARN: list[str] = []


# ------------------------------------------------------------------ utilidades
def log(*a):
    print(*a, flush=True)


def es(v, d=2):
    t = f"{v:,.{d}f}"
    return t.replace(",", "X").replace(".", ",").replace("X", ".")


def fd(iso):
    d = date.fromisoformat(iso)
    return f"{d.day}-{MES[d.month - 1]}"


def r1(v):
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else round(float(v), 1)


def r2(v):
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else round(float(v), 2)


def write(name, rows, source):
    with open(os.path.join(OUT, name + ".json"), "w") as f:
        json.dump({"rows": rows, "meta": [{"label": "Fuente", "value": source}]}, f, ensure_ascii=False, separators=(",", ":"),
                  default=lambda o: o.item() if hasattr(o, "item") else str(o))
    log(f"  {name}.json: {len(rows)} filas")


def load_json(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return default


def download(tickers, period="2y", tries=3):
    """Devuelve {ticker: DataFrame(open, high, low, close, volume)} con índice de fechas."""
    tickers = list(dict.fromkeys(tickers))
    res = {}
    pending = tickers
    for attempt in range(tries):
        if not pending:
            break
        for i in range(0, len(pending), 150):
            chunk = pending[i:i + 150]
            try:
                df = yf.download(chunk, period=period, interval="1d", auto_adjust=False, group_by="ticker",
                                 threads=True, progress=False)
            except Exception as e:  # noqa: BLE001
                log("  error de descarga:", e)
                continue
            for tk in chunk:
                try:
                    sub = df[tk] if isinstance(df.columns, pd.MultiIndex) else df
                    sub = sub.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]].dropna(subset=["close"])
                    if len(sub) > 5:
                        sub.index = pd.to_datetime(sub.index).tz_localize(None)
                        res[tk] = sub
                except Exception:
                    pass
        pending = [t for t in tickers if t not in res]
        if pending and attempt < tries - 1:
            log(f"  reintento para {len(pending)} valores…")
            time.sleep(5 * (attempt + 1))
    if pending:
        log(f"  sin datos para {len(pending)}: {pending[:15]}")
    return res


def sma(s: pd.Series, n):
    return s.rolling(n).mean()


# ------------------------------------------------------------------ universo (miembros S&P 500 y Nasdaq 100)
def universe():
    cache = os.path.join(CFG, "universe.json")
    out = {}
    sources = [("spx", "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"),
               ("ndx", "https://en.wikipedia.org/wiki/List_of_NASDAQ-100_companies"),
               ("ndx", "https://en.wikipedia.org/wiki/List_of_Nasdaq-100_companies"),
               ("ndx", "https://en.wikipedia.org/wiki/Nasdaq-100"),
               ("ndx", "https://stockanalysis.com/list/nasdaq-100-stocks/")]
    for key, url in sources:
        if key in out:
            continue
        try:
            html = requests.get(url, headers=UA, timeout=30).text
            tables = pd.read_html(io.StringIO(html), flavor="lxml")
            for t in tables:  # aplanar cabeceras de varios niveles
                t.columns = [" ".join(map(str, c)) if isinstance(c, tuple) else str(c) for c in t.columns]
            tick = lambda t: next((c for c in t.columns if "ticker" in c.lower() or "symbol" in c.lower()), None)
            cand = [t for t in tables if tick(t) is not None and len(t) >= 90]
            if not cand:
                raise ValueError("no se encontró la tabla de miembros: " + "; ".join(",".join(t.columns[:5]) for t in tables[:8]))
            withsub = [t for t in cand if any("sub-industry" in c.lower() for c in t.columns)]
            t = max(withsub or cand, key=len)
            col = tick(t)
            sub = next((c for c in t.columns if "sub-industry" in c.lower()), None)
            sec = next((c for c in t.columns if "sector" in c.lower() or "industry" in c.lower()), None)
            out[key] = [{"ticker": str(r[col]).replace(".", "-").strip(), "gics_sector": str(r[sec]) if sec else "—",
                         "gics_sub": str(r[sub]) if sub else None} for _, r in t.iterrows()
                        if isinstance(r[col], str) and 0 < len(r[col].strip()) <= 6]
            log(f"  {key}: {len(out[key])} miembros ({url.split('/')[2]})")
        except Exception as e:  # noqa: BLE001
            log(f"  no se pudo leer la lista de {key}:", e)
    if "ndx" not in out:  # último recurso: lista oficial de Nasdaq
        try:
            j = requests.get("https://api.nasdaq.com/api/quote/list-type/nasdaq100",
                             headers={**UA, "Accept": "application/json"}, timeout=30).json()
            rows = j["data"]["data"]["rows"]
            out["ndx"] = [{"ticker": r["symbol"].replace(".", "-").strip(), "gics_sector": "—", "gics_sub": None} for r in rows]
            log(f"  ndx: {len(out['ndx'])} miembros (nasdaq.com)")
        except Exception as e:  # noqa: BLE001
            log("  tampoco se pudo leer la lista oficial del Nasdaq 100:", e)
    if "ndx" not in out:  # copia de reserva incluida en el repositorio
        fb = load_json(os.path.join(CFG, "ndx_members.json"), {}).get("tickers", [])
        if fb:
            out["ndx"] = [{"ticker": x, "gics_sector": "—", "gics_sub": None} for x in fb]
            WARN.append("Miembros del Nasdaq 100: se usó la copia de reserva del repositorio.")
            log(f"  ndx: {len(fb)} miembros (copia de reserva)")
    if len(out) == 2:
        with open(cache, "w") as f:
            json.dump(out, f, ensure_ascii=False)
        return out
    old = load_json(cache)
    if old:
        WARN.append("Lista de miembros de índices: se usó la copia guardada.")
        for k in ("spx", "ndx"):
            out.setdefault(k, old.get(k, []))
    return out


# ------------------------------------------------------------------ lectura de mercado
def market_read(key, label, df: pd.DataFrame):
    df = df.copy()
    o = [dict(date=d.strftime("%Y-%m-%d"), open=r.open, high=r.high, low=r.low, close=r.close,
              volume=(None if (pd.isna(r.volume) or r.volume <= 0) else float(r.volume))) for d, r in df.iterrows()]
    sessions = []
    for i in range(1, len(o)):
        p, t = o[i - 1], o[i]
        chg = (t["close"] / p["close"] - 1) * 100
        known = t["volume"] is not None and p["volume"] is not None
        # volumen dudoso: en las 2 últimas sesiones, menos de la mitad de la media de 50 sesiones
        # (Yahoo a veces publica el volumen incompleto al cierre; se confirma en la siguiente actualización)
        prev_vol = [x["volume"] for x in o[max(0, i - 50):i] if x["volume"]]
        avg50 = sum(prev_vol) / len(prev_vol) if prev_vol else None
        suspect = bool(known and i >= len(o) - 2 and avg50 and t["volume"] < 0.5 * avg50)
        up = known and t["volume"] > p["volume"]
        if chg <= -0.2 and (not known or suspect):
            kind = "pendiente"
        elif chg <= -0.2 and up:
            kind = "distribucion"
        else:
            kind = "normal"
        sessions.append(dict(date=t["date"], close=round(t["close"], 2), chg=round(chg, 2),
                             vol_chg=round((t["volume"] / p["volume"] - 1) * 100, 1) if known else None, kind=kind,
                             vol_suspect=suspect))
    win = sessions[-25:]
    for i, s in enumerate(win):
        s["n"] = i + 1
        s["expired"] = s["kind"] == "distribucion" and max(x["close"] for x in win[i:]) >= s["close"] * 1.05
    dd = sum(1 for s in win if s["kind"] == "distribucion" and not s["expired"])
    pending = sum(1 for s in win if s["kind"] == "pendiente")

    # intento de rally / FTD desde el mínimo de las últimas 30 sesiones
    low_i = min(range(len(o) - 30, len(o)), key=lambda i: o[i]["low"])
    day1, ftd, undercut = None, None, False
    for i in range(low_i + 1, len(o)):
        if o[i]["low"] < o[low_i]["low"]:
            undercut = True
        if day1 is None and o[i]["close"] > o[i - 1]["close"]:
            day1 = i
        if day1 is not None and ftd is None and i - day1 + 1 >= 4:
            ch = o[i]["close"] / o[i - 1]["close"] - 1
            v, pv = o[i]["volume"], o[i - 1]["volume"]
            if ch >= 0.012 and v and pv and v > pv:
                ftd = dict(date=o[i]["date"], chg=round(ch * 100, 2))
    rally_days = len(o) - day1 if day1 is not None else 0

    cl = df["close"]
    last = o[-1]
    hi3 = cl.iloc[-756:].max()
    hi_date = cl.iloc[-756:].idxmax().strftime("%Y-%m-%d")
    s50 = cl.rolling(50).mean().iloc[-1]
    e21 = cl.iloc[-80:].ewm(span=21, adjust=False).mean().iloc[-1]
    from_high = (last["close"] / hi3 - 1) * 100
    if ftd and not undercut:
        status = f"Intento de rally con FTD ({ftd['date'][8:]}/{ftd['date'][5:7]})"
    elif day1 is not None and not undercut:
        status = f"Intento de rally, día {rally_days} sin FTD"
    else:
        status = "En corrección"
    m = dict(index=label, key=key, as_of=last["date"], close=round(last["close"], 2), chg_day=sessions[-1]["chg"],
             dist_days=dd, pending_days=pending, status=status, from_high_pct=round(from_high, 1),
             high=round(hi3, 2), high_date=hi_date, sma50=round(s50, 2), ema21=round(e21, 2),
             vs_sma50_pct=round((last["close"] / s50 - 1) * 100, 1), vs_ema21_pct=round((last["close"] / e21 - 1) * 100, 1),
             rally_low_date=o[low_i]["date"], rally_low=round(o[low_i]["low"], 2),
             ftd_date=ftd["date"] if ftd else None, ftd_chg=ftd["chg"] if ftd else None)
    return m, [dict(s, index=label) for s in win]


def gauge(m, b):
    dd = m["dist_days"]
    comps = [("Punto de partida", 50),
             (f"Días de distribución ({dd})", 20 if dd <= 2 else 5 if dd <= 4 else -10 if dd == 5 else -25),
             (f"Caídas pendientes de volumen ({m['pending_days']})", -5 * m["pending_days"]),
             ("Cierre vs. media 50", 10 if m["vs_sma50_pct"] > 0 else -10),
             ("Cierre vs. exponencial 21", 5 if m["vs_ema21_pct"] > 0 else -5),
             ("Distancia al máximo", -15 if m["from_high_pct"] <= -10 else -5 if m["from_high_pct"] <= -5 else 5),
             ("Día de confirmación (FTD)", 15 if m["ftd_date"] else -5)]
    if b:
        a200 = b["above200"]
        comps.append((f"Amplitud: {es(a200, 1)}% sobre su MM200", 5 if a200 >= 60 else -5 if a200 < 40 else 0))
        net = b["new_highs"] - b["new_lows"]
        comps.append((f"Amplitud: nuevos máx. − mín. ({net:+d})", 5 if net > 0 else -5))
    else:
        comps.append(("Amplitud (sin dato, neutral)", 0))
    raw = sum(v for _, v in comps)
    m["score_raw"] = raw
    m["score"] = max(0, min(100, raw))
    m["zone"] = "Corrección" if m["score"] < 34 else "Bajo presión" if m["score"] < 67 else "Tendencia alcista"
    return [dict(key=m["key"], index=m["index"], label=l, points=v, order=i) for i, (l, v) in enumerate(comps)]


# ------------------------------------------------------------------ amplitud
def breadth(key, label, members, px, as_of):
    n = a200 = a50 = a20 = nh = nl = adv = dec = 0
    for tk in members:
        df = px.get(tk)
        if df is None or len(df) < 60:
            continue
        df = df[df.index <= as_of]
        if len(df) < 60 or df.index[-1] != as_of:
            continue
        c = df["close"]
        n += 1
        last = c.iloc[-1]
        if len(c) >= 200 and last > c.iloc[-200:].mean():
            a200 += 1
        if last > c.iloc[-50:].mean():
            a50 += 1
        if last > c.iloc[-20:].mean():
            a20 += 1
        prev = df.iloc[-253:-1]
        if df["high"].iloc[-1] >= prev["high"].max():
            nh += 1
        if df["low"].iloc[-1] <= prev["low"].min():
            nl += 1
        if c.iloc[-1] > c.iloc[-2]:
            adv += 1
        elif c.iloc[-1] < c.iloc[-2]:
            dec += 1
    if n < 20:
        return None
    pct = lambda x: round(x / n * 100, 1)
    return dict(key=key, index=label, date=as_of.strftime("%Y-%m-%d"), members=n, above200=pct(a200), above50=pct(a50),
                above_short=pct(a20), ma_short=20, new_highs=nh, new_lows=nl, adv=adv, dec=dec,
                source=f"calculada con los {n} miembros del índice")


# ------------------------------------------------------------------ industrias (subindustrias GICS)
def industries(uni, px, as_of):
    rows = {}
    for key in ("spx", "ndx"):
        for m in uni.get(key, []):
            rows.setdefault(m["ticker"], m)
    groups = {}
    for tk, m in rows.items():
        df = px.get(tk)
        if df is None:
            continue
        c = df["close"][df.index <= as_of]
        if len(c) < 253:
            continue
        r6 = c.iloc[-1] / c.iloc[-127] - 1
        r12 = c.iloc[-1] / c.iloc[-253] - 1
        r3 = c.iloc[-1] / c.iloc[-64] - 1
        if not m.get("gics_sub"):
            continue
        g = groups.setdefault(m["gics_sub"], {"sector": m["gics_sector"], "r3": [], "r6": [], "r12": [], "n": 0})
        g["r3"].append(r3); g["r6"].append(r6); g["r12"].append(r12); g["n"] += 1
    out = []
    for name, g in groups.items():
        # puntuación estilo IBD: más peso al último semestre
        score = 0.4 * np.median(g["r3"]) + 0.3 * np.median(g["r6"]) + 0.3 * np.median(g["r12"])
        out.append(dict(industry=name, gics_sector=g["sector"], members=g["n"], ret_3m=r1(np.median(g["r3"]) * 100),
                        ret_6m=r1(np.median(g["r6"]) * 100), ret_1y=r1(np.median(g["r12"]) * 100), score=r2(score * 100)))
    out.sort(key=lambda r: -r["score"])
    for i, r in enumerate(out):
        r["rank"] = i + 1
        r["pctl"] = round(100 * (1 - i / len(out)))
    return out


# ------------------------------------------------------------------ sectores
def sectors(px, spx_close, as_of):
    wk_spx = spx_close[spx_close.index <= as_of].resample("W-FRI").last().dropna()
    out = []
    for tk, nm in ETF_NAMES.items():
        df = px.get(tk)
        if df is None:
            continue
        w = df["close"][df.index <= as_of].resample("W-FRI").last().dropna()
        j = pd.concat([w, wk_spx], axis=1, keys=["e", "s"]).dropna()
        e, s = j["e"], j["s"]
        p = lambda ser, n: (ser.iloc[-1] / ser.iloc[max(0, len(ser) - 1 - n)] - 1) * 100
        prev_year = df["close"][df.index.year < as_of.year]
        ytd = (df["close"].iloc[-1] / prev_year.iloc[-1] - 1) * 100 if len(prev_year) else None
        rs6, rs1 = p(e, 26) - p(s, 26), p(e, 4) - p(s, 4)
        quad = "Liderando" if rs6 >= 0 and rs1 >= 0 else "Debilitándose" if rs6 >= 0 else "Mejorando" if rs1 >= 0 else "Rezagado"
        out.append(dict(etf=tk, sector=nm, close=r2(df["close"].iloc[-1]), p1m=r1(p(e, 4)), p3m=r1(p(e, 13)), p6m=r1(p(e, 26)),
                        ytd=r1(ytd), p1y=r1(p(e, 52)), rs_6m=r1(rs6), rs_1m=r1(rs1), quadrant=quad))
    out.sort(key=lambda r: -r["rs_6m"])
    for i, r in enumerate(out):
        r["rank"] = i + 1
    return out


# ------------------------------------------------------------------ candidatos
def earnings_date(tk, fallback):
    try:
        cal = yf.Ticker(tk).calendar
        d = cal.get("Earnings Date") if isinstance(cal, dict) else None
        if d:
            d = d[0] if isinstance(d, (list, tuple)) else d
            return pd.Timestamp(d).strftime("%Y-%m-%d"), "Yahoo Finance"
    except Exception:
        pass
    return fallback, "estimación"


def candidate(cfg, df, spx, ind_rank, sec_by_etf, market_ok, as_of):
    tk = cfg["ticker"]
    df = df[df.index <= as_of]
    c, v = df["close"], df["volume"]
    last = df.iloc[-1]
    close = float(last.close)
    d_last = df.index[-1].strftime("%Y-%m-%d")
    ph = float(cfg["pivot_high"])
    pivot = round(ph + 0.10, 2)
    zone_hi, stop = round(pivot * 1.05, 2), round(pivot * 0.93, 2)
    base = df[df.index >= cfg["base_start"]]
    if len(base) < 3:
        base = df.iloc[-25:]
    base_low = float(base["low"].min())
    depth = (ph - base_low) / ph * 100
    s50, s150, s200 = c.rolling(50).mean(), c.rolling(150).mean(), c.rolling(200).mean()
    ma50, ma150, ma200 = s50.iloc[-1], s150.iloc[-1], s200.iloc[-1]
    ma200_prev = s200.iloc[-22] if len(s200) > 22 else np.nan
    e21 = c.ewm(span=21, adjust=False).mean().iloc[-1]
    avg50v = v.iloc[-50:].mean()
    vr = float(last.volume) / avg50v if avg50v else 0
    dist = (close / pivot - 1) * 100
    status = "Extendida" if dist > 5 else "En zona de compra" if dist >= 0 else "Cerca de ruptura" if dist >= -5 else "Formando base"
    last252 = df.iloc[-252:]
    hi52, lo52 = float(last252["high"].max()), float(last252["low"].min())

    sp = spx.reindex(c.index).ffill()
    perf = lambda s, n: s.iloc[-1] / s.iloc[max(0, len(s) - 1 - n)] - 1
    wperf = lambda s: 0.4 * perf(s, 63) + 0.2 * perf(s, 126) + 0.2 * perf(s, 189) + 0.2 * perf(s, 252)
    rs_w = round((wperf(c) - wperf(sp)) * 100, 1)
    rs3 = round(((c.iloc[-1] / c.iloc[-64]) / (sp.iloc[-1] / sp.iloc[-64]) - 1) * 100, 1)
    rsl = (c / sp).iloc[-252:]
    rs_line_high = bool(rsl.iloc[-1] >= rsl.max() * 0.995)
    rs_lead = rs_line_high and close < hi52 * 0.97

    ok = lambda x: bool(x) if not (isinstance(x, float) and math.isnan(x)) else False
    tt = [ok(close > ma150 and close > ma200), ok(ma150 > ma200), ok(ma200 > ma200_prev), ok(ma50 > ma150 and ma50 > ma200),
          ok(close > ma50), close >= lo52 * 1.30, close >= hi52 * 0.75, rs_w >= 10]
    tt_pass = sum(tt)

    # VCP: zigzag del 5% dentro de la base
    b = base.reset_index(drop=True)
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
    contr = [round((b.high[a[1]] - b.low[z[1]]) / b.high[a[1]] * 100, 1) for a, z in zip(piv, piv[1:]) if a[0] == "H" and z[0] == "L"][-4:]
    dry = float(v.iloc[-10:].min() / avg50v) if avg50v else 1
    decreasing = len(contr) >= 2 and all(y < x + 1.5 for x, y in zip(contr, contr[1:])) and contr[-1] < contr[0]
    vcp = "VCP válido" if decreasing and contr[-1] <= 10 and dry < 0.6 else "VCP en formación" if len(contr) >= 2 and contr[-1] < contr[0] else "Sin VCP"

    # puntuación CAN SLIM
    eps, sales = float(cfg["eps_q_pct"]), float(cfg["sales_q_pct"])
    pts = (25 if eps >= 50 else 18 if eps >= 25 else 5) + (15 if sales >= 25 else 8 if sales >= 15 else 2) + 10
    pts += 15 if rs3 >= 40 else 10 if rs3 >= 15 else 5 if rs3 >= 0 else 0
    pts += 10 if close > ma50 else 0
    pts += 10 if 0 < depth <= 25 else 4
    pts += 10 if status in ("En zona de compra", "Cerca de ruptura") else 3
    pts += 5 if vr >= 1.4 and close >= float(last.open) else 0

    ind = ind_rank.get(cfg.get("gics_sub_industry"))
    sec = sec_by_etf.get(cfg.get("sector_etf"), {})
    score2 = 0.4 * pts + tt_pass / 8 * 25 + (15 if vcp == "VCP válido" else 7 if vcp == "VCP en formación" else 0)
    score2 += 10 if ind and ind["pctl"] >= 80 else 5 if ind and ind["pctl"] >= 50 else 0
    score2 += 10 if rs_line_high else 0
    score2 = round(score2)
    grade = "A" if score2 >= 75 else "B" if score2 >= 55 else "C"
    reasons = []
    if grade == "A" and (eps < 25 or sales < 10):
        grade = "B"; reasons.append("no cumple la C de CAN SLIM: nota máxima B")
    conv = {"A": "Alta", "B": "Media", "C": "Baja"}[grade]
    down = lambda x: {"Alta": "Media", "Media": "Baja", "Baja": "Baja"}[x]
    if not market_ok and conv == "Alta":
        conv = "Media"; reasons.append("mercado sin tendencia confirmada: máximo Media")
    if status == "Extendida":
        conv = down(conv); reasons.append("extendida: baja un nivel")
    if tt_pass < 6:
        conv = down(conv); reasons.append("no cumple el Trend Template")
    ne, ne_src = earnings_date(tk, cfg.get("next_earnings_date_est"))
    days = (date.fromisoformat(ne) - as_of.date()).days if ne else None
    if days is not None and 0 <= days <= 21:
        conv = down(conv); reasons.append(f"resultados en {days} días: baja un nivel")
        eflag = f"⚠ Resultados el {fd(ne)} (en {days} días, {ne_src}): riesgo de gap; evita entrar o reduce tamaño"
    elif ne:
        eflag = f"Próximos resultados ~{fd(ne)}-{ne[:4]} ({ne_src}): fuera de la ventana de 3 semanas"
    else:
        eflag = "Fecha de resultados no disponible"

    if status == "En zona de compra":
        why = (f"Pivot = máximo de la base ({es(ph)} $) + 0,10 $. Cierra un {es(dist, 1)}% por encima del pivot con volumen "
               f"{es(vr, 1)}× su media de 50 sesiones. Zona de compra hasta +5% ({es(zone_hi)} $).")
    elif status == "Cerca de ruptura":
        why = (f"Pivot = máximo de la base ({es(ph)} $) + 0,10 $. Comprar solo si lo supera con volumen ≥40% sobre su media "
               f"de 50 sesiones ({es(avg50v / 1e6)} M acciones/día). Está a {es(abs(dist), 1)}% del pivot.")
    elif status == "Extendida":
        why = (f"Ya superó el pivot {es(pivot)} $ y está un {es(dist, 1)}% por encima: fuera de zona (máx. +5%). "
               f"Esperar retroceso a la zona {es(pivot)}–{es(zone_hi)} $ o una nueva base.")
    else:
        why = (f"Pivot = máximo de la base ({es(ph)} $) + 0,10 $. La base aún se está formando: espera a que cierre en su "
               f"mitad alta antes de comprar. Está a {es(abs(dist), 1)}% del pivot.")
    if cfg.get("note"):
        why += " " + cfg["note"]

    risk = pivot - stop
    return dict(
        ticker=tk, company=cfg["company"], sector=cfg["sector"], close=round(close, 2), close_date=d_last,
        pivot=pivot, buy_zone_high=zone_hi, stop=stop, dist_pivot_pct=round(dist, 1), status=status,
        base=cfg["base"], base_start=cfg["base_start"], base_weeks=round(len(base) / 5, 1), base_depth_pct=round(depth, 1),
        base_low=round(base_low, 2), eps_q_pct=eps, sales_q_pct=sales, rs_vs_spx_3m=rs3,
        vs_sma50_pct=round((close / ma50 - 1) * 100, 1), sma50=r2(ma50), ema21=r2(e21), vol_ratio=round(vr, 2),
        avg_vol50=round(float(avg50v)), score=pts, why_entry=why, fundamentals=cfg["fundamentals"], catalyst=cfg["catalyst"],
        risk_pct=round((1 - stop / pivot) * 100, 1), ma150=r2(ma150), ma200=r2(ma200), hi52=round(hi52, 2), lo52=round(lo52, 2),
        from_hi52=round((close / hi52 - 1) * 100, 1), from_lo52=round((close / lo52 - 1) * 100, 1),
        rs_weighted=rs_w, rs_line_high=rs_line_high, rs_lead=rs_lead, tt_pass=tt_pass,
        **{f"tt_{i + 1}": int(x) for i, x in enumerate(tt)},
        vcp=vcp, vcp_contractions=" → ".join(f"{x:.0f}%" for x in contr) if contr else "—", vol_dry=round(dry, 2),
        industry=cfg.get("gics_sub_industry") or "—", industry_rank=ind["rank"] if ind else None,
        industry_pctl=ind["pctl"] if ind else None, industry_total=len(ind_rank),
        sector_etf=cfg.get("sector_etf"), sector_name=sec.get("sector", "—"), sector_quadrant=sec.get("quadrant", "—"),
        risk_per_share=round(risk, 2), t2r=round(pivot + 2 * risk, 2), t3r=round(pivot + 3 * risk, 2), t20=round(pivot * 1.2, 2),
        score2=score2, grade=grade, conviction=conv, conviction_note="; ".join(reasons) if reasons else "sin ajustes",
        earnings_flag=eflag, next_earnings=ne,
    )


# ------------------------------------------------------------------ principal
def main():
    log("1/6 Miembros de los índices")
    uni = universe()
    cands_cfg = load_json(os.path.join(CFG, "candidates.json"), {"candidates": []})["candidates"]
    members = sorted({m["ticker"] for k in ("spx", "ndx") for m in uni.get(k, [])})

    log("2/6 Precios: índices, sectores y candidatos")
    core = download(list(INDICES) + list(ETF_NAMES) + [c["ticker"] for c in cands_cfg], period="4y")
    for tk in INDICES:
        if tk not in core:
            sys.exit(f"Sin datos del índice {tk}: se mantiene la versión anterior del panel.")
    log(f"3/6 Precios de {len(members)} miembros para amplitud e industrias")
    px = download(members, period="15mo") if members else {}
    px.update({k: v for k, v in core.items()})

    spx = core["^GSPC"]
    as_of = spx.index[-1]
    log("   último cierre:", as_of.date())

    log("4/6 Lectura de mercado y amplitud")
    mk, days, gauge_rows, br = [], [], [], []
    for tk, (key, label) in list(INDICES.items())[:2]:
        m, d = market_read(key, label, core[tk])
        b = breadth(key, label, [x["ticker"] for x in uni.get(key, [])], px, as_of)
        if b:
            br.append(b)
        else:
            WARN.append(f"Amplitud de {label} no disponible hoy.")
        gauge_rows += gauge(m, b)
        mk.append(m); days += d

    idx_daily, idx_weekly, ytd = [], [], []
    for tk, (key, label) in INDICES.items():
        c = core[tk]["close"]
        for d, v in c.iloc[-140:].items():
            idx_daily.append(dict(date=d.strftime("%Y-%m-%d"), index=label, close=round(float(v), 2)))
        for _, s in c.iloc[-800:].groupby(c.iloc[-800:].index.to_period("W-FRI")):
            idx_weekly.append(dict(date=s.index[-1].strftime("%Y-%m-%d"), index=label, close=round(float(s.iloc[-1]), 2)))
        py = c[c.index.year < as_of.year]
        if len(py):
            ytd.append(dict(index=label, date=py.index[-1].strftime("%Y-%m-%d"), close=round(float(py.iloc[-1]), 2)))

    log("5/6 Sectores e industrias")
    secs = sectors(core, spx["close"], as_of)
    inds = industries(uni, px, as_of)
    ind_rank = {r["industry"]: r for r in inds}

    log("6/6 Candidatos")
    market_ok = min(m["score"] for m in mk) >= 67
    sec_by = {s["etf"]: s for s in secs}
    cands, pd_rows, pw_rows = [], [], []
    for cfg in cands_cfg:
        df = core.get(cfg["ticker"])
        if df is None or len(df) < 260:
            WARN.append(f"{cfg['ticker']}: sin datos suficientes, no se muestra.")
            continue
        try:
            cands.append(candidate(cfg, df, spx["close"], ind_rank, sec_by, market_ok, as_of))
        except Exception as e:  # noqa: BLE001
            WARN.append(f"{cfg['ticker']}: error al calcular ({e}).")
            continue
        dfx = df[df.index <= as_of]
        for d, r in dfx.iloc[-330:].iterrows():
            pd_rows.append(dict(ticker=cfg["ticker"], date=d.strftime("%Y-%m-%d"), open=r2(r.open), high=r2(r.high),
                                low=r2(r.low), close=r2(r.close), volume=int(r.volume) if not pd.isna(r.volume) else 0))
        wk = dfx.resample("W-FRI").agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}).dropna()
        for d, r in wk.iloc[-90:].iterrows():
            monday = (d - pd.Timedelta(days=4)).strftime("%Y-%m-%d")
            pw_rows.append(dict(ticker=cfg["ticker"], date=monday, open=r2(r.open), high=r2(r.high), low=r2(r.low),
                                close=r2(r.close), volume=int(r.volume)))
    order = {"En zona de compra": 0, "Cerca de ruptura": 1, "Formando base": 2, "Extendida": 3}
    cands.sort(key=lambda c: (order[c["status"]], -c["score2"]))

    today = as_of.strftime("%Y-%m-%d")
    agenda = [e for e in load_json(os.path.join(CFG, "agenda.json"), {"events": []})["events"] if e["date"] >= today]
    agenda.sort(key=lambda e: e["date"])

    src = f"Yahoo Finance (vía yfinance), cierre del {as_of.date()}"
    write("market", mk, src)
    write("dist_days", days, src)
    write("gauge", gauge_rows, "Desglose de la aguja por criterio")
    write("breadth", br, "Calculada con los miembros de cada índice (listas de Wikipedia) y precios de Yahoo Finance")
    write("indices", idx_daily, src)
    write("indices_weekly", idx_weekly, src)
    write("ytd_base", ytd, "Último cierre del año anterior")
    write("sectors", secs, src + "; ETFs Select Sector SPDR")
    write("industries", inds, "Subindustrias GICS de los miembros del S&P 500 y del Nasdaq 100; mediana de rentabilidad")
    write("candidates", cands, src + "; fundamentales y bases en config/candidates.json")
    write("precios", pd_rows, src)
    write("precios_sem", pw_rows, src)
    write("agenda", agenda, "config/agenda.json")
    now = datetime.now(timezone.utc)
    write("status", [dict(generated_at=now.strftime("%Y-%m-%dT%H:%M:%SZ"), as_of=today, warnings=WARN,
                          members_spx=len(uni.get("spx", [])), members_ndx=len(uni.get("ndx", [])), candidates=len(cands))],
          "pipeline/update.py")
    for w in WARN:
        log("AVISO:", w)
    log("Listo.")


if __name__ == "__main__":
    main()
