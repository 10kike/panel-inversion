"""Lista del día por Telegram antes de la apertura de EE. UU.: los 5-10 mejores candidatos para vigilar.

Se elige entre las acciones del escáner (apartado 4) y los candidatos del apartado 5 que tienen una base de 3 semanas
o más y están a menos del 5% por debajo del pivot, o como mucho un 3% por encima (aún dentro de la zona de compra).
Se ordenan por nota CAN SLIM, RS, cercanía al pivot y señales (VCP, línea RS, pocket pivot, fuerza del grupo).
Para cada una: pivot, zona de compra, stop orientativo y volumen necesario para confirmar la ruptura.
"""
from __future__ import annotations

import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import update as U  # noqa: E402
import telegram as T  # noqa: E402

esc = T.esc
MIN_ITEMS, MAX_ITEMS = 5, 10


def rows(name):
    return U.load_json(os.path.join(U.OUT, name + ".json"), {"rows": []}).get("rows", [])


def money(x):
    return U.es(x, 2) + " $"


def pc(x, d=1):
    return ("+" if x > 0 else "") + U.es(x, d) + "%"


def score(r):
    d = r["dist_pivot"]
    s = (r.get("cs_score") or 0) * 10 + (r["rs_rating"] - 80) * 0.5
    s += 10 if r.get("vcp") == "VCP válido" else 5 if r.get("vcp") == "VCP en formación" else 0
    s += 8 if r.get("rs_line_lead") else 4 if r.get("rs_line_high") else 0
    s += 5 if r.get("pocket_pivot") else 0
    if r.get("group_rank") and r.get("group_total"):
        s += 5 if r["group_rank"] <= r["group_total"] * 0.2 else 2 if r["group_rank"] <= r["group_total"] * 0.5 else 0
    s += (10 - 2 * abs(d)) if d < 0 else 6 if d <= 3 else 0
    return s


def pick(scan, cand_tickers, lo=-5.0, hi=3.0):
    out = []
    for r in scan:
        if r.get("base_weeks", 0) < 3 or r.get("base") == "Base demasiado profunda":
            continue
        if not (lo <= r["dist_pivot"] <= hi):
            continue
        r = dict(r, ibd=r["ticker"] in cand_tickers, _s=score(r))
        out.append(r)
    out.sort(key=lambda r: -r["_s"])
    return out


def build(today_iso):
    scan = rows("scanner")
    cands = rows("candidates")
    cand_tickers = {c["ticker"] for c in cands}
    lst = pick(scan, cand_tickers)
    if len(lst) < MIN_ITEMS:
        lst = pick(scan, cand_tickers, lo=-8.0)
    # candidatos del apartado 5 que no salen en el escáner pero están cerca de su pivot
    in_list = {r["ticker"] for r in lst}
    extra = [c for c in cands if c["ticker"] not in in_list and -5 <= c.get("dist_pivot_pct", -99) <= 3]
    soon = [r for r in lst if r.get("earnings_days") is not None and 0 <= r["earnings_days"] <= 5]
    lst = [r for r in lst if r not in soon][:MAX_ITEMS]
    return lst, extra, soon


def message(today_iso):
    lst, extra, soon = build(today_iso)
    mk = rows("market")
    agenda = [e for e in (U.load_json(os.path.join(U.CFG, "agenda.json"), {}) or {}).get("events", []) if e["date"] == today_iso]
    d = date.fromisoformat(today_iso)
    head = f"☀️ <b>Lista del día</b> · {d.day}-{U.MES[d.month - 1]} (antes de la apertura de las 15:30 en España)"
    parts = [head]
    if mk:
        low = min(m["score"] for m in mk)
        zone = min(mk, key=lambda m: m["score"])["zone"]
        icon = "🟢" if low >= 67 else "🟡" if low >= 34 else "🔴"
        advice = ("mercado en tendencia: puedes operar con normalidad" if low >= 67 else
                  "mercado bajo presión: posiciones más pequeñas y solo las mejores rupturas" if low >= 34 else
                  "mercado en corrección: CAN SLIM aconseja no abrir compras nuevas o hacerlo muy pequeñas")
        parts.append(f"{icon} Mercado: «{esc(zone)}» (aguja {low}/100): {advice}.")
    if agenda:
        parts.append("📅 Hoy: " + "; ".join(f"{esc(e['time'])} {esc(e['event'])}" for e in agenda))
    if not lst:
        parts.append("Hoy no hay acciones del escáner con base válida cerca del pivot.")
    for i, r in enumerate(lst, 1):
        piv = r["pivot"]
        avg_sh = r["avg_dollar_vol"] * 1e6 / r["close"] if r.get("close") else None
        need = f" · para confirmar: más de {U.es(avg_sh * 1.4 / 1e6, 1)} M acciones en el día (1,4× su media)" if avg_sh else ""
        where = (f"a {pc(r['dist_pivot'])} del pivot" if r["dist_pivot"] < 0 else
                 f"ya {pc(r['dist_pivot'])} sobre el pivot, dentro de la zona de compra")
        sig = []
        if r.get("vcp") in ("VCP válido", "VCP en formación"):
            sig.append(r["vcp"] + (f" ({esc(r['vcp_contractions'])})" if r.get("vcp_contractions") not in (None, "—") else ""))
        if r.get("rs_line_lead"):
            sig.append("línea RS en máximos antes que el precio")
        elif r.get("rs_line_high"):
            sig.append("línea RS en máximos")
        if r.get("pocket_pivot"):
            sig.append("pocket pivot reciente")
        if r.get("ibd"):
            sig.append("también en la lista IBD (apartado 5)")
        grp = f" · grupo #{r['group_rank']} de {r['group_total']}" if r.get("group_rank") else ""
        earn = ""
        if r.get("earnings_days") is not None and r["earnings_days"] >= 0:
            earn = f" · resultados en {r['earnings_days']} d" + (" (est.)" if r.get("earnings_est") else "")
        parts.append(
            f"<b>{i}. {esc(r['ticker'])}</b> {esc(r.get('company', ''))[:30]} · cierre {money(r['close'])}, {where}\n"
            f"   Pivot {money(piv)} · zona de compra hasta {money(piv * 1.05)} · stop orientativo {money(piv * 0.93)} (−7%){need}\n"
            f"   CAN SLIM {U.es(r.get('cs_score') or 0, 1).replace(',0', '')}/6 · RS {r['rs_rating']}{grp}{earn}"
            + (f"\n   {'; '.join(sig)}" if sig else ""))
    if extra:
        parts.append("Del apartado 5 (lista IBD), también cerca del pivot: " + ", ".join(
            f"<b>{esc(c['ticker'])}</b> ({pc(c['dist_pivot_pct'])}, pivot {money(c['pivot'])})" for c in extra))
    if soon:
        parts.append("⚠️ Fuera de la lista por presentar resultados en 5 días o menos: " +
                     ", ".join(f"{esc(r['ticker'])} (en {r['earnings_days']} d)" for r in soon))
    parts.append("Te avisaré durante la sesión si alguna cruza su pivot, con el volumen proyectado. "
                 f"<a href=\"{T.PANEL_URL}\">Abrir el panel</a>")
    return "\n\n".join(parts), [r["ticker"] for r in lst]
