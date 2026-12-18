// Apartado 6: coincidencias entre el escáner de todo el mercado (apartado 4) y los candidatos inspirados en el IBD 50 (apartado 5).
(function () {
  const { L, mk } = window.KP;
  const KPS = () => window.KPS || {};
  const fmtCs = (v) => (v == null ? "—" : String(v).replace(".", ",") + "/6");

  dash.calc("cmp", {
    inputs: ["scanner", "candidates"],
    title: "Coincidencias entre el escáner y los candidatos",
    description: "Cruce por ticker de las acciones del escáner (apartado 4) y la lista de candidatos (apartado 5).",
    fn: (scan, cands) => {
      const byScan = new Map(scan.map((r) => [r.ticker, r]));
      const candSet = new Set(cands.map((c) => c.ticker));
      const ibd = dash.data("scanner_ibd");
      const why = new Map((ibd.status === "ok" ? ibd.data : []).map((r) => [r.ticker, r]));
      const both = [], only5 = [];
      cands.forEach((c) => {
        const s = byScan.get(c.ticker);
        if (s) both.push({ c, s });
        else only5.push({ c, w: why.get(c.ticker) });
      });
      both.sort((a, b) => (b.s.cs_score || 0) - (a.s.cs_score || 0) || b.s.rs_rating - a.s.rs_rating);
      const only4 = scan.filter((r) => !candSet.has(r.ticker) && (r.cs_score || 0) >= 5)
        .sort((a, b) => (b.cs_score || 0) - (a.cs_score || 0) || b.rs_rating - a.rs_rating);
      return [{ both, only5, only4, total: cands.length }];
    },
  });

  dash.draw("cmpkpis", (el) => {
    const d = dash.data("cmp");
    if (d.status !== "ok") { el.replaceChildren(mk("p", "kp-note", d.status === "loading" ? "Cargando…" : "Sin datos.")); return; }
    const { both, only5, only4, total } = d.data[0];
    const pct = total ? Math.round((both.length / total) * 100) : 0;
    const level = pct >= 60 ? ["kp-ok", "Alto"] : pct >= 30 ? ["kp-warn", "Medio"] : ["kp-bad", "Bajo"];
    const box = (cls, k, v, sub) => {
      const b = mk("div", "kp-kpi " + cls);
      b.append(mk("div", "kp-k", k), mk("div", "kp-v", v));
      if (sub) b.append(mk("div", "kp-s", sub));
      return b;
    };
    el.replaceChildren(
      box(level[0], "Grado de acuerdo", level[1], pct + "% de los candidatos del apartado 5 salen en el escáner"),
      box("kp-ok", "En las dos listas", String(both.length), "doble confirmación"),
      box(only5.length ? "kp-warn" : "", "Solo en el apartado 5", String(only5.length), "el escáner no las elige"),
      box(only4.length ? "kp-ok" : "", "Solo en el escáner", String(only4.length), "CAN SLIM 5 de 6 o más, fuera de la lista")
    );
  });

  function stock(tk, company) {
    const td = mk("td", "kp-left");
    const b = mk("b", "kp-stk", tk);
    td.append(b, mk("div", "kp-note", (company || "").slice(0, 34)));
    return td;
  }
  function clickable(tr, tk) {
    tr.classList.add("kp-srow");
    tr.title = "Abrir su ficha en el escáner (apartado 4)";
    tr.addEventListener("click", () => KPS().open && KPS().open(tk));
  }
  function table(head, rows) {
    const t = mk("table", "kp-table kp-cmp");
    const th = mk("thead");
    const hr = mk("tr");
    head.forEach((h, i) => hr.append(mk("th", i === 0 || h.left ? "kp-left" : null, h.t || h)));
    th.append(hr);
    const tb = mk("tbody");
    rows.forEach((r) => tb.append(r));
    t.append(th, tb);
    const w = mk("div", "kp-tablewrap");
    w.append(t);
    return w;
  }
  const td = (txt, cls) => mk("td", cls || null, txt);
  const tdNode = (node, cls) => { const x = mk("td", cls || null); x.append(node); return x; };

  dash.draw("cmptables", (el) => {
    const d = dash.data("cmp");
    if (d.status !== "ok") { el.replaceChildren(); return; }
    const { both, only5, only4, total } = d.data[0];
    const out = [];
    const pct = total ? Math.round((both.length / total) * 100) : 0;

    const concl = mk("p", "kp-takeaway");
    concl.textContent = both.length
      ? "Coinciden " + both.length + " de " + total + " candidatos (" + pct + "%). Las que salen en las dos listas son las de mayor confianza: las elige IBD por sus fundamentales y nuestro análisis por su tendencia y fuerza relativa frente a todo el mercado."
      : "Ningún candidato del apartado 5 sale hoy en el escáner: la lista de IBD y nuestro análisis de todo el mercado no coinciden. Revisa abajo el motivo de cada una.";
    out.push(concl);

    out.push(mk("h3", "kp-h3", "En las dos listas: doble confirmación"));
    if (both.length) {
      out.push(table(["Acción", "RS", { t: "CAN SLIM", left: true }, { t: "Estado en el escáner", left: true }, { t: "Señales", left: true },
        { t: "Convicción (apartado 5)", left: true }, { t: "Estado (apartado 5)", left: true }], both.map(({ c, s }) => {
        const tr = mk("tr");
        tr.append(stock(c.ticker, c.company), td(String(s.rs_rating)),
          tdNode(KPS().csBadges ? KPS().csBadges(s) : document.createTextNode(fmtCs(s.cs_score)), "kp-left"),
          td(s.status, "kp-left"));
        const sg = mk("td", "kp-left");
        if (KPS().sigChips) sg.append(...KPS().sigChips(s));
        tr.append(sg);
        const cv = mk("span", "kp-chip c-" + String(c.conviction || "").toLowerCase(), c.conviction || "—");
        tr.append(tdNode(cv, "kp-left"), td(c.status, "kp-left"));
        clickable(tr, c.ticker);
        return tr;
      })));
    } else out.push(mk("p", "kp-note", "Ninguna hoy."));

    out.push(mk("h3", "kp-h3", "Solo en el apartado 5: por qué el escáner no la elige"));
    if (only5.length) {
      out.push(table(["Acción", "RS", "Trend Template", { t: "Motivo", left: true }, { t: "Estado (apartado 5)", left: true }], only5.map(({ c, w }) => {
        const tr = mk("tr");
        const reason = w ? w.reason + (w.tt_fail && w.tt_fail.length ? ": falla " + w.tt_fail.join(", ") : "") : "se calcula en la próxima actualización";
        const rt = mk("td", "kp-left kp-wrap", reason);
        tr.append(stock(c.ticker, c.company), td(w && w.rs_rating != null ? String(w.rs_rating) : "—"),
          td(w && w.tt_pass != null ? w.tt_pass + "/8" : "—"), rt, td(c.status, "kp-left"));
        return tr;
      })));
    } else out.push(mk("p", "kp-note", "Ninguna: todos los candidatos salen también en el escáner."));

    out.push(mk("h3", "kp-h3", "Solo en el escáner: las más completas que no están en la lista"));
    if (only4.length) {
      out.push(table(["Acción", "RS", { t: "CAN SLIM", left: true }, { t: "Estado", left: true }, { t: "Señales", left: true },
        { t: "Grupo industrial", left: true }], only4.slice(0, 10).map((s) => {
        const tr = mk("tr");
        tr.append(stock(s.ticker, s.company), td(String(s.rs_rating)),
          tdNode(KPS().csBadges ? KPS().csBadges(s) : document.createTextNode(fmtCs(s.cs_score)), "kp-left"), td(s.status, "kp-left"));
        const sg = mk("td", "kp-left");
        if (KPS().sigChips) sg.append(...KPS().sigChips(s));
        tr.append(sg, td((s.group || "—") + (s.group_rank ? " (#" + s.group_rank + ")" : ""), "kp-left kp-wrap"));
        clickable(tr, s.ticker);
        return tr;
      })));
      if (only4.length > 10) out.push(mk("p", "kp-note", "Y " + (only4.length - 10) + " más en el apartado 4 con el filtro «CAN SLIM ≥ 5 de 6»."));
    } else out.push(mk("p", "kp-note", "Ninguna con CAN SLIM 5 de 6 o más fuera de la lista."));

    el.replaceChildren(...out);
  });

  if (!document.getElementById("kp-cmp-style")) {
    const css = document.createElement("style");
    css.id = "kp-cmp-style";
    css.textContent = ".kp-cmp td.kp-wrap { white-space: normal; min-width: 220px; max-width: 420px; } " +
      "#coincidencias .kp-h3 { margin-top: var(--cds-gap-lg, 24px); } #coincidencias .kp-takeaway { margin-top: var(--cds-gap-md, 16px); }";
    document.head.append(css);
  }
})();
