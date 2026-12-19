import { h, fmt, raf } from '../util.js';
import { state } from '../store.js';
import { api } from '../api.js';
import { Chart } from '../chart.js';

const METRICS = { hv: 'Hipervolume', best_area: 'Melhor área (mm²)', feas_frac: 'Fração factível', diversity: 'Diversidade', mean_open: 'Pinos abertos (média)', coverage: 'Cobertura (nichos)', qd_cells: 'Células QD', restarts: 'Reinícios' };
const XS = { evals: 'Avaliações', t: 'Tempo (s)', gen: 'Geração' };

async function loadHistory() { if (!state.history) state.history = api.history().catch(() => []); return state.history; }
function meanCurve(group) {
  const base = group[0].rows; const at = (rows, x) => { let v = rows[0]; for (const r of rows) { if (r.evals <= x) v = r; else break; } return v; };
  return base.map((b) => ({ evals: b.evals, t: b.t, hv: avg(group, (g) => at(g.rows, b.evals).hv), best_area: avg(group, (g) => at(g.rows, b.evals).best_area), diversity: avg(group, (g) => at(g.rows, b.evals).diversity) }));
}
const avg = (g, f) => { const v = g.map(f).filter((x) => x != null && !Number.isNaN(x)); return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null; };

export default {
  label: 'Convergência', defaults: { w: 6, h: 11, x: 'evals', y: 'hv', logY: false, hist: [] }, minW: 3,
  create(host, ctx, cfg) {
    cfg.hist ||= []; const root = h('div', { class: 'stack' }); const opts = h('div', { class: 'panel-opts' }); const fill = h('div', { class: 'fill' }); root.append(opts, fill); host.append(root);
    const chart = new Chart(fill, { empty: 'Inicie uma execução para ver a convergência aqui.' });
    const sel = (key, map) => h('select', { 'aria-label': key, onchange: (e) => { cfg[key] = e.target.value; ctx.save(); draw(); } }, Object.entries(map).map(([k, v]) => h('option', { value: k, selected: cfg[key] === k }, v)));
    const hist = h('select', { 'aria-label': 'Histórico', onchange: (e) => { cfg.hist = e.target.value ? [e.target.value] : []; ctx.save(); draw(); } }, h('option', { value: '' }, 'sem histórico'));
    loadHistory().then((hs) => { const keys = [...new Set(hs.map((x) => `${x.board} · ${x.variant}`))].sort(); keys.forEach((k) => hist.append(h('option', { value: k, selected: cfg.hist[0] === k }, k))); draw(); });
    opts.append(h('label', {}, 'Y', sel('y', METRICS)), h('label', {}, 'X', sel('x', XS)), h('label', {}, h('input', { type: 'checkbox', checked: cfg.logY, onchange: (e) => { cfg.logY = e.target.checked; ctx.save(); draw(); } }), 'log Y'),
      h('label', {}, 'Histórico', hist), h('button', { class: 'btn sm', onclick: () => chart.resetView() }, 'Ajustar zoom'));
    const draw = raf(async () => {
      const series = [];
      for (const [id, r] of state.runs) { if (!state.visible.has(id)) continue;
        const pts = r.rows.map((x) => [x[cfg.x], x[cfg.y]]);
        series.push({ id, label: r.s.label, color: r.color, pts, w: id === state.active ? 2.6 : 1.6, tip: (p, i) => `${r.s.label}: ${fmt(p[1], 3)} (aval ${r.rows[i].evals}, ${fmt(r.rows[i].t, 0)} s)` }); }
      if (cfg.hist[0] && ['evals', 't'].includes(cfg.x) && ['hv', 'best_area', 'diversity'].includes(cfg.y)) {
        const hs = (await loadHistory()).filter((x) => `${x.board} · ${x.variant}` === cfg.hist[0]);
        if (hs.length) { const m = meanCurve(hs); series.push({ id: 'hist', label: `${cfg.hist[0]} (média de ${hs.length} sementes)`, color: 'var(--c7)', dash: '5 4', pts: m.map((x) => [x[cfg.x], x[cfg.y]]), w: 2 }); } }
      chart.set(series, { xLabel: XS[cfg.x], yLabel: METRICS[cfg.y], logY: cfg.logY });
    });
    const off = [state.bus.on('runs', draw), state.bus.on('visible', draw), state.bus.on('active', draw)]; draw();
    return { destroy() { off.forEach((f) => f()); chart.destroy(); root.remove(); }, resize() { chart.draw(); } };
  },
};
