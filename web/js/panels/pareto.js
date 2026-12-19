import { h, fmt, raf } from '../util.js';
import { state } from '../store.js';
import { Chart } from '../chart.js';

const AX = { 0: 'Área (mm²)', 1: 'Comprimento (mm)', 2: 'Vias' };
export default {
  label: 'Fronteira de Pareto', defaults: { w: 6, h: 11, x: 0, y: 1 }, minW: 3,
  create(host, ctx, cfg) {
    const root = h('div', { class: 'stack' }); const opts = h('div', { class: 'panel-opts' }); const fill = h('div', { class: 'fill' }); root.append(opts, fill); host.append(root);
    const pick = (n) => { if (n.s.runId && n.s.sols) { const i = n.s.sols[n.i]; if (i != null) { state.pickSolution = { run: n.s.runId, i }; state.bus.emit('pick'); } } };
    const chart = new Chart(fill, { onPick: pick, empty: 'As soluções factíveis aparecem aqui durante a execução.' });
    const sel = (key) => h('select', { 'aria-label': `Eixo ${key}`, onchange: (e) => { cfg[key] = +e.target.value; ctx.save(); draw(); } }, Object.entries(AX).map(([k, v]) => h('option', { value: k, selected: cfg[key] == k }, v)));
    opts.append(h('label', {}, 'X', sel('x')), h('label', {}, 'Y', sel('y')), h('button', { class: 'btn sm', onclick: () => chart.resetView() }, 'Ajustar zoom'), h('span', { class: 'muted' }, 'Clique num ponto para abrir no Layout.'));
    const draw = raf(() => {
      const series = [];
      for (const [id, r] of state.runs) {
        if (!state.visible.has(id) || !r.front.length) continue;
        const sols = r.solutions.length ? r.solutions : null; const map = {};
        if (sols) r.front.forEach((p, k) => { const j = sols.findIndex((s) => Math.abs(s.area - p[0]) < 1e-2 && Math.abs(s.length - p[1]) < 1e-1 && s.n_vias === p[2]); if (j >= 0) map[k] = j; });
        series.push({ id, runId: id, sols: sols ? map : null, label: r.s.label, color: r.color, kind: 'dots', pts: r.front.map((p) => [p[cfg.x], p[cfg.y]]), r: id === state.active ? 4 : 3,
          tip: (p, i) => `área ${fmt(r.front[i][0])} · comp ${fmt(r.front[i][1])} · vias ${r.front[i][2]}` });
      }
      chart.set(series, { xLabel: AX[cfg.x], yLabel: AX[cfg.y] });
    });
    const off = [state.bus.on('runs', draw), state.bus.on('visible', draw)]; draw();
    return { destroy() { off.forEach((f) => f()); chart.destroy(); root.remove(); }, resize() { chart.draw(); } };
  },
};
