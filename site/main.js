(function () {
  const { fdate, mk } = window.KP;

  // aviso de la M de CAN SLIM: solo cuando el mercado no está en tendencia confirmada
  dash.draw("mwarn", (el) => {
    const d = dash.data("exposicion");
    el.hidden = !(d.status === "ok" && d.data && d.data[0].score_min < 67);
  });

  // pie: fecha de la última actualización y avisos del proceso automático
  dash.draw("foot", (el) => {
    const d = dash.data("status");
    if (d.status !== "ok" || !d.data || !d.data.length) { el.textContent = ""; return; }
    const s = d.data[0];
    const when = new Date(s.generated_at);
    const txt = "Actualizado el " + when.toLocaleString("es-ES", { timeZone: "Europe/Madrid", dateStyle: "long", timeStyle: "short" }) +
      " (hora de Madrid) con el cierre del " + fdate(s.as_of, true) + ". ";
    el.replaceChildren(txt);
    const ageDays = (Date.now() - when.getTime()) / 864e5;
    if (ageDays > 4) el.append(mk("span", "kp-stale", "Los datos tienen más de 4 días: revisa el proceso de actualización. "));
    if (s.warnings && s.warnings.length) el.append(mk("span", "kp-stale", "Avisos: " + s.warnings.join(" · ") + " "));
    const a = document.createElement("a");
    a.href = "https://github.com/10kike/panel-inversion";
    a.textContent = "Código y configuración";
    el.append(a);
  });

  dash.load(["market", "dist_days", "gauge", "breadth", "indices", "indices_weekly", "ytd_base", "sectors",
    "industries", "candidates", "precios", "precios_sem", "agenda", "status", "scanner", "scanner_summary", "scanner_prices", "scanner_ibd"]);
})();
