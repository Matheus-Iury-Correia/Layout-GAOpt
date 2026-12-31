// BOM e circuitos (T-070): importa uma BOM XLSX, escolhe o gathering, casa as refs da otimização com os designators da empresa
// e confere footprints/símbolos pelo MESMO banco da tabela e do esquemático (vem de /api/setup/preview, sem lista própria).
// Divergência só aparece como relatório: nada aqui desabilita a execução da otimização.
import { h, toast } from '../util.js';
import { state } from '../store.js';

const post = (p, body, raw) => fetch(p, { method: 'POST', headers: raw ? { 'Content-Type': 'application/octet-stream' } : { 'Content-Type': 'application/json' }, body: raw ? body : JSON.stringify(body) })
  .then(async (r) => { const j = await r.json().catch(() => ({})); if (!r.ok) throw new Error(j.error || r.statusText); return j; });
const FIELDS = [['designator', 'Designator'], ['gathering', 'Gathering'], ['value', 'Valor'], ['mpn', 'MPN'], ['footprint', 'Footprint']];
const FP_TXT = { ok: 'ok', incompativel: 'incompatível', desconhecido: 'desconhecido' };
const EMPTY = () => ({ remove: [], add: [], connect: [], lock: [], unlock: [], place: [] });

export default {
  label: 'BOM e circuitos', defaults: { w: 6, h: 18 }, minW: 4,
  create(host) {
    const root = h('div', { class: 'stack' }); host.append(root);
    const head = h('div', { class: 'panel-opts' }), body = h('div', { class: 'fill', style: { overflow: 'auto' } });
    root.append(head, body);
    // arquivo: linhas completas ficam aqui (o servidor não guarda a BOM); o resto é recalculado pelo servidor
    let file = null, mapping = {}, gathering = '', refmap = {}, res = null, comps = [], fps = {}, err = '', timer = null, seq = 0, inflight = 0, key = '';
    const busyMark = () => { root.dataset.busy = (timer || inflight > 0) ? '1' : '0'; };
    root.dataset.busy = '0';
    const D = () => state.draft;
    const scen = () => { const d = D(); return { rules: d.scenario?.rules, net_classes: d.scenario?.net_classes, netlist: d.scenario?.netlist }; };

    async function loadBoard() {                           // componentes e footprints do cenário atual (mesma fonte da tabela)
      const d = D(); if (!d?.board) return false;
      const j = await post('/api/setup/preview', { board: d.board, scenario: scen() });
      comps = j.netlist.components; fps = Object.fromEntries(j.netlist.footprints.map((f) => [f.name, f])); return true;
    }
    async function parseFile(f, sheet) {
      try {
        const buf = await f.arrayBuffer();
        const r = await post('/api/bom/parse' + (sheet ? `?sheet=${encodeURIComponent(sheet)}` : ''), buf, true);
        file = { name: f.name, blob: f, ...r }; mapping = { ...r.suggested_mapping }; gathering = ''; refmap = {}; res = null; err = '';
      } catch (e) { file = null; res = null; err = e.message; }
      draw(); schedule(true);
    }
    function schedule(now) {
      clearTimeout(timer); timer = setTimeout(run, now ? 0 : 300); busyMark();
    }
    async function run() {
      timer = null; if (!file) { busyMark(); return; }
      const my = ++seq; inflight++; busyMark();     // só a resposta mais recente vale (como na T-068)
      try {
        await loadBoard();
        const ask = () => post('/api/bom/match', { board: D().board, scenario: scen(), rows: file.rows, mapping, gathering, refmap });
        let r = await ask();
        if (my !== seq) return;
        const names = Object.keys(r.parse.gatherings);
        if (!names.includes(gathering)) { gathering = names[0] || ''; if (gathering) { r = await ask(); if (my !== seq) return; } }
        const k = JSON.stringify([r, comps.map((c) => c.ref + c.fp + c.value), err]);
        err = ''; if (k !== key) { key = k; res = r; draw(); }
      } catch (e) { if (my === seq) { err = e.message; key = ''; draw(); } } finally { inflight--; busyMark(); }
    }

    const mapped = () => (res?.match?.matched || []).reduce((a, m) => ((a[m.ref] = m), a), {});
    function drawHead() {
      head.replaceChildren(
        h('label', { class: 'btn sm primary', title: 'Escolher a BOM em XLSX' }, 'Escolher BOM (.xlsx)',
          h('input', { type: 'file', accept: '.xlsx', 'aria-label': 'Arquivo da BOM', style: { display: 'none' }, onchange: (e) => { const f = e.target.files[0]; if (f) parseFile(f); } })),
        file ? h('span', { class: 'muted' }, file.name) : null,
        file && file.sheets.length > 1 ? h('label', {}, 'Planilha', h('select', { 'aria-label': 'Planilha', onchange: (e) => parseFile(file.blob, e.target.value) }, ...file.sheets.map((s) => h('option', { value: s, selected: s === file.sheet }, s)))) : null,
        res?.match ? h('span', { class: 'badge', 'data-role': 'resumo' }, `${res.match.resumo.casados} casados · ${res.match.resumo.sem_bom} sem BOM · ${res.match.resumo.sem_placa} sem placa · fp ok ${res.match.resumo.fp_ok} / incompatível ${res.match.resumo.fp_incompativel} / desconhecido ${res.match.resumo.fp_desconhecido}`) : null,
        h('button', { class: 'btn sm', disabled: !res?.match, title: 'Copia valor e MPN da BOM para o cenário (tabela e esquemático passam a mostrá-los)', onclick: apply }, 'Aplicar valores e MPN ao cenário'),
        h('button', { class: 'btn sm', title: 'Baixa a BOM XLSX da solução selecionada no painel de layout', onclick: exportBom }, '⬇ Exportar BOM (XLSX)'));
    }
    function draw() {
      drawHead(); body.replaceChildren();
      if (err) body.append(h('div', { class: 'hint-box', role: 'alert', style: { color: 'var(--danger)' } }, err));
      if (!file) { if (!err) body.append(h('div', { class: 'hint-box' }, 'Carregue a BOM da empresa (XLSX). Ela é conferida contra o circuito do cenário: designators, footprints e símbolos. Divergências só aparecem como relatório; a otimização nunca é bloqueada.')); return; }
      // 1. pré-visualização
      body.append(h('details', {}, h('summary', {}, `Pré-visualização (${file.rows.length - 1} linhas)`),
        h('table', {}, h('thead', {}, h('tr', {}, ...file.header.map((c) => h('th', { text: c })))), h('tbody', {}, ...file.preview.map((r) => h('tr', {}, ...file.header.map((_, i) => h('td', { text: r[i] ?? '' }))))))));
      // 2. mapeamento
      body.append(h('div', { class: 'panel-opts' }, ...FIELDS.map(([f, t]) => h('label', {}, t,
        h('select', { 'aria-label': `Coluna de ${t}`, 'data-field': f, onchange: (e) => { mapping[f] = e.target.value; if (f === 'gathering') gathering = ''; schedule(); } },
          h('option', { value: '' }, '(nenhuma)'), ...file.header.map((c) => h('option', { value: c, selected: mapping[f] === c }, c)))))));
      if (!res) return;
      for (const e of res.parse.errors) body.append(h('div', { class: 'hint-box', role: 'alert', style: { color: 'var(--danger)' } }, e));
      for (const w of res.parse.warnings) body.append(h('div', { class: 'hint-box', 'data-role': 'aviso' }, '⚠ ' + w));
      // 3. gathering
      const G = res.parse.gatherings;
      body.append(h('div', { class: 'panel-opts' }, h('label', {}, 'Gathering',
        h('select', { 'aria-label': 'Gathering', onchange: (e) => { gathering = e.target.value; refmap = {}; schedule(true); } },
          ...Object.entries(G).map(([n, g]) => h('option', { value: n, selected: n === gathering }, `${n}, ${g.n} itens, ${g.bloco_min ?? '–'} a ${g.bloco_max ?? '–'}`))))));
      const m = res.match; if (!m) return;
      // 4. casamento
      const byRef = mapped(), sug = Object.fromEntries(m.sugestoes.map((s) => [s.ref, s.designator]));
      const used = new Set(m.matched.map((x) => x.designator));
      body.append(h('div', { class: 'panel-opts' },
        h('button', { class: 'btn sm' + (m.sugestoes.length ? ' primary' : ''), disabled: !m.sugestoes.length, onclick: () => { m.sugestoes.forEach((s) => { refmap[s.ref] = s.designator; }); schedule(true); } }, `Aceitar sugestões (${m.sugestoes.length})`),
        h('button', { class: 'btn sm', disabled: !Object.keys(refmap).length, onclick: () => { refmap = {}; schedule(true); } }, 'Limpar correspondência')));
      for (const e of m.erros) body.append(h('div', { class: 'hint-box', role: 'alert', style: { color: 'var(--danger)' } }, e));
      const livres = Object.keys(G).length ? [...m.sem_placa] : [];
      const rows = comps.map((c) => {
        const mm = byRef[c.ref], cur = mm?.designator || '', opts = [...new Set([cur, ...livres].filter(Boolean))];
        const fpi = fps[c.fp];
        return h('tr', { 'data-ref': c.ref },
          h('td', { text: c.ref }),
          h('td', {}, h('span', { title: fpi ? `${fpi.family}: ${fpi.desc}; pads ${fpi.pads.join(', ')}` : '' }, c.fp)),
          h('td', { text: c.symbol }),
          h('td', {}, h('select', { 'aria-label': `Designator de ${c.ref}`, 'data-ref': c.ref, onchange: (e) => { if (e.target.value) refmap[c.ref] = e.target.value; else delete refmap[c.ref]; schedule(true); } },
            h('option', { value: '' }, sug[c.ref] ? `(sugestão: ${sug[c.ref]})` : '(sem correspondência)'), ...opts.map((o) => h('option', { value: o, selected: o === cur }, o)))),
          h('td', { text: mm?.footprint_bom || '' }),
          h('td', {}, mm ? h('span', { class: 'badge ' + (mm.fp_status === 'ok' ? 'done' : 'failed'), 'data-fp': mm.fp_status, title: `canônico: ${mm.canonico}` }, FP_TXT[mm.fp_status]) : ''),
          h('td', { text: mm?.value || '' }));
      });
      body.append(h('table', { 'data-role': 'casamento' }, h('thead', {}, h('tr', {}, ...['Ref', 'Footprint (placa)', 'Símbolo', 'Designator (BOM)', 'Footprint (BOM)', 'Footprint', 'Valor'].map((t) => h('th', { text: t })))), h('tbody', {}, ...rows)));
      if (m.sem_placa.length) body.append(h('div', { class: 'hint-box', 'data-role': 'sem-placa' }, 'Designators do gathering sem componente na otimização: ', m.sem_placa.join(', ')));
      void used;
    }
    async function apply() {
      const d = D(), m = res?.match; if (!d || !m) return;
      const nl = (d.scenario.netlist ||= EMPTY());
      nl.values = { ...(nl.values || {}), ...res.apply.values }; nl.mpn = { ...(nl.mpn || {}), ...res.apply.mpn };
      d.scenario.bom = { gathering, refmap: Object.fromEntries(m.matched.map((x) => [x.ref, x.designator])), mapping: { ...mapping }, arquivo: file.name, aplicado: true };
      try {
        const j = await post('/api/setup/preview', { board: d.board, scenario: scen() });
        d.warnings = j.warnings; d.setup = { ...j, board: d.board }; state.bus.emit('draft', 'layout');
        toast('Valores e MPN aplicados ao cenário.');
      } catch (e) { toast('Falha ao aplicar: ' + e.message); }
    }
    async function exportBom() {
      const id = state.active, r = state.runs.get(id);
      if (!r || !r.solutions?.length) { toast('Escolha uma execução concluída com solução para exportar.'); return; }
      const i = 0;
      const res2 = await fetch(`/api/runs/${id}/solutions/${i}/export?format=bom`);
      if (!res2.ok) { toast((await res2.json().catch(() => ({}))).error || 'Falha ao exportar'); return; }
      const a = h('a', { href: URL.createObjectURL(await res2.blob()), download: `${(r.s.label || id).replace(/\s+/g, '_')}_sol${i}_bom.xlsx` }); a.click(); URL.revokeObjectURL(a.href);
    }
    draw();
    // quando o cenário muda por outro painel (edição, outra placa), refaz a conferência
    const off = [state.bus.on('draft', (src) => { if (file && src !== 'bom') schedule(); }), state.bus.on('active', () => drawHead())];
    return { destroy() { off.forEach((f) => f?.()); clearTimeout(timer); seq++; } };
  },
};
