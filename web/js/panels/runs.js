import { h, fmt, fmtT, raf } from '../util.js';
import { state } from '../store.js';
import { api } from '../api.js';
import { setActive, toggleVisible, remove } from '../runs.js';

export default {
  label: 'Execuções', defaults: { w: 6, h: 8 }, minW: 3,
  create(host) {
    const root = h('div'); host.append(root);
    const draw = raf(() => {
      root.replaceChildren();
      const rs = [...state.runs.values()].reverse();
      if (!rs.length) { root.append(h('div', { class: 'empty' }, 'Sem execuções ainda.')); return; }
      const th = (t) => h('th', { text: t });
      const rows = rs.map((r) => { const s = r.s; const busy = ['running', 'queued', 'stopping'].includes(s.status);
        return h('tr', { 'data-id': s.id, class: s.id === state.active ? 'active' : '', onclick: () => setActive(s.id) },
          h('td', {}, h('input', { type: 'checkbox', checked: state.visible.has(s.id), 'aria-label': `Exibir ${s.label} nos gráficos`, onclick: (e) => { e.stopPropagation(); toggleVisible(s.id); } })),
          h('td', {}, h('span', { class: 'dot', style: { background: r.color } }), s.label), h('td', { text: s.board }), h('td', {}, h('span', { class: `badge ${s.status}`, text: s.status })),
          h('td', { class: 'num', text: `${s.evals || 0}/${s.max_evals}` }), h('td', { class: 'num', text: fmtT(s.t) }), h('td', { class: 'num', text: s.best_area != null ? fmt(s.best_area) : '–' }), h('td', { class: 'num', text: s.n_front || 0 }),
          h('td', {}, busy ? h('button', { class: 'btn sm', onclick: (e) => { e.stopPropagation(); api.stop(s.id); } }, 'Parar') : h('button', { class: 'btn sm danger', 'aria-label': 'Excluir', onclick: (e) => { e.stopPropagation(); remove(s.id); } }, '✕')));
      });
      root.append(h('table', {}, h('thead', {}, h('tr', {}, th(''), th('Execução'), th('Placa'), th('Estado'), th('Aval.'), th('Tempo'), th('Área mm²'), th('Front.'), th(''))), h('tbody', {}, rows)));
    });
    const off = [state.bus.on('runs', draw), state.bus.on('active', draw), state.bus.on('visible', draw)]; draw();
    return { destroy() { off.forEach((f) => f()); root.remove(); }, resize() {} };
  },
};
