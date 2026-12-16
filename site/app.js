(function () {
  const L = d3.formatLocale({ decimal: ",", thousands: ".", grouping: [3], currency: ["", " $"], minus: "-" });
  const f2 = L.format(",.2f");
  const f1 = L.format(",.1f");
  const sgn = (v, d) => (v > 0 ? "+" : "") + (d === 2 ? f2(v) : f1(v)) + "%";
  const MES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];
  const fdate = (s, y) => +s.slice(8, 10) + "-" + MES[+s.slice(5, 7) - 1] + (y ? "-" + s.slice(0, 4) : "");
  const parseD = d3.utcParse("%Y-%m-%d");
  window.kpRange = window.kpRange || 6;

  function mk(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function mark(e, src, field, where) {
    e.setAttribute("data-source", src);
    e.setAttribute("data-field", field);
    if (where) e.setAttribute("data-where", where);
    return e;
  }
  function failed(el, d, what) {
    el.classList.remove("dash-skeleton");
    if (d.status === "loading") { el.classList.add("dash-skeleton"); el.replaceChildren(); return true; }
    if (d.status !== "ok") {
      el.replaceChildren(d.status === "error" ? mk("p", "kp-err", "No se pudo cargar " + what + ".") : mk("span", null, "—"));
      return true;
    }
    return false;
  }

  window.KP = { L, f2, f1, sgn, MES, fdate, parseD, mk, mark, failed };

  // ---------------------------------------------------------------- cálculos visibles en Fuentes
  dash.calc("exposicion", {
    inputs: ["market"],
    title: "Exposición recomendada",
    description: "Se fija con la aguja del índice más débil (S&P 500 o Nasdaq 100).",
    fn: (market) => {
      const m = Math.min(...market.map((r) => +r.score));
      return [{
        score_min: m,
        exposure: m < 34 ? "0–30%" : m < 67 ? "30–60%" : "60–100%",
        state: m < 34 ? "en corrección" : m < 67 ? "bajo presión" : "en tendencia alcista confirmada",
      }];
    },
  });

  dash.calc("resumen_cands", {
    inputs: ["candidates"],
    title: "Resumen de candidatos",
    description: "Total de candidatos y cuántos están en zona de compra o a menos de 5% del pivot.",
    fn: (candidates) => [{
      total: candidates.length,
      accionables: candidates.filter((c) => c.status === "En zona de compra" || c.status === "Cerca de ruptura").length,
    }],
  });

  dash.calc("rend_indices", {
    inputs: ["indices", "indices_weekly", "ytd_base"],
    title: "Rentabilidad de los índices",
    description: "1 y 3 meses frente al cierre de hace 21 y 63 sesiones; YTD frente al cierre del año anterior; 1 y 3 años frente al cierre semanal más cercano; distancia al mayor cierre de 3 años.",
    fn: (indices, indices_weekly, ytd_base) => {
      const day = 864e5;
      const by = d3.group(indices, (r) => r.index);
      return Array.from(by, ([index, rows]) => {
        rows = rows.slice().sort((a, b) => d3.ascending(a.date, b.date));
        const c = rows.map((r) => +r.close);
        const last = c[c.length - 1];
        const lastT = Date.parse(rows[rows.length - 1].date);
        const back = (n) => c[Math.max(0, c.length - 1 - n)];
        const wk = indices_weekly.filter((r) => r.index === index);
        const near = (yrs) => d3.least(wk, (r) => Math.abs(Date.parse(r.date) - (lastT - yrs * 365.25 * day)));
        const base = ytd_base.find((r) => r.index === index);
        const r1 = (v) => Math.round(v * 10) / 10;
        const hi = Math.max(d3.max(c), d3.max(wk, (r) => +r.close) || 0);
        return { index, close: last, p1m: r1((last / back(21) - 1) * 100), p3m: r1((last / back(63) - 1) * 100),
          ytd: base ? r1((last / +base.close - 1) * 100) : null,
          y1: wk.length ? r1((last / +near(1).close - 1) * 100) : null,
          y3: wk.length ? r1((last / +near(3).close - 1) * 100) : null,
          from_high: r1((last / hi - 1) * 100) };
      });
    },
  });

  // ---------------------------------------------------------------- cabecera
  dash.draw("asof", (el) => {
    const d = dash.data("market");
    if (failed(el, d, "la fecha")) return;
    el.textContent = fdate(d.data[0].as_of, true);
  });
  dash.draw("state", (el) => {
    const d = dash.data("exposicion");
    if (d.status !== "ok" || !d.data) { el.textContent = "—"; return; }
    const r = d.data[0];
    el.textContent = r.state;
    el.className = r.score_min < 34 ? "kp-bad" : r.score_min < 67 ? "kp-warnc" : "kp-okc";
  });
  dash.draw("exposure", (el) => {
    const d = dash.data("exposicion");
    if (d.status !== "ok" || !d.data) { el.textContent = "—"; return; }
    const r = d.data[0];
    el.textContent = r.exposure;
    el.className = r.score_min < 34 ? "kp-bad" : r.score_min < 67 ? "kp-warnc" : "kp-okc";
  });

  // ---------------------------------------------------------------- aguja
  dash.draw("gauge", (el) => {
    const d = dash.data("market");
    if (failed(el, d, "la aguja")) return;
    const key = el.getAttribute("data-key");
    const r = d.data.find((x) => x.key === key);
    if (!r) { el.textContent = "—"; return; }
    const w = Math.max(200, Math.min(el.clientWidth || 260, 300));
    const R = w / 2 - 8, cx = w / 2, cy = R + 18;
    const h = Math.round(cy + 64);
    const svg = d3.create("svg").attr("width", w).attr("height", h).attr("role", "img")
      .attr("aria-label", r.index + ": aguja en " + r.score + " de 100, zona " + r.zone);
    const arc = d3.arc().innerRadius(R * 0.72).outerRadius(R);
    const a = (v) => -Math.PI / 2 + (v / 100) * Math.PI;
    const zones = [[0, 34, "var(--color-bad)"], [34, 67, "var(--color-warn)"], [67, 100, "var(--color-ok)"]];
    const g = svg.append("g").attr("transform", `translate(${cx},${cy})`);
    zones.forEach(([s, e, c]) => g.append("path").attr("d", arc({ startAngle: a(s) + 0.01, endAngle: a(e) - 0.01 })).style("fill", c).style("opacity", 0.85));
    [["Corrección", -R, 16, "start"], ["Presión", 0, -R - 6, "middle"], ["Alcista", R, 16, "end"]].forEach(([t, lx, ly, an]) => {
      g.append("text").attr("class", "kp-glab").attr("text-anchor", an).attr("x", lx).attr("y", ly).text(t);
    });
    const ang = a(r.score) - Math.PI / 2;
    const needle = g.append("g");
    needle.append("line").attr("x1", 0).attr("y1", 0).attr("x2", Math.cos(ang) * R * 0.9).attr("y2", Math.sin(ang) * R * 0.9)
      .style("stroke", "var(--color-fg)").attr("stroke-width", 3).attr("stroke-linecap", "round");
    needle.append("circle").attr("r", 7).style("fill", "var(--color-fg)");
    g.append("text").attr("class", "kp-gscore").attr("text-anchor", "middle").attr("y", 40).text(r.score)
      .attr("data-source", "market").attr("data-field", "score").attr("data-where", "key=" + key);
    const zc = r.score < 34 ? "var(--color-bad)" : r.score < 67 ? "var(--color-warn)" : "var(--color-ok)";
    g.append("text").attr("class", "kp-gzone").attr("text-anchor", "middle").attr("y", 58).style("fill", zc).text(r.zone)
      .attr("data-source", "market").attr("data-field", "zone").attr("data-where", "key=" + key);
    el.replaceChildren(svg.node());
  });

  // ---------------------------------------------------------------- KPIs por índice
  dash.draw("kpis", (el) => {
    const d = dash.data("market");
    if (failed(el, d, "los indicadores")) return;
    const key = el.getAttribute("data-key");
    const r = d.data.find((x) => x.key === key);
    if (!r) { el.textContent = "—"; return; }
    const W = "key=" + key;
    const box = (cls, k, vEl, sub) => {
      const b = mk("div", "kp-kpi " + (cls || ""));
      b.append(mk("div", "kp-k", k), vEl);
      if (sub) b.append(sub);
      return b;
    };
    const v = (field, txt) => mark(mk("div", "kp-v", txt), "market", field, W);
    const ddc = r.dist_days >= 6 ? "kp-bad" : r.dist_days >= 4 ? "kp-warn" : "kp-ok";
    const ddSub = mk("div", "kp-s");
    if (r.pending_days > 0) {
      ddSub.append("+", mark(mk("span", null, String(r.pending_days)), "market", "pending_days", W), " pendiente de volumen");
    } else ddSub.textContent = "en 25 sesiones";
    const st = mk("div", "kp-s");
    if (r.ftd_date) st.append("FTD +", mark(mk("span", null, f2(r.ftd_chg)), "market", "ftd_chg", W), "% el ", fdate(r.ftd_date));
    else st.append("Mínimo del intento: ", fdate(r.rally_low_date));
    const hiSub = mk("div", "kp-s", "máximo " + fdate(r.high_date));
    const cl = mk("div", "kp-s");
    cl.append(mark(mk("span", r.chg_day < 0 ? "kp-neg" : "kp-pos", sgn(r.chg_day, 2)), "market", "chg_day", W), " en la sesión");
    el.replaceChildren(
      box(ddc, "Días de distribución", v("dist_days", String(r.dist_days)), ddSub),
      box(r.ftd_date ? "kp-warn" : "kp-bad", "Estado", mark(mk("div", "kp-v", r.status.split(" (")[0]), "market", "status", W), st),
      box(r.from_high_pct <= -10 ? "kp-bad" : r.from_high_pct <= -5 ? "kp-warn" : "kp-ok", "Desde máximo", v("from_high_pct", sgn(r.from_high_pct)), hiSub),
      box(r.vs_sma50_pct < 0 ? "kp-bad" : "kp-ok", "Vs. media 50 sesiones", v("vs_sma50_pct", sgn(r.vs_sma50_pct)), null),
      box(r.vs_ema21_pct < 0 ? "kp-bad" : "kp-ok", "Vs. exponencial 21", v("vs_ema21_pct", sgn(r.vs_ema21_pct)), null),
      box("", "Cierre", v("close", f2(r.close)), cl)
    );
  });

  // ---------------------------------------------------------------- tira de días de distribución
  dash.draw("strip", (el) => {
    const d = dash.data("dist_days");
    if (failed(el, d, "los días de distribución")) return;
    const key = el.getAttribute("data-key");
    const rows = d.data.filter((x) => x.index === key);
    const cells = mk("div", "kp-cells");
    const tip = mk("div", "kp-tip");
    tip.hidden = true;
    const label = { distribucion: "Día de distribución", pendiente: "Caída · volumen pendiente de confirmar", normal: "Sesión normal" };
    rows.forEach((s) => {
      const kind = s.kind === "distribucion" && s.expired ? "exp" : s.kind === "distribucion" ? "dd" : s.kind === "pendiente" ? "pend" : "";
      const c = mk("div", "kp-cell " + kind, kind === "dd" || kind === "exp" ? "D" : kind === "pend" ? "?" : "");
      c.tabIndex = 0;
      mark(c, "dist_days", "kind", "index=" + encodeURIComponent(key) + "&date=" + s.date);
      c.setAttribute("aria-label", fdate(s.date) + ": " + label[s.kind]);
      const show = () => {
        tip.replaceChildren();
        const t1 = mk("div", null);
        t1.append(mk("b", null, fdate(s.date, true)), " · ", mk("span", s.chg < 0 ? "kp-neg" : "kp-pos", sgn(s.chg, 2)));
        const t2 = mk("div", "kp-tipm", s.vol_chg == null ? "Volumen aún no publicado" : "Volumen " + sgn(s.vol_chg) + " vs. sesión anterior" + (s.vol_suspect ? " (dato dudoso: menos de la mitad de su media; se confirma en la próxima actualización)" : ""));
        const t3 = mk("div", null, kind === "exp" ? "Distribución caducada (rebote ≥5%)" : label[s.kind]);
        tip.append(t1, t2, t3);
        tip.hidden = false;
        const bx = el.getBoundingClientRect(), cx = c.getBoundingClientRect();
        const tw = tip.offsetWidth;
        let left = cx.left - bx.left + cx.width / 2 - tw / 2;
        left = Math.max(0, Math.min(left, bx.width - tw));
        tip.style.left = left + "px";
        tip.style.top = cx.bottom - bx.top + 6 + "px";
      };
      c.addEventListener("pointerenter", show);
      c.addEventListener("focus", show);
      c.addEventListener("pointerleave", () => (tip.hidden = true));
      c.addEventListener("blur", () => (tip.hidden = true));
      cells.append(c);
    });
    const ax = mk("div", "kp-stripax");
    if (rows.length) ax.append(mk("span", null, fdate(rows[0].date)), mk("span", null, fdate(rows[rows.length - 1].date)));
    el.replaceChildren(cells, ax, tip);
  });

  // ---------------------------------------------------------------- resumen de la lectura
  dash.draw("reading", (el) => {
    const d = dash.data("market");
    const e = dash.data("exposicion");
    if (failed(el, d, "la lectura")) return;
    const lis = d.data.map((r) => {
      const W = "key=" + r.key;
      const li = mk("li");
      li.append(mk("b", null, r.index + ": "), mark(mk("span", null, String(r.dist_days)), "market", "dist_days", W), " días de distribución en 25 sesiones");
      if (r.pending_days > 0) li.append(" y " + r.pending_days + " caída(s) pendiente(s) de confirmar con el volumen");
      li.append(". ");
      if (r.ftd_date) {
        li.append("Dio día de confirmación (FTD) el " + fdate(r.ftd_date) + " (+", mark(mk("span", null, f2(r.ftd_chg)), "market", "ftd_chg", W),
          "%). Última sesión (" + fdate(r.as_of) + "): ", mark(mk("span", null, sgn(r.chg_day, 2)), "market", "chg_day", W),
          r.chg_day <= -1 ? ": una caída fuerte que pone en entredicho el FTD. " : ". ");
      } else {
        li.append("Sigue en intento de rally desde el mínimo del " + fdate(r.rally_low_date) + " sin día de confirmación. ");
      }
      li.append("Está a ", mark(mk("span", null, f1(r.from_high_pct)), "market", "from_high_pct", W), "% de su máximo y ",
        r.vs_sma50_pct < 0 ? "por debajo" : "por encima", " de su media de 50 sesiones (",
        mark(mk("span", null, f1(r.vs_sma50_pct)), "market", "vs_sma50_pct", W), "%).");
      return li;
    });
    if (e.status === "ok" && e.data) {
      const x = e.data[0];
      const li = mk("li");
      li.append(mk("b", null, "Qué hacer: "));
      if (x.score_min < 34) li.append("prioridad, proteger capital. Exposición ", mark(mk("b", null, x.exposure), "exposicion", "exposure", null),
        "; solo rupturas de máxima calidad, con media posición y stop estricto. Para aumentar, espera un FTD en el S&P 500 y que deje de acumularse distribución.");
      else if (x.score_min < 67) li.append("exposición ", mark(mk("b", null, x.exposure), "exposicion", "exposure", null),
        ". Compra rupturas con volumen, pero recoge beneficios antes (+10–15%).");
      else li.append("tendencia confirmada: exposición ", mark(mk("b", null, x.exposure), "exposicion", "exposure", null), ". Compra rupturas de bases sólidas a tamaño completo.");
      lis.push(li);
    }
    el.replaceChildren(...lis);
  });

  // ---------------------------------------------------------------- agenda
  dash.draw("agenda", (el) => {
    const d = dash.data("agenda");
    if (failed(el, d, "la agenda")) return;
    if (!d.data.length) { el.replaceChildren(mk("li", null, "Sin eventos próximos cargados.")); return; }
    el.replaceChildren(...d.data.map((a, i) => {
      const li = mk("li");
      li.append(mark(mk("span", "kp-ad", fdate(a.date) + " · " + a.time), "agenda", "date", "date=" + a.date), " — ",
        mark(mk("span", null, a.event), "agenda", "event", "date=" + a.date));
      if (a.impact === "alto") li.append(mk("span", "kp-imp", "impacto alto"));
      if (a.note) li.append(mk("div", "kp-note", a.note));
      return li;
    }));
  });

  // ---------------------------------------------------------------- gráfico de índices
  document.querySelectorAll(".kp-btn[data-range]").forEach((b) => {
    b.addEventListener("click", () => {
      window.kpRange = b.getAttribute("data-range");
      document.querySelectorAll(".kp-btn[data-range]").forEach((x) => x.classList.toggle("kp-on", x === b));
      dash.draw("idxchart");
    });
  });

  dash.draw("idxchart", (el) => {
    const R = String(window.kpRange);
    const longR = !["1", "3", "6"].includes(R);
    const d = dash.data(longR ? "indices_weekly" : "indices");
    if (failed(el, d, "el gráfico de índices")) return;
    const names = ["S&P 500", "Nasdaq 100", "Dow Jones", "Russell 2000"];
    let rowsIn = d.data;
    if (R === "ytd") {
      const b = dash.data("ytd_base");
      if (b.status === "ok") rowsIn = rowsIn.concat(b.data);
    }
    const all = rowsIn.map((r) => ({ ...r, t: parseD(r.date), close: +r.close }));
    const lastT = d3.max(all, (r) => r.t);
    const cut = R === "ytd" ? new Date(Date.UTC(lastT.getUTCFullYear() - 1, 11, 31))
      : longR ? d3.utcDay.offset(d3.utcYear.offset(lastT, -(+R / 12)), -4)
      : d3.utcMonth.offset(lastT, -(+R));
    const RL = { "1": "a", "3": "b", "6": "c", ytd: "d", "12": "e", "36": "f" }[R];
    const series = names.map((n, i) => {
      const rows = all.filter((r) => r.index === n && r.t >= cut).sort((a, b) => a.t - b.t);
      const b = rows.length ? rows[0].close : 1;
      return { name: n, color: dash.colors[i % dash.colors.length], rows: rows.map((r) => ({ t: r.t, date: r.date, close: r.close, v: (r.close / b) * 100 })) };
    });
    const leg = mk("div", "kp-chleg");
    series.forEach((s) => {
      const sp = mk("span", null, s.name);
      sp.style.setProperty("--kp-c", s.color);
      leg.append(sp);
    });
    const W = Math.max(280, el.clientWidth || 600), H = 300;
    const m = { t: 10, r: 14, b: 28, l: 40 };
    const x = d3.scaleUtc().domain([cut < d3.min(all, (r) => r.t) ? d3.min(all, (r) => r.t) : cut, lastT]).range([m.l, W - m.r]);
    const vals = series.flatMap((s) => s.rows.map((r) => r.v));
    const y = d3.scaleLinear().domain(d3.extent(vals)).nice().range([H - m.b, m.t]);
    const svg = d3.create("svg").attr("width", W).attr("height", H).attr("role", "img")
      .attr("aria-label", "Evolución en base 100 de S&P 500, Nasdaq 100, Dow Jones y Russell 2000 en " + RL);
    const mfmt = (t) => MES[t.getUTCMonth()] + (R === "1" ? " " + t.getUTCDate() : longR && R !== "ytd" ? " " + String(t.getUTCFullYear()).slice(2) : "");
    svg.append("g").attr("transform", `translate(0,${H - m.b})`).call(d3.axisBottom(x).ticks(Math.max(3, Math.floor(W / 110))).tickFormat(mfmt).tickSizeOuter(0));
    svg.append("g").attr("transform", `translate(${m.l},0)`).call(d3.axisLeft(y).ticks(5).tickSize(-(W - m.l - m.r)).tickFormat((v) => L.format(",.0f")(v)))
      .call((g) => g.select(".domain").remove());
    svg.append("line").attr("x1", m.l).attr("x2", W - m.r).attr("y1", y(100)).attr("y2", y(100)).style("stroke", "var(--cds-chart-reference)").attr("stroke-dasharray", "4 3");
    const line = d3.line().x((r) => x(r.t)).y((r) => y(r.v));
    series.forEach((s) => svg.append("path").datum(s.rows).attr("d", line).attr("fill", "none").style("stroke", s.color).attr("stroke-width", 2));
    const rule = svg.append("line").attr("y1", m.t).attr("y2", H - m.b).style("stroke", "var(--cds-chart-axis)").style("display", "none");
    const tip = mk("div", "kp-tip");
    tip.hidden = true;
    const dates = series[0].rows.map((r) => r.t);
    svg.append("rect").attr("x", m.l).attr("y", m.t).attr("width", W - m.l - m.r).attr("height", H - m.t - m.b).attr("fill", "transparent")
      .on("pointermove", (ev) => {
        const [px] = d3.pointer(ev);
        const t = x.invert(px);
        const i = Math.min(dates.length - 1, Math.max(0, d3.bisectCenter(dates.map(Number), +t)));
        const td = dates[i];
        rule.attr("x1", x(td)).attr("x2", x(td)).style("display", null);
        tip.replaceChildren(mk("b", null, fdate(series[0].rows[i].date, true)));
        series.forEach((s) => {
          const r = s.rows.find((q) => +q.t === +td);
          if (!r) return;
          const row = mk("div");
          const sw = mk("span", null, "■ ");
          sw.style.color = s.color;
          row.append(sw, s.name + ": " + f2(r.close) + " ", mk("span", r.v >= 100 ? "kp-pos" : "kp-neg", "(" + sgn(r.v - 100) + ")"));
          tip.append(row);
        });
        tip.hidden = false;
        const tw = tip.offsetWidth;
        let left = x(td) + 12;
        if (left + tw > W) left = x(td) - tw - 12;
        tip.style.left = Math.max(0, left) + "px";
        tip.style.top = m.t + 30 + "px";
      })
      .on("pointerleave", () => { tip.hidden = true; rule.style("display", "none"); });
    const wrap = mk("div");
    wrap.style.position = "relative";
    wrap.append(svg.node(), tip);
    el.replaceChildren(leg, wrap);
  });

  dash.draw("perf", (el) => {
    const d = dash.data("rend_indices");
    if (d.status !== "ok" || !d.data) { el.replaceChildren(); return; }
    const order = ["S&P 500", "Nasdaq 100", "Dow Jones", "Russell 2000"];
    const rows = d.data.slice().sort((a, b) => order.indexOf(a.index) - order.indexOf(b.index));
    el.replaceChildren(...rows.map((r) => {
      const tr = mk("tr");
      const pc = (v) => mk("td", v < 0 ? "kp-neg" : "kp-pos", sgn(v));
      const pcn = (v) => (v == null ? mk("td", null, "—") : pc(v));
      tr.append(mk("td", null, r.index), mk("td", null, f2(r.close)), pc(r.p1m), pc(r.p3m), pcn(r.ytd), pcn(r.y1), pcn(r.y3), pc(r.from_high));
      return tr;
    }));
  });


  // ---------------------------------------------------------------- desglose de la aguja
  dash.draw("gaugeinfo", (el) => {
    const d = dash.data("gauge");
    if (failed(el, d, "el desglose")) return;
    const key = el.getAttribute("data-key");
    const rows = d.data.filter((r) => r.key === key).sort((a, b) => a.order - b.order);
    const tb = mk("table", "kp-table kp-gtable");
    const body = mk("tbody");
    rows.forEach((r) => {
      const tr = mk("tr");
      const td = mark(mk("td", r.points > 0 ? "kp-pos" : r.points < 0 ? "kp-neg" : null, (r.points > 0 && r.order > 0 ? "+" : "") + r.points),
        "gauge", "points", "key=" + key + "&order=" + r.order);
      tr.append(mk("td", null, r.label), td);
      body.append(tr);
    });
    const tot = d3.sum(rows, (r) => r.points);
    const tf = mk("tr", "kp-gtot");
    tf.append(mk("td", null, "Total (se limita a 0–100)"), mk("td", null, String(tot)));
    body.append(tf);
    tb.append(body);
    el.replaceChildren(tb);
  });

  // ---------------------------------------------------------------- amplitud
  dash.draw("breadth", (el) => {
    const d = dash.data("breadth");
    if (failed(el, d, "la amplitud")) return;
    const key = el.getAttribute("data-key");
    const r = d.data.find((x) => x.key === key);
    if (!r) { el.textContent = "—"; return; }
    const W = "key=" + key;
    const pct = (v) => (Number.isInteger(+v) ? String(v) : f1(+v)) + "%";
    const box = (cls, k, field, txt, sub) => {
      const b = mk("div", "kp-kpi " + cls);
      b.append(mk("div", "kp-k", k), mark(mk("div", "kp-v", txt), "breadth", field, W));
      if (sub) b.append(mk("div", "kp-s", sub));
      return b;
    };
    const c = (v) => (v >= 60 ? "kp-ok" : v >= 40 ? "kp-warn" : "kp-bad");
    const boxes = [
      box(c(r.above200), "Sobre su media de 200", "above200", pct(r.above200), "tendencia de fondo"),
      box(c(r.above50), "Sobre su media de 50", "above50", pct(r.above50), "tendencia intermedia"),
      box(c(r.above_short), "Sobre su media de " + r.ma_short, "above_short", pct(r.above_short), "corto plazo"),
    ];
    if (r.new_highs != null) {
      boxes.push(box(r.new_highs > r.new_lows ? "kp-ok" : "kp-bad", "Nuevos máximos 52 sem.", "new_highs", String(r.new_highs), "nuevos mínimos: " + r.new_lows));
    }
    if (r.adv != null) {
      boxes.push(box(r.adv > r.dec ? "kp-ok" : "kp-bad", "Valores al alza", "adv", String(r.adv), "a la baja: " + r.dec));
    }
    const when = mk("div", "kp-s", "Cierre del " + fdate(r.date, true) + " · " + r.source);
    when.style.gridColumn = "1 / -1";
    el.replaceChildren(...boxes, when);
  });
})();
