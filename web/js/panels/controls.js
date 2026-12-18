import { h, toast } from '../util.js';
import { state } from '../store.js';
import { api } from '../api.js';
import { startRun } from '../runs.js';

export default {
  label: 'Nova execução', defaults: { w: 3, h: 16 }, minW: 3,
  create(host, ctx, cfg) {
    const S = state.schema; const vals = { ...S.presets[S.default_preset] }; let board = cfg.board || state.boards[0]?.id;
    const root = h('div', { class: 'form' }); host.append(root);
    const inputs = {};
    const render = () => {
      root.replaceChildren();
      const bsel = h('select', { 'aria-label': 'Placa', onchange: (e) => { board = e.target.value; cfg.board = board; ctx.save(); } },
        state.boards.map((b) => h('option', { value: b.id, selected: b.id === board }, `${b.name} · ${b.source}`)));
      const up = h('input', { type: 'file', accept: '.kicad_pcb', hidden: true, onchange: async (e) => {
        const f = e.target.files[0]; if (!f) return;
        try { const r = await api.upload(f.name, await f.arrayBuffer()); state.boards = await api.boards(); board = r.id; toast(`Importada: ${r.components} componentes`); render(); } catch (er) { toast('Falha: ' + er.message); }
      } });
      const psel = h('select', { 'aria-label': 'Preset', onchange: (e) => { Object.assign(vals, S.presets[e.target.value]); render(); } },
        Object.keys(S.presets).map((k) => h('option', { value: k, selected: k === (cfg.preset || S.default_preset) }, S.preset_labels[k] || k)));
      psel.addEventListener('change', (e) => { cfg.preset = e.target.value; ctx.save(); });
      const label = h('input', { type: 'text', placeholder: 'Rótulo (opcional)', 'aria-label': 'Rótulo' });
      root.append(h('label', { class: 'field' }, 'Placa', bsel), h('div', { class: 'row' }, h('button', { class: 'btn sm', onclick: () => up.click() }, 'Importar .kicad_pcb'), up),
        h('label', { class: 'field' }, 'Preset', psel), label);
      const groups = {};
      S.params.forEach((p) => (groups[p.group] ||= []).push(p));
      for (const [g, ps] of Object.entries(groups)) {
        const d = h('details', { open: g === 'Orçamento' }, h('summary', { text: g }));
        for (const p of ps) {
          let inp;
          if (p.type === 'bool') inp = h('input', { type: 'checkbox', checked: !!vals[p.key], onchange: (e) => (vals[p.key] = e.target.checked) });
          else if (p.type === 'enum') inp = h('select', { onchange: (e) => (vals[p.key] = e.target.value) }, p.options.map((o) => h('option', { value: o, selected: o === vals[p.key] }, o)));
          else inp = h('input', { type: 'number', min: p.min, max: p.max, step: p.type === 'float' ? 0.05 : 1, value: vals[p.key], onchange: (e) => (vals[p.key] = Number(e.target.value)) });
          inputs[p.key] = inp;
          d.append(h('label', { class: 'field', title: p.help || '' }, p.label, inp));
        }
        root.append(d);
      }
      const go = h('button', { class: 'btn primary', onclick: async () => {
        go.disabled = true;
        try { const params = {}; S.params.forEach((p) => (params[p.key] = vals[p.key])); await startRun(board, params, label.value); toast('Execução enfileirada'); }
        catch (e) { toast('Erro: ' + e.message); } finally { go.disabled = false; }
      } }, '▶ Iniciar');
      const stop = h('button', { class: 'btn danger', onclick: async () => { if (state.active) { await api.stop(state.active); toast('Parada solicitada'); } } }, '■ Parar ativa');
      root.append(h('div', { class: 'row' }, go, stop), h('p', { class: 'muted', style: { fontSize: '12px', margin: 0 } }, 'Parada forçada por relógio: no máximo 3600 s por execução. As execuções rodam uma por vez, em processo separado.'));
    };
    render();
    return { destroy() { root.remove(); }, resize() {} };
  },
};
