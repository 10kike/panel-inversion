(function () {
  const { L, f2, f1, sgn, MES, fdate, mk, failed } = window.KP;
  // estilos y explicación de la ficha CAN SLIM (se añaden desde aquí)
  (function () {
    if (!document.getElementById("kp-cs-style")) {
      const stl = document.createElement("style");
      stl.id = "kp-cs-style";
      stl.textContent = `
.kp-cs { display: inline-flex; gap: 2px; align-items: center; white-space: nowrap; }
.kp-csl { display: inline-block; width: 16px; height: 18px; line-height: 18px; text-align: center; font-size: 10px; font-weight: 700; border-radius: 3px; color: #fff; }
.kp-cs.big .kp-csl { width: 24px; height: 24px; line-height: 24px; font-size: 13px; }
.kp-csl.ok { background: var(--color-ok); }
.kp-csl.mid { background: var(--color-warn); }
.kp-csl.ko { background: var(--color-bad); }
.kp-csl.na { background: transparent; color: var(--color-fg-muted); border: 1px dashed var(--color-border-line); }
.kp-csn { margin-left: 5px; font-size: 11px; font-weight: 600; color: var(--color-fg-muted); }
.kp-cswrap { grid-column: 1 / -1; }
.kp-cstab td { white-space: normal; vertical-align: top; font-size: 12px; }
.kp-cstab .kp-csreq { color: var(--color-fg-muted); max-width: 260px; }
.kp-cstab .kp-csdata { min-width: 260px; }
.kp-sig { display: inline-block; margin: 1px 3px 1px 0; padding: 1px 5px; border-radius: 3px; font-size: 10px; font-weight: 700; white-space: nowrap; border: 1px solid var(--color-border-line); color: var(--color-fg-muted); }
.kp-sig.on { background: var(--color-ok); border-color: var(--color-ok); color: #fff; }
.kp-gchg { margin-left: 4px; font-size: 10px; font-weight: 700; }
`;
      document.head.append(stl);
    }
    const dl = document.querySelector("#metodo dl");
    if (dl && !document.getElementById("kp-cs-dt")) {
      const tmp = document.createElement("div");
      tmp.innerHTML = `<dt>Escáner: ficha CAN SLIM</dt><dd>Cada letra se evalúa con datos de la acción: verde = cumple, ámbar = a medias, rojo = no cumple, punteado = sin datos.
        <b>C</b>: BPA ≥ 25% frente al mismo trimestre del año anterior en los 2 últimos trimestres seguidos (o el último ≥ 25% y acelerando) y ventas ≥ 20% o acelerando. Un solo trimestre bueno cuenta a medias. Se muestran los 3 últimos trimestres.
        <b>A</b>: BPA anual ≥ 25% en los últimos años y ROE ≥ 17%.
        <b>N</b>: rompe el pivot de una base (verde si lo hace con volumen ≥ 1,4× la media o desde un VCP); cerca del pivot o en máximos sin base = a medias.
        <b>S</b>: volumen alza/baja ≥ 1,2 y volumen seco en la base o fuerte en la ruptura; se muestra también si la empresa recompra acciones.
        <b>L</b>: RS ≥ 80 en un grupo de la mitad más fuerte; se indica si la línea RS está en máximos.
        <b>I</b>: más fondos aumentando que reduciendo posición y más entradas que salidas en el último trimestre (informes 13F, vía nasdaq.com).
        <b>M</b>: la aguja del mercado; es igual para todas y no suma en la nota, que va de 0 a 6.
        Fuentes: BPA, ventas, acciones y fechas de resultados de stockanalysis.com (Yahoo de respaldo); ROE de Yahoo; institucionales de nasdaq.com.</dd>
        <dt>Escáner: señales</dt><dd><b>RS↑</b>: la línea RS (precio dividido entre el S&amp;P 500) marca máximo de 52 semanas en las 5 últimas sesiones. <b>RS antes</b>: lo hace con el precio todavía por debajo de su máximo; es la señal que más buscan O'Neil y Minervini, porque la acción ya lidera antes de romper.
        <b>PP</b>: pocket pivot en las 5 últimas sesiones: sesión alcista con más volumen que cualquier sesión bajista de las 10 anteriores, por encima de la media de 50 y cerca de la de 10; es una entrada temprana dentro de la base.
        <b>Grupo ▲/▼</b>: puestos que ha subido o bajado el grupo industrial en las últimas 4 semanas; los líderes suelen salir de grupos que escalan puestos.
        <b>Resultados</b>: fecha de la próxima presentación; «est.» si la empresa aún no la ha anunciado y se calcula sumando un trimestre a la última.</dd>`;
      tmp.firstElementChild.id = "kp-cs-dt";
      const ref = [...dl.querySelectorAll("dt")].find((d) => d.textContent.startsWith("Escáner: volumen"));
      [...tmp.children].forEach((n) => dl.insertBefore(n, ref || null));
    }
  })();
  const st = (window.kpScan = window.kpScan || { filter: "todas", sort: "rs_rating", dir: -1, all: false, open: null });

  const FILTERS = [
    ["todas", "Todas"],
    ["pivot", "Cerca del pivot (±5%)"],
    ["vcp", "Con VCP"],
    ["nuevas", "Nuevas hoy"],
    ["base", "Base válida"],
    ["canslim", "CAN SLIM ≥ 5 de 6"],
    ["rsline", "Línea RS en máximos"],
    ["pp", "Pocket pivot"],
    ["grupo", "Grupo mejorando"],
  ];
  const COLS = [
    ["rank", "#", (r) => String(r.rank)],
    ["ticker", "Ticker", null],
    ["rs_rating", "RS", (r) => String(r.rs_rating)],
    ["group_rank", "Grupo industrial", null],
    ["cs_score", "CAN SLIM", null],
    ["close", "Precio", (r) => f2(r.close)],
    ["dist_pivot", "Vs. pivot", (r) => sgn(r.dist_pivot)],
    ["status", "Estado", (r) => r.status],
    ["base_weeks", "Base", (r) => (r.base_weeks >= 3 ? f1(r.base_weeks) + " sem · -" + f1(r.base_depth) + "%" : "—")],
    ["vcp", "VCP", (r) => (r.vcp === "VCP válido" ? "✓ válido" : r.vcp === "VCP en formación" ? "en formación" : "—")],
    ["signals", "Señales", null],
    ["eps_q", "BPA trim.", (r) => (r.eps_q == null ? "—" : r.eps_q === 999 ? "a beneficios" : (r.eps_q > 0 ? "+" : "") + r.eps_q + "%")],
    ["sales_q", "Ventas trim.", (r) => (r.sales_q == null ? "—" : (r.sales_q > 0 ? "+" : "") + r.sales_q + "%")],
    ["ud_ratio", "Vol. alza/baja", (r) => L.format(",.2f")(r.ud_ratio)],
    ["earnings_days", "Resultados", (r) => (r.earnings_days == null ? "—" : r.earnings_days < 0 ? "—" : "en " + r.earnings_days + " d" + (r.earnings_est ? " (est.)" : ""))],
    ["score", "Puntos", (r) => String(r.score)],
  ];

  function pass(r) {
    if (st.filter === "pivot") return r.dist_pivot >= -5 && r.dist_pivot <= 5 && r.base_weeks >= 3;
    if (st.filter === "vcp") return r.vcp !== "Sin VCP";
    if (st.filter === "nuevas") return r.is_new;
    if (st.filter === "base") return r.base === "Base válida";
    if (st.filter === "canslim") return (r.cs_score || 0) >= 5;
    if (st.filter === "rsline") return !!r.rs_line_high;
    if (st.filter === "pp") return !!r.pocket_pivot;
    if (st.filter === "grupo") return (r.group_rank_chg || 0) >= 10;
    return true;
  }

  dash.draw("scankpis", (el) => {
    const d = dash.data("scanner_summary");
    if (failed(el, d, "el resumen del escáner")) return;
    const s = d.data[0];
    const box = (cls, k, v, sub) => {
      const b = mk("div", "kp-kpi " + cls);
      b.append(mk("div", "kp-k", k), mk("div", "kp-v", v));
      if (sub) b.append(mk("div", "kp-s", sub));
      return b;
    };
    el.replaceChildren(
      box("", "Acciones analizadas", L.format(",d")(s.analysed), "líquidas de " + L.format(",d")(s.listed || 0) + " cotizadas"),
      box(s.tt_pct >= 20 ? "kp-ok" : s.tt_pct >= 10 ? "kp-warn" : "kp-bad", "Cumplen el Trend Template", L.format(",d")(s.trend_template), f1(s.tt_pct) + "% del universo"),
      box("kp-ok", "Líderes (TT + RS ≥ 80)", L.format(",d")(s.finalists), "capitalización ≥ 500 M$"),
      box(s.near_pivot ? "kp-ok" : "", "A ±5% del pivot", String(s.near_pivot), "candidatas a ruptura"),
      box(s.new_today ? "kp-warn" : "", "Nuevas hoy", String(s.new_today), "entran hoy en la lista")
    );
  });

  dash.draw("scanfilters", (el) => {
    el.replaceChildren(...FILTERS.map(([k, t]) => {
      const b = mk("button", "kp-btn" + (st.filter === k ? " kp-on" : ""), t);
      b.type = "button";
      b.addEventListener("click", () => { st.filter = k; st.open = null; dash.draw("scanfilters"); dash.draw("scantable"); });
      return b;
    }));
  });

  dash.draw("scantable", (el) => {
    const d = dash.data("scanner");
    const P = dash.data("scanner_prices");
    if (failed(el, d, "el escáner")) return;
    d.data.forEach((r) => { r.signals = (r.rs_line_lead ? 3 : r.rs_line_high ? 2 : 0) + (r.pocket_pivot ? 1 : 0); });
    let rows = d.data.filter(pass);
    const k = st.sort;
    rows = rows.slice().sort((a, b) => {
      const x = a[k], y = b[k];
      if (x == null && y == null) return 0;
      if (x == null) return 1;
      if (y == null) return -1;
      return (typeof x === "string" ? x.localeCompare(y) : x - y) * st.dir;
    });
    const total = rows.length;
    if (!st.all) rows = rows.slice(0, 30);
    const table = mk("table", "kp-table kp-scan");
    const thead = mk("thead");
    const hr = mk("tr");
    COLS.forEach(([key, label]) => {
      const th = mk("th", key === "ticker" || key === "status" ? "kp-left" : null, label + (st.sort === key ? (st.dir < 0 ? " ▼" : " ▲") : ""));
      th.style.cursor = "pointer";
      th.addEventListener("click", () => {
        if (st.sort === key) st.dir = -st.dir; else { st.sort = key; st.dir = key === "ticker" || key === "dist_pivot" || key === "group_rank" || key === "rank" ? 1 : -1; }
        dash.draw("scantable");
      });
      hr.append(th);
    });
    thead.append(hr);
    const tb = mk("tbody");
    rows.forEach((r) => {
      const tr = mk("tr", "kp-srow" + (st.open === r.ticker ? " open" : ""));
      COLS.forEach(([key, , fmt]) => {
        let td;
        if (key === "ticker") {
          td = mk("td", "kp-left");
          td.append(mk("b", "kp-stk", r.ticker));
          if (r.is_new) td.append(mk("span", "kp-new", "nueva"));
          td.append(mk("div", "kp-co", r.company));
        } else if (key === "signals") {
          td = mk("td", "kp-left");
          td.append(...sigChips(r));
        } else if (key === "cs_score") {
          td = mk("td", "kp-left");
          td.append(csBadges(r, false));
        } else if (key === "group_rank") {
          td = mk("td", "kp-left kp-grp");
          const nm = mk("div", "kp-gname", r.group && r.group !== "—" ? r.group : "sin clasificar");
          nm.title = (r.group_sector || "") + " · " + (r.group || "");
          td.append(nm);
          if (r.group_rank) {
            const top = r.group_rank <= Math.ceil(r.group_total * 0.2);
            const mid = r.group_rank <= Math.ceil(r.group_total * 0.5);
            td.append(mk("span", "kp-grank " + (top ? "kp-pos" : mid ? "" : "kp-neg"), "#" + r.group_rank + " de " + r.group_total));
            if (r.group_rank_chg) {
              const g = mk("span", "kp-gchg " + (r.group_rank_chg > 0 ? "kp-pos" : "kp-neg"), (r.group_rank_chg > 0 ? "▲" : "▼") + Math.abs(r.group_rank_chg));
              g.title = (r.group_rank_chg > 0 ? "Ha subido " : "Ha bajado ") + Math.abs(r.group_rank_chg) + " puestos en 4 semanas";
              td.append(g);
            }
          }
        } else {
          let cls = key === "status" ? "kp-left" : null;
          if (key === "dist_pivot") cls = r.dist_pivot >= 0 && r.dist_pivot <= 5 ? "kp-pos" : r.dist_pivot > 5 ? "kp-warnc" : null;
          if (key === "rs_rating") cls = r.rs_rating >= 90 ? "kp-pos" : null;
          if (key === "eps_q" || key === "sales_q") cls = r[key] == null ? null : r[key] >= (key === "eps_q" ? 25 : 20) ? "kp-pos" : r[key] < 0 ? "kp-neg" : null;
          if (key === "earnings_days") cls = r.earnings_days != null && r.earnings_days >= 0 && r.earnings_days <= 21 ? "kp-warnc" : null;
          if (key === "ud_ratio") cls = r.ud_ratio >= 1.2 ? "kp-pos" : r.ud_ratio < 0.9 ? "kp-neg" : null;
          td = mk("td", cls, fmt(r));
        }
        tr.append(td);
      });
      tr.addEventListener("click", () => { st.open = st.open === r.ticker ? null : r.ticker; dash.draw("scantable"); });
      tb.append(tr);
      if (st.open === r.ticker) {
        const tr2 = mk("tr", "kp-sdet");
        const td = mk("td");
        td.colSpan = COLS.length;
        td.append(detail(r, P));
        tr2.append(td);
        tb.append(tr2);
      }
    });
    table.append(thead, tb);
    const wrap = mk("div", "kp-tablewrap");
    wrap.append(table);
    const foot = mk("div", "kp-sfoot");
    foot.append(mk("span", "kp-note", "Mostrando " + rows.length + " de " + total + ". Pulsa una fila para ver el gráfico y el detalle; pulsa una cabecera para ordenar. "));
    if (total > 30) {
      const b = mk("button", "kp-btn", st.all ? "Ver solo 30" : "Ver todas (" + total + ")");
      b.type = "button";
      b.addEventListener("click", () => { st.all = !st.all; dash.draw("scantable"); });
      foot.append(b);
    }
    if (!total) {
      el.replaceChildren(mk("p", "kp-note", "Ninguna acción cumple este filtro hoy."));
      return;
    }
    el.replaceChildren(wrap, foot);
  });

  function sigChips(r) {
    const out = [];
    const chip = (on, txt, tip) => { const c = mk("span", "kp-sig" + (on ? " on" : ""), txt); c.title = tip; out.push(c); };
    if (r.rs_line_lead) chip(true, "RS antes", "Línea RS en máximos de 52 semanas con el precio aún por debajo de su máximo");
    else if (r.rs_line_high) chip(false, "RS↑", "Línea RS en máximos de 52 semanas");
    if (r.pocket_pivot) chip(true, "PP " + fdate(r.pocket_pivot), "Pocket pivot: volumen " + L.format(",.2f")(r.pocket_ratio) + "× la mayor sesión bajista de los 10 días previos");
    if (!out.length) out.push(mk("span", "kp-note", "—"));
    return out;
  }
  const CS_LET = ["C", "A", "N", "S", "L", "I", "M"];
  const CS_TXT = {
    C: "Beneficios trimestrales: BPA ≥ 25% frente al mismo trimestre del año anterior en 2 trimestres seguidos (o acelerando) y ventas ≥ 20% o acelerando",
    A: "Beneficios anuales: BPA ≥ 25% al año en los últimos 3 años y ROE ≥ 17%",
    N: "Algo nuevo: el precio rompe una base correcta hacia máximos (producto, gestión o máximo nuevo)",
    S: "Oferta y demanda: volumen alto en la ruptura, acumulación y pocas acciones nuevas",
    L: "Líder: RS Rating ≥ 80 dentro de un grupo industrial fuerte",
    I: "Institucionales: cada vez más fondos comprando, mejor que vendiendo",
    M: "Mercado: tendencia alcista confirmada (3 de cada 4 acciones siguen al mercado)",
  };
  function csBadges(r, big) {
    const box = mk("span", "kp-cs" + (big ? " big" : ""));
    const v = r.cs || {};
    CS_LET.forEach((k) => {
      const x = v[k];
      const b = mk("span", "kp-csl " + (x == null ? "na" : x >= 1 ? "ok" : x > 0 ? "mid" : "ko"), k);
      b.title = k + ": " + ((r.cs_why || {})[k] || "sin datos");
      box.append(b);
    });
    if (!big) box.append(mk("span", "kp-csn", (r.cs_score != null ? String(r.cs_score).replace(".", ",") : "—") + "/6"));
    return box;
  }
  window.KPS = {
    csBadges, sigChips,
    open(tk) {
      st.filter = "todas"; st.all = true; st.open = tk;
      dash.draw("scanfilters"); dash.draw("scantable");
      const row = [...document.querySelectorAll(".kp-scan .kp-srow")].find((r) => r.textContent.includes(tk));
      const target = row || document.getElementById("escaner");
      if (target && target.scrollIntoView) target.scrollIntoView({ behavior: "smooth", block: "start" });
    },
  };
  const pc = (g) => (g == null ? "pérdidas" : g === 999 ? "a beneficios" : (g > 0 ? "+" : "") + g + "%");
  function csTable(r) {
    const t = mk("table", "kp-table kp-cstab");
    const tb = mk("tbody");
    const v = r.cs || {};
    const data = {
      C: () => {
        const e = (r.eps_hist || []).map((x) => x.q.replace("T", " T") + ": " + pc(x.g)).join(" · ");
        const s2 = (r.sales_hist || []).map((x) => x.q.replace("T", " T") + ": " + pc(x.g)).join(" · ");
        return "BPA a/a: " + (e || "sin dato") + (r.eps_accel ? " → acelera ✓" : "") + " ¶ Ventas a/a: " + (s2 || "sin dato") + (r.sales_accel ? " → acelera ✓" : "");
      },
      A: () => "BPA anual: " + ((r.eps_annual || []).map((x) => x.y + ": " + pc(x.g)).join(" · ") || "sin dato") + " ¶ ROE: " + (r.roe != null ? r.roe + "%" : "sin dato"),
      N: () => r.status + (r.breakout_date ? " · rompió el " + fdate(r.breakout_date, true) + (r.breakout_vol ? " con " + L.format(",.2f")(r.breakout_vol) + "× su volumen medio" : "") : "") +
        " · pivot " + f2(r.pivot) + " $ (" + sgn(r.dist_pivot) + ") · " + r.base + (r.vcp !== "Sin VCP" ? " · " + r.vcp : "") +
        (r.pocket_pivot ? " ¶ Pocket pivot el " + fdate(r.pocket_pivot, true) + " (volumen " + L.format(",.2f")(r.pocket_ratio) + "× la mayor sesión bajista previa)" : ""),
      S: () => "Volumen alza/baja (50 sesiones): " + L.format(",.2f")(r.ud_ratio) + " · volumen mínimo en la base " + L.format(",.2f")(r.vol_dry) + "× la media" +
        (r.shares_chg != null ? " ¶ Acciones en circulación: " + (r.shares_chg > 0 ? "+" : "") + String(r.shares_chg).replace(".", ",") + "% en un año" + (r.shares_chg < 0 ? " (recompras)" : "") : ""),
      L: () => "RS Rating " + r.rs_rating + (r.group_rank ? " · grupo «" + r.group + "» puesto " + r.group_rank + " de " + r.group_total +
        (r.group_rank_chg ? " (" + (r.group_rank_chg > 0 ? "▲" : "▼") + Math.abs(r.group_rank_chg) + " en 4 semanas)" : "") : " · grupo sin clasificar") +
        (r.rs_line_lead ? " ¶ Línea RS en máximos antes que el precio ✓" : r.rs_line_high ? " ¶ Línea RS en máximos de 52 semanas" : " ¶ Línea RS sin máximos recientes"),
      I: () => (r.inst_increased == null ? "sin datos" :
        (r.inst_pct != null ? String(r.inst_pct).replace(".", ",") + "% del capital en instituciones · " : "") +
        (r.inst_holders ? r.inst_holders + " fondos con posición ¶ " : "") +
        r.inst_increased + " aumentan y " + r.inst_decreased + " reducen · " + (r.inst_new ?? 0) + " entran nuevos y " + (r.inst_soldout ?? 0) + " salen"),
      M: () => (r.cs_why || {}).M || "—",
    };
    CS_LET.forEach((k) => {
      const tr = mk("tr");
      const x = v[k];
      const verdict = x == null ? "sin datos" : x >= 1 ? "✓ cumple" : x > 0 ? "◐ a medias" : "✗ no cumple";
      const d = mk("td", "kp-left kp-csdata");
      String(data[k]()).split(" ¶ ").forEach((line, i) => { if (i) d.append(mk("br")); d.append(line); });
      tr.append(mk("td", "kp-left", null), mk("td", "kp-left kp-csreq", CS_TXT[k]), d,
        mk("td", "kp-left " + (x == null ? "" : x >= 1 ? "kp-pos" : x > 0 ? "kp-warnc" : "kp-neg"), verdict));
      tr.firstChild.append(csBadges({ cs: { [k]: x }, cs_why: r.cs_why }, true));
      tr.firstChild.querySelectorAll(".kp-csl").forEach((b) => { if (b.textContent !== k) b.remove(); });
      tb.append(tr);
    });
    t.append(tb);
    const wrap = mk("div", "kp-cswrap");
    wrap.append(mk("h4", "kp-h4", "Ficha CAN SLIM · " + String(r.cs_score).replace(".", ",") + " de 6 letras de la acción (M es el mercado)"), t);
    return wrap;
  }

  function detail(r, P) {
    const box = mk("div", "kp-sdetail");
    const chart = mk("div", "kp-candle");
    const info = mk("ul", "kp-facts");
    const li = (b, t) => { const x = mk("li"); x.append(mk("b", null, b + " "), t); info.append(x); };
    li("Empresa:", r.company + " · " + r.sector + " · " + r.industry + (r.mcap ? " · capitalización ≈ " + L.format(",.1f")(r.mcap) + " mil M$" : ""));
    li("Grupo industrial:", (r.group && r.group !== "—" ? r.group + " (" + r.group_sector + ")" : "sin clasificar") +
      (r.group_rank ? " · puesto " + r.group_rank + " de " + r.group_total + " grupos · RS mediano del grupo " + r.group_rs + " con " + r.group_size + " acciones líquidas" : ""));
    li("Base:", r.base + " desde el " + fdate(r.base_start, true) + " (" + f1(r.base_weeks) + " semanas, profundidad " + f1(r.base_depth) + "%). Pivot " + f2(r.pivot) + " $, zona de compra hasta " + f2(r.pivot * 1.05) + " $, stop orientativo " + f2(r.pivot * 0.93) + " $.");
    li("VCP:", r.vcp + " · contracciones " + r.vcp_contractions + " · volumen mínimo de 10 días " + L.format(",.2f")(r.vol_dry) + "× la media");
    li("Fuerza:", "RS Rating " + r.rs_rating + " · " + sgn(r.from_hi52) + " desde máximo de 52 sem. · " + sgn(r.vs_ma50) + " sobre su media de 50 · volumen al alza/a la baja " + L.format(",.2f")(r.ud_ratio));
    li("Crecimiento:", (r.fq ? "trimestre " + r.fq.replace("T", " T") + " frente al mismo de un año antes: " : "") +
      "BPA " + (r.eps_q == null ? "sin dato" : r.eps_q === 999 ? "pasa de pérdidas a beneficios" : sgn(r.eps_q)) +
      " · ventas " + (r.sales_q == null ? "sin dato" : sgn(r.sales_q)) + (r.fund_note ? " (" + r.fund_note + ")" : ""));
    li("Señales:", (r.rs_line_lead ? "línea RS en máximos antes que el precio" : r.rs_line_high ? "línea RS en máximos de 52 semanas" : "línea RS sin máximos recientes") +
      (r.pocket_pivot ? " · pocket pivot el " + fdate(r.pocket_pivot, true) : " · sin pocket pivot en 5 sesiones"));
    li("Resultados:", r.next_earnings ? fdate(r.next_earnings, true) + (r.earnings_est ? " (estimada: la empresa aún no la ha anunciado)" : "") +
      (r.earnings_days != null && r.earnings_days >= 0 && r.earnings_days <= 21 ? " (¡menos de 3 semanas!)" : "") : "sin fecha");
    li("Liquidez:", L.format(",.0f")(r.avg_dollar_vol) + " M$ negociados al día de media · en lista desde el " + fdate(r.first_seen, true));
    box.append(chart, info, csTable(r));
    requestAnimationFrame(() => {
      if (P.status !== "ok") { chart.replaceChildren(mk("p", "kp-note", P.status === "loading" ? "Cargando gráfico…" : "Gráfico no disponible.")); return; }
      const rows = P.data.filter((x) => x.ticker === r.ticker);
      if (!rows.length) { chart.replaceChildren(mk("p", "kp-note", "Gráfico disponible solo para las 100 primeras y las cercanas al pivot.")); return; }
      candles(chart, r, rows);
    });
    return box;
  }

  function candles(box, c, rows) {
    const W = Math.max(280, Math.min(box.clientWidth || 560, 760)), Hp = 170, Hv = 36, H = Hp + Hv + 22;
    const m = { l: 4, r: 62, t: 6 };
    const x = d3.scaleBand().domain(rows.map((r) => r.date)).range([m.l, W - m.r]).padding(0.25);
    const lo = d3.min(rows, (r) => +r.low) * 0.985, hi = d3.max([d3.max(rows, (r) => +r.high), c.pivot * 1.05]) * 1.01;
    const y = d3.scaleLinear().domain([lo, hi]).range([m.t + Hp, m.t]);
    const yv = d3.scaleLinear().domain([0, d3.max(rows, (r) => +r.volume)]).range([m.t + Hp + Hv, m.t + Hp + 6]);
    const svg = d3.create("svg").attr("width", W).attr("height", H).attr("role", "img")
      .attr("aria-label", c.ticker + ": velas diarias de 6 meses, pivot " + f2(c.pivot));
    const x0 = m.l, x1 = W - m.r;
    if (c.pivot * 1.05 > lo) svg.append("rect").attr("x", x0).attr("width", x1 - x0).attr("y", y(c.pivot * 1.05)).attr("height", Math.max(0, y(c.pivot) - y(c.pivot * 1.05)))
      .style("fill", "var(--color-ok)").style("opacity", 0.14);
    rows.forEach((r) => {
      const up = +r.close >= +r.open;
      svg.append("rect").attr("x", x(r.date)).attr("width", x.bandwidth()).attr("y", yv(+r.volume)).attr("height", yv(0) - yv(+r.volume))
        .style("fill", up ? "var(--color-ok)" : "var(--color-bad)").style("opacity", 0.45);
    });
    const line = (key, color) => svg.append("path")
      .datum(rows.filter((r) => r[key] != null && r[key] >= lo))
      .attr("d", d3.line().x((r) => x(r.date) + x.bandwidth() / 2).y((r) => y(r[key])))
      .attr("fill", "none").style("stroke", color).attr("stroke-width", 1.4);
    line("ma50", dash.colors[0]);
    line("ma200", dash.colors[1]);
    rows.forEach((r) => {
      const up = +r.close >= +r.open, col = up ? "var(--color-ok)" : "var(--color-bad)", cx = x(r.date) + x.bandwidth() / 2;
      svg.append("line").attr("x1", cx).attr("x2", cx).attr("y1", y(+r.high)).attr("y2", y(+r.low)).style("stroke", col);
      svg.append("rect").attr("x", x(r.date)).attr("width", Math.max(1, x.bandwidth())).attr("y", y(Math.max(+r.open, +r.close)))
        .attr("height", Math.max(1, Math.abs(y(+r.open) - y(+r.close)))).style("fill", col);
    });
    svg.append("line").attr("x1", x0).attr("x2", x1).attr("y1", y(c.pivot)).attr("y2", y(c.pivot)).style("stroke", "var(--color-fg)").attr("stroke-dasharray", "4 3");
    svg.append("text").attr("class", "kp-cl").attr("x", x1 + 4).attr("y", y(c.pivot) + 3).style("fill", "var(--color-fg)").text("Pivot " + f2(c.pivot));
    rows.filter((r, i) => i === 0 || r.date.slice(5, 7) !== rows[i - 1].date.slice(5, 7)).forEach((r) =>
      svg.append("text").attr("class", "kp-cl").attr("x", x(r.date)).attr("y", H - 4).style("fill", "var(--cds-text-secondary)").text(MES[+r.date.slice(5, 7) - 1]));
    const leg = mk("div", "kp-cleg");
    const sw = (color, t) => { const s = mk("span", null, t); s.style.setProperty("--kp-c", color); return s; };
    leg.append(sw(dash.colors[0], "Media 50"), sw(dash.colors[1], "Media 200"), sw("var(--color-ok)", "Zona de compra (pivot a +5%)"));
    box.replaceChildren(svg.node(), leg);
  }
})();
