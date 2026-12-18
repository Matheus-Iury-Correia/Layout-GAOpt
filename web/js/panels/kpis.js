import { h, fmt, fmtT } from '../util.js';
import { state } from '../store.js';
import { raf } from '../util.js';

export default {
  label: 'Resumo da execução', defaults: { w: 6, h: 6 }, minW: 3,
  create(host, ctx) {
    const root = h('div'); host.append(root);
    const draw = raf(() => {
      const r = state.runs.get(state.active); root.replaceChildren();
      if (!r) { root.append(h('div', { class: 'empty' }, 'Nenhuma execução ativa. Inicie uma no painel “Nova execução”.')); return; }
      const s = r.s, last = r.rows.at(-1) || {}, fl = r.front.map((p) => p[0]);
      const pct = Math.min(1, Math.max((s.evals || 0) / s.max_evals, (s.t || 0) / s.max_seconds));
      const k = (l, v) => h('div', { class: 'kpi' }, h('span', { text: l }), h('b', { text: v }));
      root.append(h('div', { class: 'row', style: { padding: '8px 10px 0' } }, h('span', { class: 'dot', style: { background: r.color } }), h('strong', { text: s.label }), h('span', { class: `badge ${s.status}`, text: s.status }), h('span', { class: 'muted', text: s.board })),
        h('div', { class: 'kpis' }, k('Avaliações', `${s.evals || 0}/${s.max_evals}`), k('Tempo', `${fmtT(s.t)}/${fmtT(s.max_seconds)}`), k('Melhor área mm²', fl.length ? fmt(Math.min(...fl)) : '–'),
          k('Hipervolume', fmt(last.hv, 3)), k('Factíveis', last.feas_frac != null ? `${fmt(last.feas_frac * 100, 0)}%` : '–'), k('Fronteira', r.front.length), k('Diversidade', fmt(last.diversity, 2)), k('Geração', last.gen ?? '–')),
        h('div', { class: 'bar', role: 'progressbar', 'aria-valuenow': Math.round(pct * 100) }, h('i', { style: { width: `${pct * 100}%` } })));
      if (s.error) root.append(h('p', { class: 'log', style: { color: 'var(--danger)' } }, s.error));
    });
    const off = [state.bus.on('runs', draw), state.bus.on('active', draw)]; draw();
    return { destroy() { off.forEach((f) => f()); root.remove(); }, resize() {} };
  },
};
