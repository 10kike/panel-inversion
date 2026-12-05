(function () {
  const { L, f2, f1, mk, mark } = window.KP;
  const KEY = "kp-diario-v1";

  // El diario se guarda solo en este navegador (localStorage): cada visitante ve únicamente sus operaciones.
  function read() { try { return JSON.parse(localStorage.getItem(KEY) || "[]"); } catch (e) { return []; } }
  function save(rows) {
    try { localStorage.setItem(KEY, JSON.stringify(rows)); dash.set("diario", rows); dash.redrawAll(); return true; }
    catch (e) { return false; }
  }
  dash.set("diario", read());

  dash.calc("diario_stats", {
    inputs: ["diario"],
    fn: (diario) => {
      const closed = diario.filter((t) => +t.exit > 0 && +t.entry > +t.stop);
      const r = closed.map((t) => (+t.exit - +t.entry) / (+t.entry - +t.stop));
      const wins = r.filter((x) => x > 0), loss = r.filter((x) => x <= 0);
      const mean = (a) => (a.length ? a.reduce((s, x) => s + x, 0) / a.length : 0);
      const pl = closed.reduce((s, t) => s + (+t.exit - +t.entry) * (+t.shares || 0), 0);
      return [{
        total: diario.length, cerradas: closed.length,
        aciertos_pct: closed.length ? Math.round(wins.length / closed.length * 1000) / 10 : 0,
        r_ganadoras: Math.round(mean(wins) * 100) / 100, r_perdedoras: Math.round(mean(loss) * 100) / 100,
        esperanza_r: Math.round(mean(r) * 100) / 100, resultado: Math.round(pl * 100) / 100,
      }];
    },
  });

  function msg(t, bad) {
    document.querySelectorAll("#kp-jmsg").forEach((p) => { p.hidden = !t; p.textContent = t || ""; p.classList.toggle("kp-neg", !!bad); });
  }

  document.querySelectorAll("#kp-jform").forEach((f) => {
    f.addEventListener("submit", (ev) => {
      ev.preventDefault();
      const g = (n) => (f.querySelector(`[name="${n}"]`) || {}).value || "";
      const row = {
        id: Date.now().toString(36), date: g("fecha"), ticker: g("ticker").trim().toUpperCase().slice(0, 8),
        entry: +g("entrada"), stop: +g("stop"), exit: g("salida") ? +g("salida") : null,
        shares: g("acciones") ? +g("acciones") : null, notes: g("notas").slice(0, 200),
      };
      if (!row.ticker || !(row.entry > 0) || !(row.stop > 0) || row.stop >= row.entry) {
        msg("Revisa ticker, entrada y stop (el stop debe estar por debajo de la entrada).", true); return;
      }
      if (save(read().concat([row]))) { f.reset(); msg("Operación guardada en este navegador."); }
      else msg("No se pudo guardar (el navegador bloquea el almacenamiento).", true);
    });
  });

  document.querySelectorAll("#kp-jexport").forEach((b) => b.addEventListener("click", () => {
    const rows = read();
    const head = "fecha,ticker,entrada,stop,salida,acciones,notas";
    const csv = [head].concat(rows.map((t) => [t.date, t.ticker, t.entry, t.stop, t.exit ?? "", t.shares ?? "", JSON.stringify(t.notes || "")].join(","))).join("\n");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
    a.download = "diario-operaciones.csv";
    a.click();
  }));

  dash.draw("trades", (el) => {
    const d = dash.data("diario");
    if (d.status !== "ok") { el.replaceChildren(); return; }
    const rows = d.data.slice().sort((a, b) => String(b.date).localeCompare(String(a.date)));
    if (!rows.length) {
      const tr = mk("tr");
      const td = mk("td", "kp-left", "Aún no hay operaciones. Añade la primera con el formulario.");
      td.colSpan = 9;
      tr.append(td);
      el.replaceChildren(tr);
      return;
    }
    el.replaceChildren(...rows.map((t) => {
      const tr = mk("tr");
      const R = +t.exit > 0 ? (+t.exit - +t.entry) / (+t.entry - +t.stop) : null;
      const pl = +t.exit > 0 && +t.shares ? (+t.exit - +t.entry) * +t.shares : null;
      const del = mk("button", "kp-btn kp-del", "Borrar");
      del.type = "button";
      del.addEventListener("click", () => { save(read().filter((x) => x.id !== t.id)); msg("Operación borrada."); });
      const tdDel = mk("td");
      tdDel.append(del);
      tr.append(mk("td", "kp-left", t.date || "—"), mk("td", "kp-left", t.ticker), mk("td", null, f2(+t.entry)), mk("td", null, f2(+t.stop)),
        mk("td", null, +t.exit > 0 ? f2(+t.exit) : "abierta"), mk("td", null, t.shares ? L.format(",d")(+t.shares) : "—"),
        mk("td", R == null ? null : R >= 0 ? "kp-pos" : "kp-neg", R == null ? "—" : L.format("+,.2f")(R) + "R"),
        mk("td", pl == null ? null : pl >= 0 ? "kp-pos" : "kp-neg", pl == null ? "—" : L.format("+,.0f")(pl) + " $"), tdDel);
      return tr;
    }));
  });

  dash.draw("jstats", (el) => {
    const d = dash.data("diario_stats");
    if (d.status !== "ok" || !d.data) { el.replaceChildren(); return; }
    const s = d.data[0];
    const box = (k, txt, cls) => {
      const b = mk("div", "kp-kpi " + (cls || ""));
      b.append(mk("div", "kp-k", k), mk("div", "kp-v", txt));
      return b;
    };
    el.replaceChildren(
      box("Operaciones (cerradas)", s.cerradas + " / " + s.total),
      box("% de aciertos", f1(s.aciertos_pct) + "%", s.aciertos_pct >= 40 ? "kp-ok" : "kp-warn"),
      box("R medio ganadoras", L.format("+,.2f")(s.r_ganadoras) + "R", "kp-ok"),
      box("R medio perdedoras", L.format("+,.2f")(s.r_perdedoras) + "R", "kp-bad"),
      box("Esperanza por operación", L.format("+,.2f")(s.esperanza_r) + "R", s.esperanza_r > 0 ? "kp-ok" : "kp-bad"),
      box("Resultado acumulado", L.format("+,.0f")(s.resultado) + " $", s.resultado >= 0 ? "kp-ok" : "kp-bad")
    );
  });
})();
