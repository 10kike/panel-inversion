"""Resumen y alertas por Telegram tras cada actualización del panel (cierre y mañana siguiente).

Lee los datos recién calculados (site/data/*.json), los compara con lo último que se avisó
(config/alert_state.json) y envía:
  - tras cada cierre: el resumen completo (mercado, rupturas, señales, resultados, candidatos, cartera y largo plazo);
  - en la actualización de la mañana: solo lo que haya cambiado (p. ej. un día de distribución confirmado).
Config a mano: config/cartera.json (posiciones) y config/largo_plazo.json (acciones a vigilar con precio objetivo).
"""
from __future__ import annotations

import json
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import update as U  # noqa: E402
import telegram as T  # noqa: E402

STATE = os.path.join(U.CFG, "alert_state.json")
MIN_CS = 4          # nota CAN SLIM mínima para avisar de rupturas y señales del escáner
MAX_ITEMS = 15      # máximo de acciones por apartado
esc = T.esc


def rows(name):
    return U.load_json(os.path.join(U.OUT, name + ".json"), {"rows": []}).get("rows", [])


def fdate(iso):
    d = date.fromisoformat(iso)
    return f"{d.day}-{U.MES[d.month - 1]}"


def pc(x, d=1):
    return ("+" if x > 0 else "") + U.es(x, d) + "%"


def money(x):
    return U.es(x, 2) + " $"


def cs_txt(r):
    return U.es(r.get("cs_score") or 0, 1).replace(",0", "") + "/6"


def stock_line(r, extra=""):
    g = f" · grupo #{r['group_rank']}" if r.get("group_rank") else ""
    e = ""
    if r.get("earnings_days") is not None and 0 <= r["earnings_days"] <= 21:
        e = f" · ⚠️ resultados en {r['earnings_days']} d"
    return (f"<b>{esc(r['ticker'])}</b> {esc(r.get('company', ''))[:28]} · {money(r['close'])}{extra} · "
            f"CAN SLIM {cs_txt(r)} · RS {r['rs_rating']}{g}{e}")


def positions_prices(tickers):
    """Cierre, cierre anterior, media de 50 y máximo de 52 semanas de una lista corta de acciones."""
    if not tickers:
        return {}
    px = U.download(list(tickers), period="1y")
    out = {}
    for tk, df in px.items():
        c = df["close"]
        if len(c) < 2:
            continue
        out[tk] = dict(close=float(c.iloc[-1]), prev=float(c.iloc[-2]),
                       ma50=float(c.iloc[-50:].mean()) if len(c) >= 50 else None,
                       hi52=float(df["high"].iloc[-252:].max()), date=df.index[-1].strftime("%Y-%m-%d"))
    return out


