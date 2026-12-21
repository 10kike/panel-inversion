"""Alertas durante la sesión de EE. UU. (se ejecuta cada 15 minutos con GitHub Actions).

Vigila y avisa por Telegram, como mucho una vez al día por acción y motivo:
  - rupturas del pivot de tus candidatos y de las acciones del escáner a menos del 5% del pivot (CAN SLIM >= 4),
    con el volumen proyectado del día frente a su media de 50 sesiones;
  - posiciones de config/cartera.json que tocan el stop, pierden la MM50 o ganan un 20%;
  - acciones de config/largo_plazo.json que llegan a su precio objetivo.
Estado del día en checks/intradia.json (para no repetir avisos).
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, time as dtime
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import update as U  # noqa: E402
import telegram as T  # noqa: E402
import premarket as PM  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE = os.path.join(ROOT, "checks", "intradia.json")
NY = ZoneInfo("America/New_York")
MIN_CS = 4
MAX_SCAN = 40
# festivos de la bolsa de EE. UU. (NYSE): ese día no hay lista ni alertas
FESTIVOS = {"2026-12-25", "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18",
            "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24"}
esc = T.esc


def money(x):
    return U.es(x, 2) + " $"


def pc(x, d=1):
    return ("+" if x > 0 else "") + U.es(x, d) + "%"


def day_fraction(minutes):
    """Parte aproximada del volumen diario negociada tras `minutes` minutos de sesión (curva en U)."""
    if minutes <= 0:
        return 0.02
    if minutes < 30:
        return 0.12 * minutes / 30
    if minutes < 360:
        return 0.12 + 0.68 * (minutes - 30) / 330
    return min(1.0, 0.80 + 0.20 * (minutes - 360) / 30)


def save_state(today, sent, lista):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, "w") as f:
        json.dump(dict(date=today, sent=sorted(sent), lista=list(lista)), f, ensure_ascii=False, indent=0)


def watchlist(today_list=()):
    rows = lambda n: U.load_json(os.path.join(U.OUT, n + ".json"), {"rows": []}).get("rows", [])
    w = {}
    for c in rows("candidates"):
        if c["close"] <= c["pivot"]:  # solo los que aún no han roto (cruzar hoy es la señal)
            w[c["ticker"]] = dict(kind="candidato", pivot=c["pivot"], avg_vol=c.get("avg_vol50"), name=c.get("company", ""))
    sc = [r for r in rows("scanner") if (r.get("cs_score") or 0) >= MIN_CS and r.get("base_weeks", 0) >= 3 and -5 <= r["dist_pivot"] < 0]
    sc.sort(key=lambda r: (-(r.get("cs_score") or 0), -r["rs_rating"]))
    listed = set(today_list)
    sc = [r for r in sc if r["ticker"] in listed] + [r for r in sc if r["ticker"] not in listed]
    for r in rows("scanner"):
        if r["ticker"] in listed and r["dist_pivot"] < 0 and r not in sc:
            sc.insert(0, r)
    for r in sc[:MAX_SCAN]:
        if r["ticker"] not in w:
            w[r["ticker"]] = dict(kind=f"escáner, CAN SLIM {U.es(r['cs_score'], 1).replace(',0', '')}/6", pivot=r["pivot"],
                                  avg_vol=r["avg_dollar_vol"] * 1e6 / r["close"] if r.get("close") else None,
                                  name=r.get("company", ""))
    cart = (U.load_json(os.path.join(U.CFG, "cartera.json"), {}) or {}).get("posiciones", [])
    lp = (U.load_json(os.path.join(U.CFG, "largo_plazo.json"), {}) or {}).get("acciones", [])
    return w, cart, lp


def main():
    now = datetime.now(NY)
    force = os.environ.get("FORZAR") == "1"
    today = now.strftime("%Y-%m-%d")
    st = U.load_json(STATE, {}) or {}
    if st.get("date") != today:
        st = {"date": today, "sent": [], "lista": []}
    sent = set(st.get("sent", []))
    if now.weekday() >= 5 or today in FESTIVOS:
        print("Hoy no abre la bolsa de EE. UU.")
        return
    # antes de la apertura: la lista del día (una vez)
    if (dtime(8, 0) <= now.time() < dtime(9, 35) or os.environ.get("LISTA") == "1") and "premarket" not in sent:
        text, lista = PM.message(today)
        if T.send(text) or not T.configured():
            save_state(today, sent | {"premarket"}, lista)
        return
    if not force and not dtime(9, 35) <= now.time() <= dtime(16, 5):
        print("Fuera de la sesión de EE. UU.:", now.strftime("%a %H:%M"), "(Nueva York)")
        return
    w, cart, lp = watchlist(st.get("lista", []))
    tickers = sorted(set(w) | {p["ticker"] for p in cart} | {a["ticker"] for a in lp})
    if not tickers:
        print("Nada que vigilar.")
        return
    intr = yf.download(tickers, period="1d", interval="5m", group_by="ticker", progress=False, threads=True, prepost=False)
    daily = U.download([p["ticker"] for p in cart], period="6mo") if cart else {}
    minutes = (now.hour * 60 + now.minute) - (9 * 60 + 30)
    frac = day_fraction(minutes)
    msgs, new = [], set()

    def last(tk):
        try:
            df = intr[tk] if isinstance(intr.columns, pd.MultiIndex) else intr
            df = df.rename(columns=str.lower).dropna(subset=["close"])
            idx = pd.to_datetime(df.index)
            idx = idx.tz_convert(NY) if idx.tz is not None else idx.tz_localize("UTC").tz_convert(NY)
            df = df[idx.strftime("%Y-%m-%d") == today]
            if df.empty:
                return None, None
            return float(df["close"].iloc[-1]), float(df["volume"].sum())
        except Exception:  # noqa: BLE001
            return None, None

    def once(key, text):
        if key not in sent:
            msgs.append(text)
            new.add(key)

    for tk, info in w.items():
        price, vol = last(tk)
        if price is None or price <= info["pivot"]:
            continue
        over = (price / info["pivot"] - 1) * 100
        proj = vol / frac if frac else None
        ratio = proj / info["avg_vol"] if proj and info.get("avg_vol") else None
        vtxt = f"volumen proyectado {U.es(ratio, 1)}× su media " + ("✅" if ratio >= 1.4 else "⚠️ (falta: mínimo 1,4×)") if ratio else "volumen sin dato"
        ztxt = " · ya extendida (más del 5%): no la persigas" if over > 5 else f" · zona de compra hasta {money(info['pivot'] * 1.05)}"
        once(f"bo:{tk}", f"🚀 <b>{esc(tk)}</b> {esc(info['name'])[:28]} cruza el pivot {money(info['pivot'])}: "
                         f"{money(price)} ({pc(over)}) · {vtxt}{ztxt} · {esc(info['kind'])}")
    for p in cart:
        price, _ = last(p["ticker"])
        if price is None:
            continue
        tk = p["ticker"]
        if price <= p["stop"]:
            once(f"stop:{tk}", f"⛔ <b>{esc(tk)}</b> toca tu stop: {money(price)} (stop {money(p['stop'])}). Regla: vender sin dudar.")
        df = daily.get(tk)
        if df is not None and len(df) >= 50:
            ma50 = float(df["close"].iloc[-50:].mean())
            if price < ma50 <= float(df["close"].iloc[-1]):
                once(f"ma50:{tk}", f"⚠️ <b>{esc(tk)}</b> pierde la media de 50: {money(price)} (MM50 {money(ma50)}).")
        gain = (price / p["entrada"] - 1) * 100
        if gain >= 20:
            once(f"g20:{tk}", f"💰 <b>{esc(tk)}</b> gana {pc(gain)} desde tu entrada ({money(p['entrada'])}): valora vender una parte.")
    for a in lp:
        obj = a.get("precio_objetivo")
        price, _ = last(a["ticker"])
        if obj and price is not None and price <= obj:
            once(f"lp:{a['ticker']}", f"🎯 <b>{esc(a['ticker'])}</b> en tu precio objetivo de largo plazo: {money(price)} (objetivo {money(obj)}).")

    if msgs:
        T.send(f"⏱️ <b>Alertas de la sesión</b> · {now.strftime('%H:%M')} en Nueva York\n\n" + "\n\n".join(msgs))
        save_state(today, sent | new, st.get("lista", []))
    else:
        print(f"Sin alertas ({len(tickers)} acciones vigiladas).")


if __name__ == "__main__":
    main()
