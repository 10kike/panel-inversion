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


def liquid_universe():
    """Lista de acciones líquidas; se recalcula si la copia tiene más de 6 días."""
    cache = U.load_json(UNIVERSE_CACHE)
    if cache and (date.today() - date.fromisoformat(cache["date"])).days < 7:
        U.log(f"  universo líquido de la copia del {cache['date']}: {len(cache['tickers'])} acciones")
        return cache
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
    return res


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


def fundamentals(row):
    tk = row["ticker"]
    info = {}
    for attempt in range(2):
        try:
            info = yf.Ticker(tk).info or {}
            break
        except Exception:  # noqa: BLE001
            time.sleep(2)
    g = lambda k: info.get(k)
    eq, rg = g("earningsQuarterlyGrowth"), g("revenueGrowth")
    ts = g("earningsTimestampStart") or g("earningsTimestamp")
    ne = datetime.fromtimestamp(ts, tz=timezone.utc).date().isoformat() if isinstance(ts, (int, float)) else None
    row.update(company=(g("shortName") or g("longName") or row.get("company") or tk)[:48],
               sector=g("sector") or "—", industry=g("industry") or "—",
               mcap=round(g("marketCap") / 1e9, 2) if g("marketCap") else None,
               eps_q=round(eq * 100) if isinstance(eq, (int, float)) else None,
               sales_q=round(rg * 100) if isinstance(rg, (int, float)) else None,
               roe=round(g("returnOnEquity") * 100) if isinstance(g("returnOnEquity"), (int, float)) else None,
               next_earnings=ne)
    return row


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
    rows, tt_count = [], 0
    for tk in perf:
        r = analyse(tk, px[tk], rs[tk], as_of)
        if r is not None:
            r["company"] = uni["tickers"][tk]["name"]
            r["exchange"] = uni["tickers"][tk]["exchange"]
            rows.append(r)
    tt_count = sum(1 for tk in perf if _tt_only(px[tk], rs[tk], as_of))
    U.log(f"  {len(perf)} con historia suficiente · {tt_count} cumplen el Trend Template · {len(rows)} con RS ≥ {MIN_RS}")

    U.log(f"Escáner 4/5 Fundamentales de {len(rows)} finalistas")
    for i, r in enumerate(rows):
        fundamentals(r)
        if i % 25 == 24:
            time.sleep(1)
    rows = [r for r in rows if r.get("mcap") is None or r["mcap"] * 1e9 >= MIN_MCAP]
    today = as_of.date()
    for r in rows:
        r["score"] = setup_score(r)
        ne = r.get("next_earnings")
        r["earnings_days"] = (date.fromisoformat(ne) - today).days if ne else None

    hist = U.load_json(HISTORY, {})
    as_of_s = as_of.strftime("%Y-%m-%d")
    first_run = not hist
    new_hist = {}
    for r in rows:
        fs = hist.get(r["ticker"], as_of_s)
        new_hist[r["ticker"]] = fs
        r["first_seen"] = fs
        r["is_new"] = (not first_run) and fs == as_of_s
    with open(HISTORY, "w") as f:
        json.dump(new_hist, f, ensure_ascii=False, indent=0)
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
    src = f"Universo: Nasdaq Trader; precios y fundamentales: Yahoo Finance; cierre del {as_of_s}"
    U.write("scanner", rows, src)
    U.write("scanner_summary", summary, src)
    U.write("scanner_prices", prices, src)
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
