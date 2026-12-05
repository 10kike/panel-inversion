(function () {
  const { L, f1, sgn, mk, mark, failed } = window.KP;
  const QC = { "Liderando": "q-lead", "Mejorando": "q-imp", "Debilitándose": "q-weak", "Rezagado": "q-lag" };

  dash.draw("sectake", (el) => {
    const d = dash.data("sectors");
    if (d.status !== "ok") { el.textContent = "—"; return; }
    const lead = d.data.filter((s) => s.quadrant === "Liderando").sort((a, b) => b.rs_6m - a.rs_6m).slice(0, 3);
    el.textContent = lead.map((s) => s.sector).join(", ") || "ninguno";
  });
  dash.draw("seclag", (el) => {
    const d = dash.data("sectors");
    if (d.status !== "ok") { el.textContent = "—"; return; }
    const lag = d.data.slice().sort((a, b) => a.rs_6m - b.rs_6m)[0];
    el.textContent = lag ? lag.sector : "—";
  });

  dash.draw("sectable", (el) => {
    const d = dash.data("sectors");
    if (d.status !== "ok") { el.replaceChildren(); return; }
    el.replaceChildren(...d.data.slice().sort((a, b) => a.rank - b.rank).map((s) => {
      const tr = mk("tr");
      tr.setAttribute("data-key", s.etf);
      const pc = (v) => mk("td", v < 0 ? "kp-neg" : "kp-pos", sgn(v));
      const q = mk("td");
      q.append(mk("span", "kp-q " + (QC[s.quadrant] || ""), s.quadrant));
      tr.append(mk("td", null, String(s.rank)), mk("td", null, s.etf), mk("td", "kp-left", s.sector), pc(s.p1m), pc(s.p3m), pc(s.p6m), pc(s.ytd), pc(s.p1y), pc(s.rs_6m), pc(s.rs_1m), q);
      return tr;
    }));
  });

  dash.draw("rotation", (el) => {
    const d = dash.data("sectors");
    if (failed(el, d, "la rotación")) return;
    const W = Math.max(280, Math.min(el.clientWidth || 520, 640)), H = Math.round(Math.min(380, W * 0.75));
    const m = { t: 20, r: 16, b: 44, l: 40 };
    const xr = d3.max(d.data, (s) => Math.abs(s.rs_6m)) * 1.25 || 1;
    const yr = d3.max(d.data, (s) => Math.abs(s.rs_1m)) * 1.35 || 1;
    const x = d3.scaleLinear().domain([-xr, xr]).range([m.l, W - m.r]);
    const y = d3.scaleLinear().domain([-yr, yr]).range([H - m.b, m.t]);
    const svg = d3.create("svg").attr("width", W).attr("height", H).attr("role", "img")
      .attr("aria-label", "Rotación sectorial: fuerza relativa a 6 meses frente a impulso del último mes, frente al S&P 500");
    const quads = [[0, xr, 0, yr, "Liderando", "var(--color-ok)"], [-xr, 0, 0, yr, "Mejorando", "var(--cds-chart-reference)"],
      [-xr, 0, -yr, 0, "Rezagado", "var(--color-bad)"], [0, xr, -yr, 0, "Debilitándose", "var(--color-warn)"]];
    quads.forEach(([a, b, c2, d2, t, col]) => {
      svg.append("rect").attr("x", x(a)).attr("y", y(d2)).attr("width", x(b) - x(a)).attr("height", y(c2) - y(d2)).style("fill", col).style("opacity", 0.07);
      svg.append("text").attr("class", "kp-qlab").attr("x", a >= 0 ? x(b) - 4 : x(a) + 4).attr("y", d2 > 0 ? y(d2) + 12 : y(c2) - 6)
        .attr("text-anchor", a >= 0 ? "end" : "start").style("fill", col).text(t);
    });
    svg.append("line").attr("x1", x(0)).attr("x2", x(0)).attr("y1", m.t).attr("y2", H - m.b).style("stroke", "var(--cds-chart-axis)");
    svg.append("line").attr("x1", m.l).attr("x2", W - m.r).attr("y1", y(0)).attr("y2", y(0)).style("stroke", "var(--cds-chart-axis)");
    svg.append("g").attr("transform", `translate(0,${H - m.b})`).call(d3.axisBottom(x).ticks(5).tickFormat((v) => L.format("+,.0f")(v)));
    svg.append("g").attr("transform", `translate(${m.l},0)`).call(d3.axisLeft(y).ticks(5).tickFormat((v) => L.format("+,.0f")(v)));
    svg.append("text").attr("class", "kp-cl").attr("x", W - m.r).attr("y", H - 2).attr("text-anchor", "end").style("fill", "var(--cds-text-secondary)").text("Fuerza relativa 6 meses vs. S&P 500 (pts) →");
    svg.append("text").attr("class", "kp-cl").attr("x", m.l + 4).attr("y", m.t - 4).style("fill", "var(--cds-text-secondary)").text("↑ Impulso último mes (pts)");
    const tip = mk("div", "kp-tip");
    tip.hidden = true;
    // colocación de etiquetas sin solapes: se prueba a la derecha, izquierda, arriba y abajo de cada punto
    const placed = [];
    quads.forEach(([a, b, c2, d2, t]) => {
      const tx = a >= 0 ? x(b) - 4 - t.length * 6.5 : x(a) + 4, ty = d2 > 0 ? y(d2) + 12 : y(c2) - 6;
      placed.push([tx, ty - 10, tx + t.length * 6.5, ty + 2]);
    });
    d.data.forEach((s) => placed.push([x(s.rs_6m) - 6, y(s.rs_1m) - 6, x(s.rs_6m) + 6, y(s.rs_1m) + 6]));
    const hit = (r) => placed.some((q) => r[0] < q[2] && r[2] > q[0] && r[1] < q[3] && r[3] > q[1]);
    const spot = (s) => {
      const px = x(s.rs_6m), py = y(s.rs_1m), w = s.etf.length * 7 + 2;
      const opts = [[9, 4, "start"], [-9, 4, "end"], [-w / 2, -10, "start"], [-w / 2, 17, "start"], [9, -8, "start"], [9, 15, "start"], [-9, -8, "end"], [-9, 15, "end"]];
      for (const [dx, dy, an] of opts) {
        const x0 = an === "end" ? px + dx - w : px + dx;
        const r = [x0, py + dy - 10, x0 + w, py + dy + 2];
        if (r[0] >= m.l && r[2] <= W - m.r && r[1] >= m.t && r[3] <= H - m.b && !hit(r)) { placed.push(r); return [dx, dy, an]; }
      }
      return [9, 4, "start"];
    };
    const LAB = new Map();
    d.data.slice().sort((a, b) => b.rs_6m - a.rs_6m).forEach((s) => LAB.set(s.etf, spot(s)));
    d.data.forEach((s) => {
      const g = svg.append("g").attr("transform", `translate(${x(s.rs_6m)},${y(s.rs_1m)})`).style("cursor", "default");
      g.append("circle").attr("r", 6).style("fill", s.quadrant === "Liderando" ? "var(--color-ok)" : s.quadrant === "Rezagado" ? "var(--color-bad)" : s.quadrant === "Debilitándose" ? "var(--color-warn)" : dash.colors[0]);
      const [lx, ly, an] = LAB.get(s.etf);
      g.append("text").attr("class", "kp-cl").attr("x", lx).attr("y", ly).attr("text-anchor", an).style("fill", "var(--color-fg)").text(s.etf);
      g.on("pointerenter", () => {
        tip.replaceChildren(mk("b", null, s.sector + " (" + s.etf + ")"), mk("div", null, "RS 6M " + sgn(s.rs_6m) + " · impulso 1M " + sgn(s.rs_1m)),
          mk("div", "kp-tipm", "6M " + sgn(s.p6m) + " · YTD " + sgn(s.ytd)));
        tip.hidden = false;
        const tw = tip.offsetWidth;
        tip.style.left = Math.max(0, Math.min(W - tw, x(s.rs_6m) + 10)) + "px";
        tip.style.top = Math.max(0, y(s.rs_1m) - 50) + "px";
      }).on("pointerleave", () => { tip.hidden = true; });
    });
    const wrap = mk("div");
    wrap.style.position = "relative";
    wrap.append(svg.node(), tip);
    el.replaceChildren(wrap);
  });

  dash.draw("industries", (el) => {
    const d = dash.data("industries");
    const c = dash.data("candidates");
    if (failed(el, d, "las industrias")) return;
    const mine = new Set(c.status === "ok" ? c.data.map((x) => x.industry) : []);
    const rows = d.data.slice().sort((a, b) => a.rank - b.rank);
    const top = rows.slice(0, 12);
    const extra = rows.filter((r) => mine.has(r.industry) && r.rank > 12);
    const list = (items) => {
      const ol = mk("ol", "kp-ind");
      items.forEach((r) => {
        const li = mk("li", mine.has(r.industry) ? "mine" : null);
        li.append(mk("span", "kp-ir", "#" + r.rank), mk("span", "kp-in", r.industry),
          mark(mk("span", r.ret_6m < 0 ? "kp-neg" : "kp-pos", sgn(r.ret_6m) + " 6M · " + sgn(r.ret_1y) + " 1A"), "industries", "ret_6m", "industry=" + encodeURIComponent(r.industry)));
        ol.append(li);
      });
      return ol;
    };
    const h1 = mk("h4", "kp-h4", "Las 12 subindustrias más fuertes (de " + rows.length + ")");
    const h2 = mk("h4", "kp-h4", "Subindustrias de tus candidatos fuera del top");
    el.replaceChildren(h1, list(top), h2, list(extra));
  });
})();
