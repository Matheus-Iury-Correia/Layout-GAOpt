// Editor de netlist (tabela) + esquemático. A edição vive em state.draft.scenario.netlist (remove/add/connect/lock/unlock);
// o servidor aplica e devolve a netlist resultante (fonte da verdade): este painel só edita e mostra.
import { h, svg, toast } from '../util.js';
import { state } from '../store.js';
import { api } from '../api.js';

const clone = (x) => JSON.parse(JSON.stringify(x));
const post = (p, d) => fetch(p, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(d) }).then(async (r) => { const j = await r.json(); if (!r.ok) throw new Error(j.error); return j; });
const EMPTY = () => ({ remove: [], add: [], connect: [], lock: [], unlock: [] });
const hue = (s) => { let x = 0; for (const c of s) x = (x * 31 + c.charCodeAt(0)) % 360; return x; };
const netColor = (n) => (n ? `hsl(${hue(n)} 65% 48%)` : 'var(--muted)');

export default {
  label: 'Netlist e esquemático', defaults: { w: 6, h: 18, tab: 'tabela' }, minW: 3,
  create(host, ctx, cfg) {
    const root = h('div', { class: 'stack' }); host.append(root);
    const head = h('div', { class: 'panel-opts' }), body = h('div', { class: 'fill', style: { overflow: 'auto' } }), foot = h('div', { class: 'panel-opts' });
    root.append(head, body, foot);
    let P = null, err = '', timer = null, sel = null, hot = null;   // P: última prévia válida do servidor

    const D = () => state.draft;
    const E = () => { const sc = D().scenario ||= {}; return (sc.netlist ||= EMPTY()); };
    const nEdits = () => { const e = D()?.scenario?.netlist; return e ? e.remove.length + e.add.length + e.connect.length + e.lock.length + e.unlock.length : 0; };

    async function ensure() {
      const S = state.schema;
      state.draft ||= { board: state.boards[0]?.id, preset: S.default_preset, params: { ...S.presets[S.default_preset] }, label: '', scenario: null, setup: null };
      const d = D();
      if (!d.setup || d.setup.board !== d.board) { const s = await api.boardSetup(d.board); d.setup = { ...s, board: d.board }; d.scenario = { rules: clone(s.rules), net_classes: Object.fromEntries(s.nets.map((n) => [n.name, n.cls])) }; }
      return true;
    }
    function changed() {
      clearTimeout(timer);
      timer = setTimeout(async () => {
        try {
          const d = D(); const sc = { rules: d.scenario.rules, net_classes: d.scenario.net_classes, netlist: d.scenario.netlist };
          P = await post('/api/setup/preview', { board: d.board, scenario: sc }); err = ''; d.warnings = P.warnings; d.setup = { ...P, board: d.board };
          state.bus.emit('draft', null);
        } catch (e) { err = e.message; }
        render();
      }, 200);
      renderHead();
    }
    const upd = (fn) => { fn(E()); changed(); };

    // ---- operações de edição (sempre sobre o objeto de edição, nunca sobre a netlist resultante)
    const isAdded = (ref) => E().add.find((a) => a.ref === ref);
    function removeComp(ref) { upd((e) => { const a = isAdded(ref); if (a) e.add = e.add.filter((x) => x !== a); else { e.remove.push(ref); } e.connect = e.connect.filter((c) => c.ref !== ref); e.lock = e.lock.filter((r) => r !== ref); e.unlock = e.unlock.filter((r) => r !== ref); }); if (sel === ref) sel = null; }
    function restore(ref) { upd((e) => { e.remove = e.remove.filter((r) => r !== ref); }); }
    function setNet(ref, pad, net) {
      upd((e) => { const a = isAdded(ref); if (a) { a.pins[pad] = net; return; } e.connect = e.connect.filter((c) => !(c.ref === ref && c.pad === pad)); e.connect.push({ ref, pad, net }); });
    }
    function toggleLock(c) { upd((e) => { const on = c.fixed; e.lock = e.lock.filter((r) => r !== c.ref); e.unlock = e.unlock.filter((r) => r !== c.ref); (on ? e.unlock : e.lock).push(c.ref); }); }
    const netNames = () => (P?.netlist.nets || []).map((n) => n.name);

    function renderHead() {
      const n = nEdits();
      head.replaceChildren(...[
        h('div', { class: 'seg', role: 'tablist' }, ['tabela', 'esquematico'].map((t) => h('button', { class: 'btn sm' + (cfg.tab === t ? ' primary' : ''), role: 'tab', 'aria-selected': cfg.tab === t, onclick: () => { cfg.tab = t; render(); renderHead(); } }, t === 'tabela' ? 'Tabela' : 'Esquemático'))),
        h('span', { class: 'badge', title: 'edições pendentes neste cenário' }, `${n} edição(ões)`),
        P?.netlist_report && n ? h('span', { class: 'badge', title: `hash antes ${P.netlist_report.hash_before.slice(0, 8)} → depois ${P.netlist_report.hash_after.slice(0, 8)}` }, `netlist ${P.netlist_report.hash_before.slice(0, 6)}→${P.netlist_report.hash_after.slice(0, 6)}`) : null,
        n ? h('button', { class: 'btn sm danger', onclick: () => { D().scenario.netlist = EMPTY(); sel = null; changed(); } }, 'Desfazer tudo') : null].filter(Boolean));
    }

    // ---- tabela
    function tabela() {
      const frag = h('div', { class: 'form' });
      const dl = h('datalist', { id: 'nl-nets' }, netNames().map((n) => h('option', { value: n })));
      frag.append(dl, h('p', { class: 'muted', style: { fontSize: '12px' } }, 'Edite as ligações dos pinos, trave/destrave peças, remova ou adicione componentes. A netlist só muda aqui, no cenário: cada edição vira uma nova otimização (nunca muda durante a execução).'));
      const t = h('table', {}, h('thead', {}, h('tr', {}, ['Ref', 'Footprint', 'Trav.', 'Pinos (pad → rede)', ''].map((x) => h('th', { text: x })))));
      const tb = h('tbody');
      (P?.netlist.components || []).forEach((c) => {
        const added = !!isAdded(c.ref);
        tb.append(h('tr', { class: sel === c.ref ? 'sel' : '', onclick: () => { sel = c.ref; state.bus.emit('netsel', c.ref); } },
          h('td', {}, c.ref, added ? h('span', { class: 'badge', text: 'novo' }) : null), h('td', { text: c.fp }),
          h('td', {}, h('input', { type: 'checkbox', checked: c.fixed, 'aria-label': `Travar ${c.ref}`, onchange: () => toggleLock(c) })),
          h('td', { style: { whiteSpace: 'normal' } }, c.pins.map((p) => h('label', { style: { display: 'inline-block', margin: '1px 6px 1px 0', whiteSpace: 'nowrap' } }, p.pad + '→', h('input', { type: 'text', list: 'nl-nets', size: 6, value: p.net, placeholder: '—', style: { borderColor: netColor(p.net) }, onchange: (e) => setNet(c.ref, p.pad, e.target.value.trim()) })))),
          h('td', {}, h('button', { class: 'btn sm danger', 'aria-label': `Remover ${c.ref}`, onclick: (e) => { e.stopPropagation(); removeComp(c.ref); } }, '✕'))));
      });
      t.append(tb); frag.append(t);
      const rem = E().remove;
      if (rem.length) frag.append(h('div', { class: 'hint-box' }, 'Removidos: ', rem.map((r) => h('button', { class: 'btn sm', title: 'Restaurar', onclick: () => restore(r) }, `↺ ${r}`))));
      // adicionar componente
      const lib = P?.netlist.footprints.filter((f) => !f.thru) || [];
      const ref = h('input', { type: 'text', size: 6, placeholder: 'Ref (ex.: C9)' });
      const fp = h('select', {}, lib.map((f) => h('option', { value: f.name, text: f.name })));
      const pinsBox = h('span');
      const drawPins = () => { const f = lib.find((x) => x.name === fp.value); pinsBox.replaceChildren(...(f?.pads || []).map((p) => h('label', { style: { margin: '0 6px 0 0' } }, p + '→', h('input', { type: 'text', list: 'nl-nets', size: 6, 'data-pad': p })))); };
      fp.addEventListener('change', drawPins); drawPins();
      frag.append(h('details', { open: true }, h('summary', { text: 'Adicionar componente' }), h('div', { class: 'row', style: { flexWrap: 'wrap', gap: '6px' } }, ref, fp, pinsBox,
        h('button', { class: 'btn sm primary', onclick: () => {
          const r = ref.value.trim(); if (!r) return toast('Informe a referência');
          if ((P?.netlist.components || []).some((c) => c.ref === r)) return toast('Referência já existe');
          const pins = {}; pinsBox.querySelectorAll('input').forEach((i) => { if (i.value.trim()) pins[i.dataset.pad] = i.value.trim(); });
          upd((e) => e.add.push({ ref: r, footprint: fp.value, pins })); ref.value = '';
        } }, 'Adicionar'))));
      // redes
      const R = D().scenario.rules, nt = h('tbody');
      (P?.netlist.nets || []).forEach((n) => nt.append(h('tr', { class: hot === n.name ? 'sel' : '', onclick: () => { hot = hot === n.name ? null : n.name; render(); } },
        h('td', {}, h('span', { style: { color: netColor(n.name) } }, '● '), n.name, n.plane ? h('span', { class: 'badge', text: 'plano' }) : null),
        h('td', { class: 'num', text: n.pins.length }),
        h('td', {}, h('select', { onclick: (e) => e.stopPropagation(), onchange: (e) => { D().scenario.net_classes[n.name] = e.target.value; changed(); } }, R.classes.map((c) => h('option', { value: c.name, selected: (D().scenario.net_classes[n.name] || n.cls) === c.name }, c.name)))))));
      frag.append(h('details', {}, h('summary', { text: `Redes (${P?.netlist.nets.length || 0})` }), h('table', {}, h('thead', {}, h('tr', {}, ['Rede', 'Pinos', 'Classe'].map((x) => h('th', { text: x })))), nt)));
      return frag;
    }

    // ---- esquemático: caixas com pinos nos lados; clique na rede/pino destaca e liga os pinos; clique na caixa seleciona
    function esquematico() {
      const comps = P?.netlist.components || []; if (!comps.length) return h('div', { class: 'empty', text: 'Sem componentes.' });
      // ordem por conectividade (BFS pela rede mais conectada) para vizinhos ficarem próximos
      const by = {}; comps.forEach((c) => c.pins.forEach((p) => { if (p.net) (by[p.net] ||= new Set()).add(c.ref); }));
      const seen = new Set(), order = [];
      const nbr = (r) => { const s = new Set(); comps.find((c) => c.ref === r).pins.forEach((p) => p.net && by[p.net].forEach((x) => x !== r && s.add(x))); return [...s]; };
      comps.map((c) => c.ref).forEach((start) => { if (seen.has(start)) return; const q = [start]; seen.add(start); while (q.length) { const r = q.shift(); order.push(r); nbr(r).sort().forEach((x) => { if (!seen.has(x)) { seen.add(x); q.push(x); } }); } });
      const cols = Math.max(1, Math.ceil(Math.sqrt(order.length * 0.8))), BW = 150, GX = 120, GY = 26, RH = 15;
      const pos = {}, pinXY = {}; const rowH = []; let y = 10;
      const rows = []; for (let i = 0; i < order.length; i += cols) rows.push(order.slice(i, i + cols));
      const g = svg('g'); const wires = svg('g'), boxes = svg('g'); g.append(wires, boxes);
      rows.forEach((row) => {
        let mh = 0;
        row.forEach((ref, ci) => {
          const c = comps.find((k) => k.ref === ref), half = Math.ceil(c.pins.length / 2), ht = 24 + half * RH + 6, x = 90 + ci * (BW + GX);
          mh = Math.max(mh, ht); pos[ref] = { x, y, ht };
          const gb = svg('g', { style: 'cursor:pointer', onclick: null });
          gb.append(svg('rect', { x, y, width: BW, height: ht, rx: 4, fill: 'var(--surface2)', stroke: sel === ref ? 'var(--accent)' : 'var(--border)', 'stroke-width': sel === ref ? 2.5 : 1 }),
            svg('text', { x: x + BW / 2, y: y + 15, 'text-anchor': 'middle', 'font-size': 12, 'font-weight': 700, fill: 'var(--text)' }, `${ref}  ${c.fp}${c.fixed ? ' 🔒' : ''}`));
          gb.addEventListener('click', () => { sel = ref; state.bus.emit('netsel', ref); render(); });
          c.pins.forEach((p, k) => {
            const left = k < half, row2 = left ? k : k - half, py = y + 28 + row2 * RH, px = left ? x : x + BW;
            pinXY[`${ref}.${p.pad}`] = [left ? px - 14 : px + 14, py];
            const on = hot && p.net === hot;
            gb.append(svg('line', { x1: px, y1: py, x2: left ? px - 14 : px + 14, y2: py, stroke: netColor(p.net), 'stroke-width': on ? 3 : 1.5 }),
              svg('circle', { cx: left ? px - 14 : px + 14, cy: py, r: on ? 4 : 3, fill: netColor(p.net) }),
              svg('text', { x: left ? x + 6 : x + BW - 6, y: py + 4, 'text-anchor': left ? 'start' : 'end', 'font-size': 10, fill: 'var(--muted)' }, p.pad),
              svg('text', { x: left ? px - 20 : px + 20, y: py + 4, 'text-anchor': left ? 'end' : 'start', 'font-size': 11, fill: netColor(p.net), 'font-weight': on ? 700 : 400, style: 'cursor:pointer', onclick: null }, p.net || '—'));
            gb.lastChild.addEventListener('click', (ev) => { ev.stopPropagation(); hot = hot === p.net ? null : p.net; render(); });
          });
          boxes.append(gb);
        });
        y += mh + GY; rowH.push(mh);
      });
      if (hot) {   // fios da rede destacada: estrela ortogonal até o centróide
        const pts = Object.entries(pinXY).filter(([k]) => (P.netlist.nets.find((n) => n.name === hot)?.pins || []).some(([r, p]) => `${r}.${p}` === k)).map(([, v]) => v);
        if (pts.length > 1) { const cx = pts.reduce((a, p) => a + p[0], 0) / pts.length; pts.forEach((p) => wires.append(svg('polyline', { points: `${p[0]},${p[1]} ${cx},${p[1]} ${cx},${pts[0][1]}`, fill: 'none', stroke: netColor(hot), 'stroke-width': 1.6, 'stroke-dasharray': '4 2', opacity: 0.85 }))); }
      }
      const W = 100 + cols * (BW + GX), H = y + 10;
      const s = svg('svg', { viewBox: `0 0 ${W} ${H}`, width: '100%', style: `min-width:${Math.min(W, 900)}px;max-height:100%`, role: 'img', 'aria-label': 'Esquemático da netlist' }, g);
      const side = h('div', { class: 'row', style: { gap: '6px', flexWrap: 'wrap', margin: '4px 0' } },
        h('span', { class: 'muted', style: { fontSize: '12px' } }, 'Clique numa rede para destacar suas ligações; numa peça para selecioná-la.'),
        sel ? h('button', { class: 'btn sm danger', onclick: () => removeComp(sel) }, `Remover ${sel}`) : null,
        sel ? h('button', { class: 'btn sm', onclick: () => toggleLock(comps.find((c) => c.ref === sel)) }, 'Travar/destravar') : null,
        hot ? h('button', { class: 'btn sm', onclick: () => { hot = null; render(); } }, `Limpar destaque (${hot})`) : null);
      return h('div', {}, side, s);
    }

    function render() {
      if (!P) { body.replaceChildren(h('div', { class: 'empty', text: 'Carregando…' })); return; }
      body.replaceChildren(...[err ? h('div', { class: 'badge', style: { color: 'var(--danger)', whiteSpace: 'normal', display: 'block' } }, 'Edição inválida: ' + err + ' (use “Desfazer tudo” ou corrija).') : null, cfg.tab === 'tabela' ? tabela() : esquematico()].filter(Boolean));
      const r = P.netlist_report;
      foot.replaceChildren(h('span', { class: 'muted', style: { fontSize: '12px' } }, `${P.netlist.components.length} componentes · ${P.netlist.nets.length} redes`,
        r?.removed?.length ? ` · removidos: ${r.removed.join(', ')}` : '', r?.dropped_nets?.length ? ` · redes descartadas: ${r.dropped_nets.join(', ')}` : ''),
        ...(r?.warnings || []).map((w) => h('span', { class: 'badge', style: { color: 'var(--warn)', whiteSpace: 'normal' }, text: w })));
    }

    async function init() { try { if (await ensure()) { E(); changed(); } } catch (e) { body.replaceChildren(h('div', { class: 'empty' }, 'Erro: ' + e.message)); } }
    const off = [state.bus.on('draft', () => { if (!timer) return; })];
    renderHead(); init();
    return { destroy() { clearTimeout(timer); off.forEach((f) => f()); root.remove(); }, resize() {} };
  },
};
