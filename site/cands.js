(function () {
  const { L, f2, f1, sgn, MES, fdate, mk, mark, failed } = window.KP;
  window.kpCandle = window.kpCandle || {};

  // ---------------------------------------------------------------- calculadora (se guarda en el navegador)
  const load = (k, def) => { try { const v = localStorage.getItem(k); return v == null ? def : +v; } catch (e) { return def; } };
  const save = (k, v) => { try { localStorage.setItem(k, String(v)); } catch (e) { /* sin almacenamiento */ } };
  window.kpCap = window.kpCap || load("kp-capital", 25000);
  window.kpRisk = window.kpRisk || load("kp-riesgo", 1);
  document.querySelectorAll("#kp-capital").forEach((i) => {
    i.value = window.kpCap;
    i.addEventListener("change", () => { const v = +i.value; if (v > 0) { window.kpCap = v; save("kp-capital", v); dash.draw("cands"); } });
  });
  document.querySelectorAll("#kp-riesgo").forEach((i) => {
    i.value = window.kpRisk;
    i.addEventListener("change", () => { const v = +i.value; if (v > 0 && v <= 5) { window.kpRisk = v; save("kp-riesgo", v); dash.draw("cands"); } });
  });

  dash.draw("ncands", (el) => {
    const d = dash.data("resumen_cands");
    el.textContent = d.status === "ok" && d.data ? String(d.data[0].total) : "—";
  });
  dash.draw("nzone", (el) => {
    const d = dash.data("resumen_cands");
    el.textContent = d.status === "ok" && d.data ? String(d.data[0].accionables) : "—";
  });

  const TT_RULES = ["Precio sobre MM150 y MM200", "MM150 sobre MM200", "MM200 subiendo ≥1 mes", "MM50 sobre MM150 y MM200",
    "Precio sobre MM50", "≥30% sobre el mínimo de 52 sem.", "A ≤25% del máximo de 52 sem.", "RS ponderado ≥ +10 pts vs S&P 500"];
  const ST = { "En zona de compra": "st-zona", "Cerca de ruptura": "st-cerca", "Formando base": "st-base", "Extendida": "st-ext" };

  dash.draw("cands", (el) => {
    const d = dash.data("candidates");
    const P = dash.data("precios");
    const PW = dash.data("precios_sem");
    if (failed(el, d, "los candidatos")) return;
    el.replaceChildren(...d.data.map((c) => {
      const W = "ticker=" + c.ticker;
      const m = (tag, cls, field, txt) => mark(mk(tag, cls, txt), "candidates", field, W);
      const card = mk("article", "kp-cand " + (ST[c.status] || ""));
      card.id = "cand-" + c.ticker;

      // cabecera
      const head = mk("div", "kp-chead");
      const left = mk("div");
      left.append(m("div", "kp-tk", "ticker", c.ticker), mk("div", "kp-co", c.company + " · " + c.sector));
      const chips = mk("div", "kp-chips");
      chips.append(m("span", "kp-chip s", "status", c.status));
      const cv = mk("span", "kp-chip c-" + c.conviction.toLowerCase());
      cv.append("Convicción ", m("b", null, "conviction", c.conviction));
      chips.append(cv);
      const gr = mk("span", "kp-co");
      gr.append("nota ", m("b", null, "grade", c.grade), " · ", m("span", null, "score2", String(c.score2)), "/100");
      chips.append(gr);
      head.append(left, chips);

      // velas
      const cwrap = mk("div", "kp-cwrap");
      const rbar = mk("div", "kp-range kp-crange");
      const candle = mk("div", "kp-candle");
      candle.setAttribute("data-source", "precios precios_sem");
      const mode = window.kpCandle[c.ticker] || "3m";
      [["3m", "3M diario"], ["6m", "6M diario"], ["1y", "1A semanal"]].forEach(([k, t]) => {
        const b = mk("button", "kp-btn" + (k === mode ? " kp-on" : ""), t);
        b.type = "button";
        b.addEventListener("click", () => {
          window.kpCandle[c.ticker] = k;
          rbar.querySelectorAll("button").forEach((x) => x.classList.toggle("kp-on", x === b));
          paint(k);
        });
        rbar.append(b);
      });
      cwrap.append(rbar, candle);
      const paint = (k) => {
        const src = k === "1y" ? PW : P;
        if (src.status === "loading") { candle.classList.add("dash-skeleton"); return; }
        if (src.status !== "ok") { candle.replaceChildren(mk("p", "kp-err", "No se pudo cargar el gráfico.")); return; }
        const rows = src.data.filter((r) => r.ticker === c.ticker).sort((a, b) => d3.ascending(a.date, b.date));
        drawCandles(candle, c, rows, k);
      };

      // niveles y tamaño de posición
      const lv = mk("div", "kp-levels");
      const cell = (k, el2, sub) => { const b = mk("div"); b.append(mk("div", "kp-k", k), el2); if (sub) b.append(sub); return b; };
      const zone = mk("div", "kp-v");
      zone.append(m("span", null, "pivot", f2(c.pivot)), " – ", m("span", null, "buy_zone_high", f2(c.buy_zone_high)));
      const stopSub = mk("div", "kp-k");
      stopSub.append("riesgo -", m("span", null, "risk_pct", f1(c.risk_pct)), "% · ", m("span", null, "risk_per_share", f2(c.risk_per_share)), " $/acc.");
      const clSub = mk("div", "kp-k");
      clSub.append(m("span", c.dist_pivot_pct < 0 ? "kp-neg" : "kp-pos", "dist_pivot_pct", sgn(c.dist_pivot_pct)), " vs. pivot");
      const tg = mk("div", "kp-v");
      tg.append("2R ", m("span", null, "t2r", f2(c.t2r)), " · 3R ", m("span", null, "t3r", f2(c.t3r)));
      const tgSub = mk("div", "kp-k");
      tgSub.append("+20% (O'Neil): ", m("span", null, "t20", f2(c.t20)), " $");
      const riskAmt = window.kpCap * window.kpRisk / 100;
      const sh = Math.floor(riskAmt / c.risk_per_share);
      const amt = sh * c.pivot;
      const capPct = amt / window.kpCap * 100;
      const sz = mk("div", "kp-v", sh > 0 ? L.format(",d")(sh) + " acc. · " + L.format(",.0f")(amt) + " $" : "—");
      const szSub = mk("div", "kp-k", (capPct > 25 ? "supera el 25% del capital: limita a " + L.format(",d")(Math.floor(window.kpCap * 0.25 / c.pivot)) + " acc. · " : f1(capPct) + "% del capital · ")
        + "media posición: " + L.format(",d")(Math.floor(sh / 2)) + " acc.");
      lv.append(
        cell("Entrada recomendada (pivot)", m("div", "kp-v kp-entry", "pivot", f2(c.pivot) + " $")),
        cell("Zona de compra", zone),
        cell("Stop inicial", m("div", "kp-v", "stop", f2(c.stop) + " $"), stopSub),
        cell("Último cierre (" + fdate(c.close_date) + ")", m("div", "kp-v", "close", f2(c.close) + " $"), clSub),
        cell("Objetivos", tg, tgSub),
        cell("Tamaño (riesgo " + f1(window.kpRisk) + "% de " + L.format(",.0f")(window.kpCap) + " $)", sz, szSub)
      );

      const why = m("p", "kp-why", "why_entry", c.why_entry);

      // Minervini
      const mv = mk("div", "kp-mv");
      const ttHead = mk("div", "kp-mvh");
      ttHead.append(mk("b", null, "Trend Template "), m("span", c.tt_pass === 8 ? "kp-pos" : c.tt_pass >= 6 ? "kp-warnc" : "kp-neg", "tt_pass", String(c.tt_pass)), "/8");
      const ttl = mk("ul", "kp-tt");
      TT_RULES.forEach((rule, i) => {
        const ok = +c["tt_" + (i + 1)] === 1;
        const li = mk("li", ok ? "ok" : "ko");
        li.append(mark(mk("span", "kp-tick", ok ? "✓" : "✗"), "candidates", "tt_" + (i + 1), W), rule);
        ttl.append(li);
      });
      const facts2 = mk("ul", "kp-facts");
      const li2 = (lab, ...parts) => { const x = mk("li"); x.append(mk("b", null, lab + " "), ...parts); facts2.append(x); };
      li2("VCP:", m("span", c.vcp === "VCP válido" ? "kp-pos" : null, "vcp", c.vcp), " · contracciones ", m("span", null, "vcp_contractions", c.vcp_contractions),
        " · volumen mínimo de 10 días ", m("span", null, "vol_dry", L.format(",.2f")(c.vol_dry)), "× la media");
      li2("RS:", "ponderado ", m("span", null, "rs_weighted", L.format("+,.1f")(c.rs_weighted)), " pts vs. S&P 500 · línea RS ",
        m("span", c.rs_line_high ? "kp-pos" : null, "rs_line_high", c.rs_line_high ? "en máximos de 52 sem." : "por debajo de máximos"),
        c.rs_lead ? " (adelanta al precio: señal fuerte)" : "");
      li2("Grupo:", m("span", null, "industry", c.industry), " · puesto ", m("span", null, "industry_rank", String(c.industry_rank)),
        " de " + c.industry_total + " (percentil ", m("span", null, "industry_pctl", String(c.industry_pctl)), ") · sector ", m("span", null, "sector_name", c.sector_name),
        " (", m("span", null, "sector_quadrant", c.sector_quadrant), ")");
      li2("52 semanas:", m("span", null, "from_hi52", sgn(c.from_hi52)), " desde máximo · ", m("span", null, "from_lo52", sgn(c.from_lo52)), " desde mínimo");
      li2("Resultados:", m("span", null, "earnings_flag", c.earnings_flag));
      mv.append(ttHead, ttl, facts2);

      // CAN SLIM (plegado)
      const det = mk("details", "kp-cdet");
      det.append(mk("summary", null, "Detalle CAN SLIM"));
      const facts = mk("ul", "kp-facts");
      const li = (lab, ...parts) => { const x = mk("li"); x.append(mk("b", null, lab + " "), ...parts); facts.append(x); };
      li("Base:", m("span", null, "base", c.base), " · ", m("span", null, "base_weeks", f1(c.base_weeks)), " semanas · profundidad ",
        m("span", null, "base_depth_pct", f1(c.base_depth_pct)), "% (mínimo ", m("span", null, "base_low", f2(c.base_low)), " $)");
      li("C:", m("span", null, "fundamentals", c.fundamentals));
      li("N:", m("span", null, "catalyst", c.catalyst));
      li("L:", m("span", null, "rs_vs_spx_3m", sgn(c.rs_vs_spx_3m)), " frente al S&P 500 en 3 meses · ",
        m("span", null, "vs_sma50_pct", sgn(c.vs_sma50_pct)), " sobre su media de 50 sesiones");
      li("S:", "volumen del último día ", m("span", null, "vol_ratio", L.format(",.2f")(c.vol_ratio)), "× su media de 50 sesiones");
      det.append(facts);

      // puntuaciones
      const bar = (label, v, field) => {
        const sc = mk("div", "kp-score");
        const bi = mk("i");
        bi.style.setProperty("--kp-w", v + "%");
        bi.style.setProperty("--kp-sc", v >= 75 ? "var(--color-ok)" : v >= 55 ? "var(--color-warn)" : "var(--color-bad)");
        sc.append(label, bi, m("b", null, field, String(v)), "/100");
        return sc;
      };
      const note = mk("div", "kp-co");
      note.append("Ajustes: ", m("span", null, "conviction_note", c.conviction_note));

      card.append(head, cwrap, lv, why, mv, det, bar("Puntuación CAN SLIM", c.score, "score"), bar("Convicción 2.0", c.score2, "score2"), note);
      requestAnimationFrame(() => paint(mode));
      return card;
    }));
  });

  function drawCandles(box, c, all, k) {
    box.classList.remove("dash-skeleton");
    if (!all.length) { box.replaceChildren(mk("p", "kp-note", "Sin datos de precio.")); return; }
    const weekly = k === "1y";
    const cl = all.map((r) => +r.close);
    const n1 = weekly ? 10 : 50, n2 = weekly ? 30 : k === "6m" ? 200 : 21;
    const ma1 = cl.map((_, i) => (i >= n1 - 1 ? d3.mean(cl.slice(i - n1 + 1, i + 1)) : null));
    let ma2;
    if (weekly || k === "6m") ma2 = cl.map((_, i) => (i >= n2 - 1 ? d3.mean(cl.slice(i - n2 + 1, i + 1)) : null));
    else { const kk = 2 / 22; let e = cl[0]; ma2 = cl.map((v, i) => (i === 0 ? e : (e = v * kk + e * (1 - kk)))); }
    const take = k === "3m" ? 63 : k === "6m" ? 126 : 53;
    const off = Math.max(0, all.length - take);
    const rows = all.slice(off), s1 = ma1.slice(off), s2 = ma2.slice(off);
    const W = Math.max(260, box.clientWidth || 300), Hp = 160, Hv = 38, H = Hp + Hv + 22;
    const m = { l: 4, r: 62, t: 6 };
    const x = d3.scaleBand().domain(rows.map((r) => r.date)).range([m.l, W - m.r]).padding(0.25);
    const lo = d3.min([d3.min(rows, (r) => +r.low), c.stop]) * 0.985;
    const hi = d3.max([d3.max(rows, (r) => +r.high), c.buy_zone_high]) * 1.01;
    const y = d3.scaleLinear().domain([lo, hi]).range([m.t + Hp, m.t]);
    const yv = d3.scaleLinear().domain([0, d3.max(rows, (r) => +r.volume)]).range([m.t + Hp + Hv, m.t + Hp + 6]);
    const svg = d3.create("svg").attr("width", W).attr("height", H).attr("role", "img")
      .attr("aria-label", `${c.ticker}: velas ${weekly ? "semanales" : "diarias"} de ${fdate(rows[0].date, true)} a ${fdate(rows[rows.length - 1].date, true)}, pivot ${f2(c.pivot)}, stop ${f2(c.stop)}`);
    const x0 = m.l, x1 = W - m.r;
    svg.append("rect").attr("x", x0).attr("width", x1 - x0).attr("y", y(c.buy_zone_high)).attr("height", y(c.pivot) - y(c.buy_zone_high))
      .style("fill", "var(--color-ok)").style("opacity", 0.14);
    const vol = svg.append("g");
    rows.forEach((r) => {
      const up = +r.close >= +r.open;
      vol.append("rect").attr("x", x(r.date)).attr("width", x.bandwidth()).attr("y", yv(+r.volume)).attr("height", yv(0) - yv(+r.volume))
        .style("fill", up ? "var(--color-ok)" : "var(--color-bad)").style("opacity", 0.45);
    });
    const line = (vals, color) => svg.append("path")
      .datum(rows.map((r, i) => [x(r.date) + x.bandwidth() / 2, vals[i]]).filter((p) => p[1] != null))
      .attr("d", d3.line().x((p) => p[0]).y((p) => y(p[1]))).attr("fill", "none").style("stroke", color).attr("stroke-width", 1.4);
    line(s1, dash.colors[0]);
    line(s2, dash.colors[1]);
    const g = svg.append("g");
    rows.forEach((r) => {
      const up = +r.close >= +r.open;
      const col = up ? "var(--color-ok)" : "var(--color-bad)";
      const cx = x(r.date) + x.bandwidth() / 2;
      g.append("line").attr("x1", cx).attr("x2", cx).attr("y1", y(+r.high)).attr("y2", y(+r.low)).style("stroke", col);
      g.append("rect").attr("x", x(r.date)).attr("width", Math.max(1, x.bandwidth()))
        .attr("y", y(Math.max(+r.open, +r.close))).attr("height", Math.max(1, Math.abs(y(+r.open) - y(+r.close)))).style("fill", col);
    });
    const hline = (v, color, label) => {
      svg.append("line").attr("x1", x0).attr("x2", x1).attr("y1", y(v)).attr("y2", y(v)).style("stroke", color).attr("stroke-width", 1.2).attr("stroke-dasharray", "4 3");
      svg.append("text").attr("class", "kp-cl").attr("x", x1 + 4).attr("y", y(v) + 3).style("fill", color).text(label + " " + f2(v));
    };
    hline(c.pivot, "var(--color-fg)", "Pivot");
    hline(c.stop, "var(--color-bad)", "Stop");
    svg.append("text").attr("class", "kp-cl").attr("x", x1 + 4).attr("y", y(c.buy_zone_high) + 3).style("fill", "var(--color-ok)").text("+5% " + f2(c.buy_zone_high));
    const months = rows.filter((r, i) => i === 0 || r.date.slice(5, 7) !== rows[i - 1].date.slice(5, 7));
    const every = k === "1y" ? 2 : 1;
    months.forEach((r, i) => { if (i % every === 0) svg.append("text").attr("class", "kp-cl").attr("x", x(r.date)).attr("y", H - 4).style("fill", "var(--cds-text-secondary)").text(MES[+r.date.slice(5, 7) - 1]); });
    const rule = svg.append("line").attr("y1", m.t).attr("y2", m.t + Hp + Hv).style("stroke", "var(--cds-chart-axis)").style("display", "none");
    const tip = mk("div", "kp-tip");
    tip.hidden = true;
    svg.append("rect").attr("x", x0).attr("y", m.t).attr("width", x1 - x0).attr("height", Hp + Hv).attr("fill", "transparent")
      .on("pointermove", (ev) => {
        const [px] = d3.pointer(ev);
        const i = Math.max(0, Math.min(rows.length - 1, Math.round((px - x0 - x.step() * x.paddingOuter()) / x.step() - 0.5)));
        const r = rows[i];
        const cx = x(r.date) + x.bandwidth() / 2;
        rule.attr("x1", cx).attr("x2", cx).style("display", null);
        tip.replaceChildren(mk("b", null, (weekly ? "Semana del " : "") + fdate(r.date, true)),
          mk("div", null, "A " + f2(+r.open) + " · Max " + f2(+r.high)),
          mk("div", null, "Min " + f2(+r.low) + " · C " + f2(+r.close)),
          mk("div", "kp-tipm", "Vol. " + L.format(",.0f")(+r.volume)));
        tip.hidden = false;
        const tw = tip.offsetWidth;
        tip.style.left = Math.max(0, cx + 10 + tw > W ? cx - tw - 10 : cx + 10) + "px";
        tip.style.top = "8px";
      })
      .on("pointerleave", () => { tip.hidden = true; rule.style("display", "none"); });
    const leg = mk("div", "kp-cleg");
    const sw = (color, text) => { const s = mk("span", null, text); s.style.setProperty("--kp-c", color); return s; };
    leg.append(sw(dash.colors[0], weekly ? "Media 10 sem. (≈50 d)" : "Media 50"), sw(dash.colors[1], weekly ? "Media 30 sem. (≈150 d)" : k === "6m" ? "Media 200" : "Exp. 21"),
      sw("var(--color-ok)", "Zona de compra"), sw("var(--color-bad)", "Stop"));
    box.replaceChildren(svg.node(), tip, leg);
  }
})();