def main():
    mk = rows("market")
    if not mk:
        print("Sin datos de mercado: no se envían alertas.")
        return
    as_of = mk[0]["as_of"]
    state = U.load_json(STATE, {}) or {}
    first = not state
    new_session = state.get("as_of") != as_of
    sent = set(state.get("sent", []))
    out_sent = set()
    news = []      # cambios que se avisan siempre (también en la actualización de la mañana)
    summary = []   # resumen completo, solo tras un cierre nuevo

    # ---------------------------------------------------------------- mercado
    st_mk = state.get("market", {})
    new_mk = {}
    mlines = []
    for m in mk:
        k, idx = m["key"], m["index"]
        prev = st_mk.get(k)
        icon = "🟢" if m["score"] >= 67 else "🟡" if m["score"] >= 34 else "🔴"
        pend = f" (+{m['pending_days']} pendiente de volumen)" if m.get("pending_days") else ""
        mlines.append(f"{icon} <b>{esc(idx)}</b> {U.es(m['close'])} ({pc(m['chg_day'], 2)}) · aguja {m['score']} "
                      f"«{esc(m['zone'])}» · {m['dist_days']} días de distribución{pend} · {esc(m['status'])}")
        if prev:
            if m["dist_days"] > prev.get("dist_days", 0):
                news.append(f"🔴 Nuevo día de distribución en el {esc(idx)}: ya son {m['dist_days']}.")
            elif m["dist_days"] < prev.get("dist_days", 0):
                news.append(f"🟢 {esc(idx)}: caducan días de distribución, quedan {m['dist_days']}.")
            if m.get("pending_days", 0) > prev.get("pending", 0):
                news.append(f"⏳ {esc(idx)}: caída con volumen dudoso; se confirma en la próxima actualización.")
            if m.get("ftd_date") and m["ftd_date"] != prev.get("ftd_date"):
                news.append(f"🟢 ¡Día de confirmación (FTD) en el {esc(idx)} el {fdate(m['ftd_date'])} ({pc(m['ftd_chg'], 2)})!")
            if m["zone"] != prev.get("zone"):
                news.append(f"↕️ {esc(idx)}: la aguja pasa de «{esc(prev.get('zone'))}» a «{esc(m['zone'])}» ({m['score']}/100).")
        new_mk[k] = dict(dist_days=m["dist_days"], pending=m.get("pending_days", 0), ftd_date=m.get("ftd_date"),
                         zone=m["zone"], score=m["score"])
    low = min(m["score"] for m in mk)
    expo = "0–30%" if low < 34 else "30–60%" if low < 67 else "60–100%"
    summary.append("<b>Mercado</b>\n" + "\n".join(mlines) + f"\nExposición recomendada: <b>{expo}</b>")

    # ---------------------------------------------------------------- escáner
    sc = rows("scanner")
    good = [r for r in sc if (r.get("cs_score") or 0) >= MIN_CS]
    good.sort(key=lambda r: (-(r.get("cs_score") or 0), -r["rs_rating"]))

    bos = []
    for r in good:
        bd = r.get("breakout_date")
        if bd and (date.fromisoformat(as_of) - date.fromisoformat(bd)).days <= 4:
            key = f"bo:{r['ticker']}:{bd}"
            out_sent.add(key)
            if key not in sent:
                vol = f" · volumen {U.es(r['breakout_vol'], 1)}×" if r.get("breakout_vol") else ""
                ok = "✅" if (r.get("breakout_vol") or 0) >= 1.4 else "⚠️ poco volumen"
                bos.append("🚀 " + stock_line(r, f" · rompe el pivot {money(r['pivot'])} el {fdate(bd)}{vol} {ok}"))
    pps = []
    for r in good:
        if r.get("pocket_pivot"):
            key = f"pp:{r['ticker']}:{r['pocket_pivot']}"
            out_sent.add(key)
            if key not in sent:
                pps.append("📈 " + stock_line(r, f" · pocket pivot el {fdate(r['pocket_pivot'])}"))
    prev_lead = set(state.get("rs_lead", []))
    lead_now = [r for r in good if r.get("rs_line_lead")]
    leads = ["💪 " + stock_line(r, f" · a {pc(r['dist_pivot'])} del pivot") for r in lead_now if r["ticker"] not in prev_lead]
    for title, items in (("Rupturas", bos), ("Pocket pivots", pps), ("Línea RS en máximos antes que el precio (nuevas)", leads)):
        if items:
            more = f"\n… y {len(items) - MAX_ITEMS} más en el panel" if len(items) > MAX_ITEMS else ""
            news.append(f"<b>{title}</b> (CAN SLIM ≥ {MIN_CS})\n" + "\n".join(items[:MAX_ITEMS]) + more)

    near = [r for r in good if r.get("base_weeks", 0) >= 3 and -3 <= r["dist_pivot"] < 0]
    if near:
        summary.append(f"<b>👀 A menos del 3% del pivot</b> (para vigilar mañana)\n" +
                       "\n".join(stock_line(r, f" · pivot {money(r['pivot'])} ({pc(r['dist_pivot'])})") for r in near[:MAX_ITEMS]))

    # ---------------------------------------------------------------- candidatos y resultados
    cands = rows("candidates")
    st_c = state.get("cands", {})
    new_c = {}
    clines = []
    for c in cands:
        tk = c["ticker"]
        new_c[tk] = c["status"]
        clines.append(f"<b>{esc(tk)}</b> {money(c['close'])} · {esc(c['status'])} · pivot {money(c['pivot'])} "
                      f"({pc(c['dist_pivot_pct'])}) · stop {money(c['stop'])} · convicción {esc(c['conviction'])}")
        if tk in st_c and st_c[tk] != c["status"]:
            news.append(f"🔔 Candidato <b>{esc(tk)}</b>: pasa de «{esc(st_c[tk])}» a «{esc(c['status'])}» "
                        f"({money(c['close'])}, pivot {money(c['pivot'])}).")
    if clines:
        summary.append("<b>Tus candidatos</b>\n" + "\n".join(clines))

    soon = []
    for c in cands:
        ne = c.get("next_earnings")
        if ne:
            d = (date.fromisoformat(ne) - date.fromisoformat(as_of)).days
            if 0 <= d <= 7:
                soon.append((c["ticker"], ne, d, False))
    for r in good:
        if r.get("earnings_days") is not None and 0 <= r["earnings_days"] <= 7 and abs(r["dist_pivot"]) <= 5:
            soon.append((r["ticker"], r["next_earnings"], r["earnings_days"], r.get("earnings_est")))
    elines = []
    for tk, ne, d, est in soon:
        key = f"earn:{tk}:{ne}"
        out_sent.add(key)
        if key not in sent:
            elines.append(f"📅 <b>{esc(tk)}</b> presenta resultados el {fdate(ne)} (en {d} días{', fecha estimada' if est else ''})")
    if elines:
        news.append("<b>Resultados en 7 días o menos</b> (riesgo de gap: no abras posición nueva)\n" + "\n".join(dict.fromkeys(elines)))

    # ---------------------------------------------------------------- cartera y largo plazo
    cart = (U.load_json(os.path.join(U.CFG, "cartera.json"), {}) or {}).get("posiciones", [])
    lp = (U.load_json(os.path.join(U.CFG, "largo_plazo.json"), {}) or {}).get("acciones", [])
    pr = positions_prices({p["ticker"] for p in cart} | {a["ticker"] for a in lp})
    plines = []
    for p in cart:
        q = pr.get(p["ticker"])
        if not q:
            continue
        gain = (q["close"] / p["entrada"] - 1) * 100
        to_stop = (q["close"] / p["stop"] - 1) * 100
        warn = []
        if q["close"] <= p["stop"]:
            warn.append("⛔ en el stop")
        elif to_stop < 3:
            warn.append("⚠️ a menos del 3% del stop")
        if q["ma50"] and q["close"] < q["ma50"]:
            warn.append("⚠️ bajo la MM50")
        if gain >= 20:
            warn.append("💰 +20%: valora vender una parte")
        plines.append(f"<b>{esc(p['ticker'])}</b> {money(q['close'])} ({pc((q['close'] / q['prev'] - 1) * 100)} hoy) · "
                      f"{pc(gain)} desde la entrada · stop {money(p['stop'])} ({pc(-to_stop)})" + (" · " + " · ".join(warn) if warn else ""))
        if warn:
            key = f"pos:{p['ticker']}:{as_of}:{'|'.join(warn)}"
            out_sent.add(key)
            if key not in sent and not new_session:
                news.append(f"Cartera: <b>{esc(p['ticker'])}</b> " + " · ".join(warn))
    if plines:
        summary.append("<b>Tu cartera</b>\n" + "\n".join(plines))
    llines = []
    for a in lp:
        q = pr.get(a["ticker"])
        if not q:
            continue
        obj = a.get("precio_objetivo")
        tgt = ""
        if obj:
            gap = (q["close"] / obj - 1) * 100
            tgt = f" · objetivo {money(obj)} " + ("🎯 <b>¡alcanzado!</b>" if q["close"] <= obj else f"(le falta {pc(-gap)})")
            key = f"lp:{a['ticker']}:{obj}"
            if q["close"] <= obj:
                out_sent.add(key)
                if key not in sent:
                    news.append(f"🎯 <b>{esc(a['ticker'])}</b> llega a tu precio objetivo de largo plazo: {money(q['close'])} (objetivo {money(obj)}).")
        nota = f" · {esc(a['nota'])}" if a.get("nota") else ""
        llines.append(f"<b>{esc(a['ticker'])}</b> {money(q['close'])} ({pc((q['close'] / q['prev'] - 1) * 100)} hoy, "
                      f"{pc((q['close'] / q['hi52'] - 1) * 100)} desde máximo de 52 sem.){tgt}{nota}")
    if llines:
        summary.append("<b>Largo plazo</b>\n" + "\n".join(llines))

    # ---------------------------------------------------------------- envío
    head = f"📊 <b>Panel de KIKE</b> · cierre del {fdate(as_of)}"
    if first:
        head += "\nAlertas activadas. A partir de ahora recibirás un resumen tras cada cierre y avisos durante la sesión."
    if new_session or first:
        changes = [n for n in news if not n.startswith("<b>")]
        blocks = summary[:1] + (["<b>Novedades</b>" + chr(10) + chr(10).join(changes)] if changes else [])
        blocks += [n for n in news if n.startswith("<b>")] + summary[1:]
        msg = head + chr(10) * 2 + (chr(10) * 2).join(blocks)
        msg += f"\n\n<a href=\"{T.PANEL_URL}\">Abrir el panel</a>"
        T.send(msg)
    elif news:
        T.send(f"🔄 <b>Panel de KIKE</b> · actualización del {fdate(as_of)}\n\n" + "\n\n".join(news))
    else:
        print("Sin novedades: no se envía nada.")

    keep = {s for s in sent if s.split(":")[0] in ("lp",)} | out_sent
    with open(STATE, "w") as f:
        json.dump(dict(as_of=as_of, market=new_mk, cands=new_c, rs_lead=[r["ticker"] for r in lead_now],
                       sent=sorted(keep)), f, ensure_ascii=False, indent=0)


if __name__ == "__main__":
    main()
