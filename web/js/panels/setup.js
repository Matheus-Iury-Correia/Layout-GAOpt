// Cenário completo: placa + regras de projeto (estilo Altium: classes, pares, IPC-2221, redes→classes) + parâmetros do GA/roteador.
// Fonte editável (novo cenário) ou somente leitura (a execução ativa), com "Usar como novo cenário".
import { h, toast, fmt } from '../util.js';
import { state } from '../store.js';
import { api } from '../api.js';
import { startRun } from '../runs.js';

const clone = (x) => JSON.parse(JSON.stringify(x));
const post = (p, d) => fetch(p, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(d) }).then(async (r) => { const j = await r.json(); if (!r.ok) throw new Error(j.error); return j; });

export default {
  label: 'Cenário e setup', defaults: { w: 4, h: 24, tab: 'regras', source: 'new' }, minW: 3,
  create(host, ctx, cfg) {
    const S = state.schema;
    state.draft ||= { board: cfg.board || state.boards[0]?.id, preset: S.default_preset, params: { ...S.presets[S.default_preset] }, label: '', scenario: null, setup: null };
    const D = state.draft;
    const root = h('div', { class: 'stack' }); host.append(root);
    const head = h('div', { class: 'panel-opts' }); const body = h('div', { class: 'fill', style: { overflow: 'auto' } }); const foot = h('div', { class: 'panel-opts' });
    root.append(head, body, foot);
    let view = null, timer = null, ro = false;   // view: {board, params, scenario, setup}

    const runView = () => { const r = state.runs.get(state.active); return r?.detail ? { board: r.s.board, params: r.detail.cfg, scenario: r.detail.scenario, setup: r.detail.setup, label: r.s.label } : null; };
    async function loadSetup(board, scenario) { return post('/api/setup/preview', { board, scenario }); }
    async function ensureDraft() {
      if (!D.setup || D.setup.board !== D.board) { const s = await api.boardSetup(D.board); D.setup = { ...s, board: D.board }; D.scenario = { rules: clone(s.rules), net_classes: Object.fromEntries(s.nets.map((n) => [n.name, n.cls])) }; }
    }
    function scenarioOf(v) { return { rules: v.scenario.rules, net_classes: v.scenario.net_classes, netlist: v.scenario.netlist }; }
    function refresh() { clearTimeout(timer); timer = setTimeout(async () => { try { const p = await loadSetup(D.board, scenarioOf(D)); D.setup = { ...p, board: D.board }; D.warnings = p.warnings; renderMatrix(); renderFoot(); } catch (e) { D.warnings = [{ level: 'erro', msg: e.message }]; renderFoot(); } }, 250); }

    const num = (obj, key, step = 0.05, min = 0, dis = ro) => h('input', { type: 'number', step, min, value: obj[key], disabled: ro, onchange: (e) => { obj[key] = Number(e.target.value); refresh(); } });
    let matrixHost = h('div');
    function renderMatrix() {
      const m = D.setup?.matrix; if (!m || !matrixHost) return;
      const rows = m.cells.map((row, i) => h('tr', {}, h('th', { text: m.classes[i] }), ...row.map((c) => h('td', { class: 'num', title: `origem: ${c.src}` }, fmt(c.mm, 3), ' ', h('span', { class: 'badge', text: c.src })))));
      matrixHost.replaceChildren(h('table', {}, h('thead', {}, h('tr', {}, h('th', {}), ...m.classes.map((c) => h('th', { text: c })))), h('tbody', {}, rows)));
    }
    const bodies = {
      regras(v) {
        const R = v.scenario.rules, setup = v.setup || D.setup; const frag = h('div', { class: 'form' });
        const names = R.classes.map((c) => c.name);
        frag.append(h('div', { class: 'row' }, ...Object.entries(setup.locked_meta).map(([k, l]) => h('span', { class: 'badge', title: l }, `🔒 ${k}: ${Array.isArray(R.locked[k]) ? R.locked[k].join(',') : R.locked[k] === true ? 'sim' : R.locked[k]}${k === 'grid' ? ' mm' : ''}`))));
        // globais
        const g = h('details', { open: true }, h('summary', { text: 'Valores globais (mm)' }));
        setup.globals_meta.forEach((m) => g.append(h('label', { class: 'field', title: m.help }, m.label, num(R.globals, m.key, 0.05))));
        g.append(h('label', { class: 'field', title: 'Custo de uma via em células de grade' }, 'Custo da via (células)', h('input', { type: 'number', min: 1, step: 1, value: R.via_cost, disabled: ro, onchange: (e) => { R.via_cost = Number(e.target.value); refresh(); } })));
        g.append(h('label', { class: 'field', title: 'Desmarcado: nenhuma via sobre ou junto de pad (a via pode destruir a máscara e o pad deixa de soldar). Marque só se o fabricante preencher e tampar as vias.' }, 'Permitir via em pad (via preenchida/tampada)', h('input', { type: 'checkbox', checked: !!R.via_in_pad, disabled: ro, onchange: (e) => { R.via_in_pad = e.target.checked; refresh(); } })));
        frag.append(g);
        // IPC
        const ipc = h('select', { disabled: ro, onchange: (e) => { R.ipc_category = e.target.value; refresh(); } }, h('option', { value: '' }, 'desligado'), ...Object.entries(setup.ipc_categories).map(([k, t]) => h('option', { value: k, selected: R.ipc_category === k }, `${k} · ${t}`)));
        frag.append(h('details', { open: true }, h('summary', { text: 'Folga por tensão (IPC-2221, placeholder)' }), h('label', { class: 'field' }, 'Categoria', ipc),
          h('p', { class: 'muted', style: { fontSize: '12px', margin: '4px 0' } }, 'A folga entre duas classes passa a ser o maior entre a regra da classe, o par e a tabela IPC-2221 para a diferença de tensão. Não é creepage (IEC 60664) nem certificação.')));
        // classes
        const t = h('table', {}, h('thead', {}, h('tr', {}, ...['Classe', 'Largura', 'Folga', 'Via Ø', 'Furo', 'Tensão V', ''].map((x) => h('th', { text: x })))));
        const tb = h('tbody'); R.classes.forEach((c, i) => tb.append(h('tr', {}, h('td', {}, h('input', { type: 'text', value: c.name, disabled: ro, size: 8, onchange: (e) => { const old = c.name; c.name = e.target.value.trim() || old; Object.keys(D.scenario.net_classes).forEach((k) => { if (D.scenario.net_classes[k] === old) D.scenario.net_classes[k] = c.name; }); R.pairs.forEach((p) => { if (p.a === old) p.a = c.name; if (p.b === old) p.b = c.name; }); if (R.default_class === old) R.default_class = c.name; refresh(); render(); } })),
          ...['width', 'clearance', 'via_dia', 'via_drill'].map((k) => h('td', {}, num(c, k, 0.05))), h('td', {}, num(c, 'voltage', 10)),
          h('td', {}, ro || R.classes.length < 2 ? '' : h('button', { class: 'btn sm danger', 'aria-label': 'Remover classe', onclick: () => { R.classes.splice(i, 1); R.pairs = R.pairs.filter((p) => p.a !== c.name && p.b !== c.name); Object.keys(D.scenario.net_classes).forEach((k) => { if (D.scenario.net_classes[k] === c.name) D.scenario.net_classes[k] = R.classes[0].name; }); refresh(); render(); } }, '✕')))));
        t.append(tb);
        frag.append(h('details', { open: true }, h('summary', { text: 'Classes de rede (mm)' }), h('div', { style: { overflow: 'auto' } }, t),
          ro ? '' : h('button', { class: 'btn sm', onclick: () => { R.classes.push({ name: `classe${R.classes.length + 1}`, width: 0.3, clearance: 0.2, via_dia: 0.6, via_drill: 0.3, voltage: 0 }); refresh(); render(); } }, '＋ Classe')));
        // pares
        const pt = h('tbody'); R.pairs.forEach((p, i) => pt.append(h('tr', {}, ...['a', 'b'].map((k) => h('td', {}, h('select', { disabled: ro, onchange: (e) => { p[k] = e.target.value; refresh(); } }, names.map((n) => h('option', { value: n, selected: p[k] === n }, n))))), h('td', {}, num(p, 'clearance', 0.1)),
          h('td', {}, ro ? '' : h('button', { class: 'btn sm danger', onclick: () => { R.pairs.splice(i, 1); refresh(); render(); } }, '✕')))));
        frag.append(h('details', { open: true }, h('summary', { text: 'Regras entre pares de classes (folga, mm)' }), h('table', {}, h('thead', {}, h('tr', {}, h('th', { text: 'Classe A' }), h('th', { text: 'Classe B' }), h('th', { text: 'Folga' }), h('th'))), pt),
          ro ? '' : h('button', { class: 'btn sm', onclick: () => { R.pairs.push({ a: names[0], b: names[1] || names[0], clearance: 1.0 }); refresh(); render(); } }, '＋ Par')));
        // matriz
        matrixHost = h('div'); frag.append(h('details', { open: true }, h('summary', { text: 'Folga efetiva entre classes (calculada)' }), matrixHost)); renderMatrix();
        // redes
        const nt = h('tbody'); setup.nets.forEach((n) => nt.append(h('tr', {}, h('td', { text: n.name }), h('td', {}, h('select', { disabled: ro, onchange: (e) => { v.scenario.net_classes[n.name] = e.target.value; refresh(); } }, names.map((c) => h('option', { value: c, selected: (v.scenario.net_classes[n.name] ?? n.cls) === c }, c)))), h('td', { class: 'num', text: n.pins }), h('td', { text: n.plane ? 'plano' : '' }))));
        frag.append(h('details', {}, h('summary', { text: `Redes → classe (${setup.nets.length})` }), h('table', {}, h('thead', {}, h('tr', {}, ['Rede', 'Classe', 'Pinos', ''].map((x) => h('th', { text: x })))), nt),
          h('p', { class: 'muted', style: { fontSize: '12px' } }, `netlist ${setup.netlist_hash.slice(0, 10)}… (regras e classes nunca mudam a conectividade)`)));
        return frag;
      },
      algoritmo(v) {
        const frag = h('div', { class: 'form' }); const P = v.params; const groups = {};
        S.params.forEach((p) => (groups[p.group] ||= []).push(p));
        for (const [g, ps] of Object.entries(groups)) {
          const d = h('details', { open: ['Orçamento', 'Roteador'].includes(g) }, h('summary', { text: g }));
          ps.forEach((p) => {
            const val = p.key === 'wrong' ? P.wrong ?? 0 : P[p.key]; let inp;
            if (p.type === 'bool') inp = h('input', { type: 'checkbox', checked: !!val, disabled: ro, onchange: (e) => (P[p.key] = e.target.checked) });
            else if (p.type === 'enum') inp = h('select', { disabled: ro, onchange: (e) => (P[p.key] = e.target.value) }, p.options.map((o) => h('option', { value: o, selected: o === val }, o)));
            else inp = h('input', { type: 'number', min: p.min, max: p.max, step: p.type === 'float' ? 0.05 : 1, value: val, disabled: ro, onchange: (e) => (P[p.key] = Number(e.target.value)) });
            d.append(h('label', { class: 'field', title: p.help || '' }, p.label, inp));
          });
          frag.append(d);
        }
        frag.append(h('p', { class: 'muted', style: { fontSize: '12px' } }, 'Fixos por projeto: grade 0,25 mm (R-01), camadas e plano de GND, netlist e peças travadas.'));
        return frag;
      },
      json(v) { return h('pre', { class: 'log' }, JSON.stringify({ board: v.board, params: v.params, scenario: v.scenario }, null, 1)); },
    };

    function renderHead() {
      const tabs = [['regras', 'Regras de projeto'], ['algoritmo', 'Algoritmo e roteador'], ['json', 'JSON']];
      const src = h('select', { 'aria-label': 'Fonte', onchange: (e) => { cfg.source = e.target.value; ctx.save(); render(); } }, h('option', { value: 'new', selected: cfg.source === 'new' }, 'Novo cenário (editável)'), h('option', { value: 'run', selected: cfg.source === 'run' }, 'Execução ativa (leitura)'));
      head.replaceChildren(h('label', {}, 'Fonte', src), ...tabs.map(([k, t]) => h('button', { class: `btn sm${cfg.tab === k ? ' primary' : ''}`, onclick: () => { cfg.tab = k; ctx.save(); render(); } }, t)));
    }
    function renderFoot() {
      foot.replaceChildren();
      const warns = (ro ? [] : D.warnings || D.setup?.warnings || []);
      if (warns.length) foot.append(h('div', { style: { width: '100%' } }, warns.map((w) => h('div', { class: 'badge', style: { color: w.level === 'erro' ? 'var(--danger)' : 'var(--warn)', display: 'block', margin: '2px 0', whiteSpace: 'normal' } }, `${w.level}: ${w.msg}`))));
      if (ro) { foot.append(h('button', { class: 'btn primary', onclick: () => { const rv = runView(); if (!rv) return; D.board = rv.board; D.params = clone(rv.params); D.scenario = clone(rv.scenario); D.setup = null; cfg.source = 'new'; ensureDraft().then(render); toast('Copiado para o novo cenário'); } }, 'Usar como novo cenário')); return; }
      const bsel = h('select', { 'aria-label': 'Placa', onchange: async (e) => { D.board = e.target.value; D.setup = null; D.scenario = null; await render(); } }, state.boards.map((b) => h('option', { value: b.id, selected: b.id === D.board }, `${b.name}`)));
      const up = h('input', { type: 'file', accept: '.kicad_pcb', hidden: true, onchange: async (e) => { const f = e.target.files[0]; if (!f) return; try { const r = await api.upload(f.name, await f.arrayBuffer()); state.boards = await api.boards(); D.board = r.id; D.setup = null; toast(`Importada: ${r.components} componentes`); render(); } catch (er) { toast('Falha: ' + er.message); } } });
      const psel = h('select', { 'aria-label': 'Preset', onchange: (e) => { D.preset = e.target.value; D.params = { ...S.presets[e.target.value] }; render(); } }, Object.keys(S.presets).map((k) => h('option', { value: k, selected: k === D.preset }, S.preset_labels[k] || k)));
      const label = h('input', { type: 'text', placeholder: 'Rótulo', value: D.label, size: 12, onchange: (e) => (D.label = e.target.value) });
      const go = h('button', { class: 'btn primary', onclick: async () => { go.disabled = true; try { const params = {}; S.params.forEach((p) => (params[p.key] = p.key === 'wrong' ? D.params.wrong ?? 0 : D.params[p.key])); await startRun(D.board, params, D.label, scenarioOf(D)); toast('Execução enfileirada'); } catch (e) { toast('Erro: ' + e.message); } finally { go.disabled = false; } } }, '▶ Iniciar');
      const stop = h('button', { class: 'btn danger', onclick: async () => { if (state.active) { await api.stop(state.active); toast('Parada solicitada'); } } }, '■ Parar ativa');
      foot.append(h('label', {}, 'Placa', bsel), h('button', { class: 'btn sm', onclick: () => up.click() }, 'Importar .kicad_pcb'), up, h('label', {}, 'Preset', psel), label, go, stop);
    }
    async function render() {
      ro = cfg.source === 'run';
      renderHead();
      try {
        if (ro) { const r = state.runs.get(state.active); if (r && !r.detail) { const d = await api.run(r.s.id); const setup = await loadSetup(r.s.board, d.scenario && Object.keys(d.scenario).length ? d.scenario : null); r.detail = { cfg: d.cfg, scenario: d.scenario && d.scenario.rules ? d.scenario : { rules: setup.rules, net_classes: Object.fromEntries(setup.nets.map((n) => [n.name, n.cls])) }, setup }; }
          view = runView(); }
        else { await ensureDraft(); view = { board: D.board, params: D.params, scenario: D.scenario, setup: D.setup }; }
      } catch (e) { body.replaceChildren(h('div', { class: 'empty' }, 'Erro: ' + e.message)); return; }
      if (!view) { body.replaceChildren(h('div', { class: 'empty' }, 'Nenhuma execução ativa.')); renderFoot(); return; }
      body.replaceChildren(bodies[cfg.tab](view)); renderFoot();
    }
    const off = [state.bus.on('active', () => { if (cfg.source === 'run') render(); })];
    render();
    return { destroy() { off.forEach((f) => f()); root.remove(); }, resize() {} };
  },
};
