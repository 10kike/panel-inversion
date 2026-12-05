// Mini-motor del panel: carga los JSON de data/, calcula derivados y redibuja cada bloque [data-draw].
// Imita la API dash.draw / dash.data / dash.calc que usan app.js, cands.js, sectores.js y diario.js.
window.dash = (function () {
  const store = {};   // nombre -> {status, data}
  const calcs = {};   // nombre -> {inputs, fn}
  const draws = {};   // nombre -> función de dibujo
  const colors = ["#2f6fdb", "#d9822b", "#7a4fd1", "#1f9e89", "#c2417f", "#5c8a1e"];

  function data(name) {
    if (calcs[name]) {
      const ins = calcs[name].inputs.map(data);
      if (ins.some((x) => x.status === "loading")) return { status: "loading", data: null };
      if (ins.some((x) => x.status !== "ok")) return { status: "error", data: null };
      try { return { status: "ok", data: calcs[name].fn(...ins.map((x) => x.data)) }; }
      catch (e) { console.error("calc", name, e); return { status: "error", data: null }; }
    }
    return store[name] || { status: "loading", data: null };
  }

  function draw(name, fn) {
    if (fn) draws[name] = fn;
    const f = draws[name];
    if (!f) return;
    document.querySelectorAll('[data-draw="' + name + '"]').forEach((el) => {
      try { f(el); } catch (e) { console.error("draw", name, e); }
    });
  }

  function redrawAll() { Object.keys(draws).forEach((n) => draw(n)); }

  function calc(name, spec) { calcs[name] = spec; }

  function set(name, rows) { store[name] = { status: "ok", data: rows }; }

  async function load(names) {
    await Promise.all(names.map(async (n) => {
      try {
        const r = await fetch("data/" + n + ".json", { cache: "no-cache" });
        if (!r.ok) throw new Error(r.status);
        const j = await r.json();
        store[n] = { status: "ok", data: j.rows, meta: j.meta };
      } catch (e) {
        console.error("load", n, e);
        store[n] = { status: "error", data: null };
      }
    }));
    redrawAll();
  }

  let t;
  window.addEventListener("resize", () => { clearTimeout(t); t = setTimeout(redrawAll, 200); });

  return { data, draw, calc, set, load, redrawAll, colors };
})();
