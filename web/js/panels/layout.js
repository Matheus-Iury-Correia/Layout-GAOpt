import { h, svg, fmt, raf, toast } from '../util.js';
import { state, setSel, pickComp } from '../store.js';
import { api } from '../api.js';

const LAYER_COL = { 0: 'var(--l-top)', 2: 'var(--l-inner)', 3: 'var(--l-bot)' };
const NETPAL = ['#0072b2', '#d55e00', '#009e73', '#cc79a7', '#e69f00', '#56b4e9', '#7a5195', '#999999'];

export default {
  label: 'Layout', defaults: { w: 6, h: 14, runId: null, sol: 'best', show: { 0: true, 2: true, 3: true, vias: true, pads: true, court: false, refs: true, region: true }, net: '' }, minW: 3,
  create(host, ctx, cfg) {
    cfg.show ||= { ...this.defaults.show };
    const root = h('div', { class: 'stack' }); const opts = h('div', { class: 'panel-opts' }); const fill = h('div', { class: 'fill' }); root.append(opts, fill); host.append(root);
    const sv = svg('svg', { class: 'view', tabindex: 0, role: 'img', 'aria-label': 'Visualização do layout' }); fill.append(sv);
    let vb = null, data = null, info = null, loadSeq = 0;
    const solSel = h('select', { 'aria-label': 'Solução', onchange: (e) => { cfg.sol = e.target.value; ctx.save(); load(); } });
    const runSel = h('select', { 'aria-label': 'Execução', onchange: (e) => { cfg.runId = e.target.value || null; cfg.sol = 'best'; ctx.save(); fillSolOpts(); load(); } });
    const netSel = h('select', { 'aria-label': 'Destacar rede', onchange: (e) => { cfg.net = e.target.value; ctx.save(); draw(); } });
    const cb = (k, t) => h('label', {}, h('input', { type: 'checkbox', checked: !!cfg.show[k], onchange: (e) => { cfg.show[k] = e.target.checked; ctx.save(); draw(); } }), t);
    const compSel = h('select', { 'aria-label': 'Componente', onchange: (e) => { if (e.target.value) { pickComp(e.target.value, false, 'layout-list'); } else setSel({ refs: [], net: null }, 'layout-list'); } });
    const fillComps = () => { compSel.replaceChildren(h('option', { value: '' }, '(nenhum)'), ...(data?.components || []).map((c) => h('option', { value: c.ref, selected: state.sel.refs.has(c.ref) }, `${c.ref} · ${c.fp}`))); };
    opts.append(h('label', {}, 'Componente', compSel), h('label', {}, h('input', { type: 'checkbox', checked: cfg.follow !== false, onchange: (e) => { cfg.follow = e.target.checked; ctx.save(); } }), 'seguir seleção'), h('label', {}, 'Execução', runSel), h('label', {}, 'Solução', solSel), h('label', {}, 'Rede', netSel),
      h('details', { class: 'opts-more' }, h('summary', { text: 'Exibir' }), h('div', { class: 'opts-pop' }, cb(0, 'TOP'), cb(2, 'INNER2'), cb(3, 'BOTTOM'), cb('vias', 'vias'), cb('pads', 'pads'), cb('court', 'courtyard'), cb('refs', 'refs'), cb('region', 'região'))),
      h('button', { class: 'btn sm', onclick: () => { vb = null; draw(); } }, 'Ajustar'),
      h('button', { class: 'btn sm', title: 'Baixa a solução exibida em JSON', onclick: () => exp('json') }, '⬇ JSON'),
      h('button', { class: 'btn sm', title: 'Baixa .kicad_pcb (placas importadas do KiCad)', onclick: () => exp('kicad') }, '⬇ .kicad_pcb'));
    async function exp(fmt) {
      const id = rid(), r = state.runs.get(id);
      if (!r || !r.solutions.length || cfg.sol === 'initial') { toast('Escolha uma solução otimizada (execução concluída) para exportar.'); return; }
      const i = cfg.sol === 'best' ? 0 : +cfg.sol;
      const res = await fetch(`/api/runs/${id}/solutions/${i}/export?format=${fmt}`);
      if (!res.ok) { toast((await res.json().catch(() => ({}))).error || 'Falha ao exportar'); return; }
      const a = h('a', { href: URL.createObjectURL(await res.blob()), download: `${r.s.label.replace(/\s+/g, '_')}_sol${i}.${fmt === 'json' ? 'json' : 'kicad_pcb'}` }); a.click(); URL.revokeObjectURL(a.href);
    }
    const rid = () => cfg.runId || state.active;
    // barra de evolução: acompanha o melhor layout a cada melhora; dá para voltar no tempo e reproduzir
    const slider = h('input', { type: 'range', min: 0, max: 0, value: 0, 'aria-label': 'Geração', style: { flex: 1 }, oninput: (e) => { cfg.frame = +e.target.value; follow = cfg.frame >= maxFrame(); play(false); load(); } });
    const fLabel = h('span', { class: 'muted', style: { fontSize: '12px', minWidth: '210px' } });
    const playBtn = h('button', { class: 'btn sm', title: 'Reproduz a evolução', onclick: () => play(!timer) }, '▶');
    const evo = h('div', { class: 'panel-opts', style: { display: 'none' } }, playBtn, slider, fLabel);
    root.insertBefore(evo, fill);
    let follow = true, timer = null;
    const frames = () => state.runs.get(rid())?.frames || [];
    const maxFrame = () => Math.max(0, frames().length - 1);
    function play(on) {
      clearInterval(timer); timer = null; playBtn.textContent = '▶';
      if (!on) return; if (cfg.frame >= maxFrame()) cfg.frame = 0; playBtn.textContent = '⏸'; follow = false;
      timer = setInterval(() => { if (cfg.frame >= maxFrame()) { follow = true; play(false); return; } cfg.frame++; slider.value = cfg.frame; load(); }, 450);
    }
    const liveMode = () => { const r = state.runs.get(rid()); return cfg.sol === 'live' || (cfg.sol === 'best' && r && !r.solutions.length && r.frames.length); };
    function fillRunOpts() { runSel.replaceChildren(h('option', { value: '' }, '(ativa)'), ...[...state.runs.values()].map((r) => h('option', { value: r.s.id, selected: cfg.runId === r.s.id }, r.s.label))); }
    function fillSolOpts() {
      const r = state.runs.get(rid()); solSel.replaceChildren(h('option', { value: 'live' }, 'Evolução (melhor de cada geração)'), h('option', { value: 'draft' }, 'Rascunho (netlist editada)'), h('option', { value: 'initial' }, 'Inicial (antes)'), h('option', { value: 'best' }, 'Melhor área'),
        ...(r?.solutions || []).map((s, i) => h('option', { value: String(i) }, `#${i} · ${fmt(s.area)} mm² · ${fmt(s.length)} mm · ${s.n_vias} vias${s.fp_viol ? ` · ⚠ ${s.fp_viol} footprint` : ''}`)));
      solSel.value = cfg.sol;
    }
    async function load() {
      const id = rid(), r = state.runs.get(id), seq = ++loadSeq;
      if (cfg.sol === 'draft') { const ds = state.draft?.setup; const first = !data; data = ds?.initial || null; info = ds?.info || null; if (first) vb = null; fillNets(); ctx.setTitle('Layout · rascunho do cenário'); draw(); return; }
      if (r && liveMode()) {
        const fr = r.frames; evo.style.display = 'flex'; slider.max = Math.max(0, fr.length - 1);
        if (follow || cfg.frame == null || cfg.frame > fr.length - 1) cfg.frame = Math.max(0, fr.length - 1);
        slider.value = cfg.frame; const f = fr[cfg.frame];
        if (!f) { data = r.initial; info = r.info; fLabel.textContent = 'aguardando a 1ª solução factível…'; fillNets(); draw(); return; }
        fLabel.textContent = `ger ${f.gen} · ${f.t}s · ${f.area} mm² · ${f.length} mm · ${f.n_vias} vias`;
        data = f; info = r.info; fillNets(); ctx.setTitle(`Layout · ${r.s.label} · evolução`); draw(); return;
      }
      evo.style.display = 'none';
      if (!r) { data = null; draw(); return; }
      try {
        if (cfg.sol === 'initial') data = r.initial || (await api.initial(id));
        else if (!r.solutions.length) data = r.initial; // enquanto roda, mostra o inicial
        else data = await api.solution(id, cfg.sol === 'best' ? 0 : +cfg.sol);
        if (seq !== loadSeq) return; info = r.info; vb = null; fillNets();
        ctx.setTitle(`Layout · ${r.s.label}`); draw();
      } catch (e) { data = null; draw(); }
    }
    function fillNets() { const nets = (info?.nets || []).map((n) => n.name); netSel.replaceChildren(h('option', { value: '' }, '(todas)'), ...nets.map((n) => h('option', { value: n, selected: cfg.net === n }, n))); }
    const netColor = (n) => { const i = (info?.nets || []).findIndex((x) => x.name === n); return i < 0 ? '#888' : NETPAL[i % NETPAL.length]; };
    let lastData = null;
    function draw() {
      if (data !== lastData) { lastData = data; fillComps(); }
      sv.replaceChildren(); const W = fill.clientWidth, H = fill.clientHeight; if (!data || !info || W < 40) { sv.append(svg('text', { x: 20, y: 30 }, 'Inicie uma execução (painel “Cenário e setup” → ▶ Iniciar): a placa e o melhor layout aparecem aqui.')); return; }
      const [rx0, ry0, rx1, ry1] = info.region; const pad = 4;
      if (!vb) {
        let a = Infinity, b = Infinity, c = -Infinity, d = -Infinity;
        data.components.forEach((k) => { a = Math.min(a, k.court[0]); b = Math.min(b, k.court[1]); c = Math.max(c, k.court[2]); d = Math.max(d, k.court[3]); (k.slots || []).forEach((q) => { a = Math.min(a, q[0]); b = Math.min(b, q[1]); c = Math.max(c, q[2]); d = Math.max(d, q[3]); }); });
        vb = isFinite(a) ? { x: a - 3, y: b - 3, w: c - a + 6, h: d - b + 6 } : { x: rx0 - pad, y: ry0 - pad, w: rx1 - rx0 + 2 * pad, h: ry1 - ry0 + 2 * pad };
      }
      const asp = W / H; let { x, y, w, h: hh } = vb; if (w / hh < asp) { const nw = hh * asp; x -= (nw - w) / 2; w = nw; } else { const nh = w / asp; y -= (nh - hh) / 2; hh = nh; }
      sv.setAttribute('viewBox', `${x} ${-(y + hh)} ${w} ${hh}`); sv.__v = { x, y, w, h: hh, W, H };
      const g = svg('g', { transform: 'scale(1,-1)' }); sv.append(g); const S = cfg.show, hi = state.sel.net || cfg.net, SR = state.sel.refs, selNets = new Set();
      if (SR.size && !hi) data.components.forEach((c) => { if (SR.has(c.ref)) c.pads.forEach((p) => p.net && selNets.add(p.net)); });
      const dim = (n) => (hi ? (n !== hi ? 0.18 : 1) : selNets.size ? (selNets.has(n) ? 1 : 0.18) : 1), cdim = (ref) => (SR.size && !SR.has(ref) ? 0.4 : 1);
      if (S.region) g.append(svg('rect', { x: rx0, y: ry0, width: rx1 - rx0, height: ry1 - ry0, fill: 'none', stroke: 'var(--muted)', 'stroke-dasharray': '1 1', 'stroke-width': 0.15 }));
      (info.blocked || []).forEach((b) => g.append(svg('rect', { x: b[0], y: b[1], width: b[2] - b[0], height: b[3] - b[1], fill: 'var(--danger)', 'fill-opacity': 0.12 })));
      const slotRects = data.components.flatMap((c) => (c.slots || []).map((q) => ({ c, q })));
      if (slotRects.length) {   // cortes da placa (acompanham a peça): hachurado escuro
        const defs = svg('defs', {}), pt = svg('pattern', { id: 'slotHatch', width: 0.8, height: 0.8, patternUnits: 'userSpaceOnUse', patternTransform: 'rotate(45)' });
        pt.append(svg('rect', { width: 0.8, height: 0.8, fill: 'var(--surface)' }), svg('line', { x1: 0, y1: 0, x2: 0, y2: 0.8, stroke: 'var(--text)', 'stroke-width': 0.25 })); defs.append(pt); g.append(defs);
        slotRects.forEach(({ c, q }) => { const r = svg('rect', { class: 'slot-cut', x: q[0], y: q[1], width: q[2] - q[0], height: q[3] - q[1], fill: 'url(#slotHatch)', stroke: 'var(--text)', 'stroke-width': 0.12 }); r.append(svg('title', {}, `corte ${c.ref}`)); g.append(r); });
      }
      if (S.court) data.components.forEach((c) => g.append(svg('rect', { x: c.court[0], y: c.court[1], width: c.court[2] - c.court[0], height: c.court[3] - c.court[1], fill: 'none', stroke: 'var(--court)', 'stroke-width': 0.12, 'stroke-dasharray': '0.6 0.4' })));
      for (const L of [3, 2, 0]) if (S[L]) data.tracks.filter((t) => t.layer === L).forEach((t) => g.append(svg('line', { x1: t.a[0], y1: t.a[1], x2: t.b[0], y2: t.b[1], stroke: LAYER_COL[L], 'stroke-width': t.w, 'stroke-linecap': 'round', opacity: 0.8 * dim(t.net) })));
      if (S.pads) data.components.forEach((c) => c.pads.forEach((p) => g.append(svg('rect', { x: p.r[0], y: p.r[1], width: p.r[2] - p.r[0], height: p.r[3] - p.r[1], fill: p.net ? netColor(p.net) : 'var(--pad)', 'fill-opacity': 0.85 * Math.min(dim(p.net), hi ? 1 : cdim(c.ref)), stroke: SR.has(c.ref) ? 'var(--accent)' : 'var(--surface)', 'stroke-width': SR.has(c.ref) ? 0.18 : 0.05 }, svg('title', {}, `${c.ref}.${p.n} · ${p.net || 'sem rede'} · ${c.fp}`)))));
      data.components.forEach((c) => { if (SR.has(c.ref)) g.append(svg('rect', { x: c.court[0], y: c.court[1], width: c.court[2] - c.court[0], height: c.court[3] - c.court[1], fill: 'var(--accent)', 'fill-opacity': 0.08, stroke: 'var(--accent)', 'stroke-width': 0.25, 'pointer-events': 'none' })); });
      if (S.vias) data.vias.forEach((v) => { g.append(svg('circle', { cx: v.at[0], cy: v.at[1], r: v.dia / 2, fill: 'var(--surface)', stroke: 'var(--text)', 'stroke-width': 0.08, opacity: dim(v.net) }), svg('circle', { cx: v.at[0], cy: v.at[1], r: v.drill / 2, fill: 'var(--text)', opacity: dim(v.net) })); });
      if (S.refs) data.components.forEach((c) => { const cx = (c.court[0] + c.court[2]) / 2, cy = (c.court[1] + c.court[3]) / 2; const t = svg('text', { x: cx, y: -cy, transform: 'scale(1,-1)', 'text-anchor': 'middle', 'font-size': 1.4, fill: 'var(--text)', 'paint-order': 'stroke', stroke: 'var(--surface)', 'stroke-width': 0.35 }, c.ref); t.style.fontSize = '1.4px'; g.append(t); });
      const leg = svg('text', { x: 6, y: H - 8, transform: `scale(${w / W} ${hh / H})`, display: 'none' }); sv.append(leg);
    }
    // pan / zoom
    let drag = null;
    const toWorld = (e) => { const v = sv.__v, r = sv.getBoundingClientRect(); return [v.x + ((e.clientX - r.left) / r.width) * v.w, v.y + (1 - (e.clientY - r.top) / r.height) * v.h]; };
    sv.addEventListener('wheel', (e) => { if (!sv.__v) return; e.preventDefault(); const v = sv.__v, [cx, cy] = toWorld(e), k = e.deltaY < 0 ? 0.8 : 1.25; vb = { x: cx + (v.x - cx) * k, y: cy + (v.y - cy) * k, w: v.w * k, h: v.h * k }; draw(); }, { passive: false });
    // arrastar peças (só no modo rascunho): grava em scenario.netlist.place e atualiza a prévia no servidor
    let cdrag = null, pvTimer = null;
    const hitComp = (wx, wy) => { const inR = (r) => wx >= r[0] && wx <= r[2] && wy >= r[1] && wy <= r[3]; return (data?.components || []).find((c) => c.pads.some((q) => inR(q.r)) || inR(c.court)); };
    const snap = (v) => Math.round(v / 0.05) * 0.05;
    function setPlace(ref, x, y, rot) {
      const d = state.draft; const sc = (d.scenario ||= {}); const nl = (sc.netlist ||= { remove: [], add: [], connect: [], lock: [], unlock: [], place: [] }); nl.place ||= [];
      const a = (nl.add || []).find((k) => k.ref === ref);
      if (a) { a.x = +x.toFixed(3); a.y = +y.toFixed(3); a.rot = rot; }
      nl.place = nl.place.filter((q) => q.ref !== ref); if (!a) nl.place.push({ ref, x: +x.toFixed(3), y: +y.toFixed(3), rot });
      clearTimeout(pvTimer); pvTimer = setTimeout(preview, 150);
    }
    async function preview() {
      try {
        const d = state.draft; const sc = { rules: d.scenario.rules, net_classes: d.scenario.net_classes, netlist: d.scenario.netlist };
        const r = await fetch('/api/setup/preview', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ board: d.board, scenario: sc }) }); const j = await r.json();
        if (!r.ok) throw new Error(j.error);
        d.warnings = j.warnings; d.setup = { ...j, board: d.board }; state.bus.emit('draft', 'layout');
      } catch (e) { toast('Posição inválida: ' + e.message); }
    }
    sv.addEventListener('keydown', (e) => {     // L: trava/destrava a peça selecionada na posição atual (posicionar + travar)
      if ((e.key === 'l' || e.key === 'L') && cfg.sol === 'draft' && state.sel.refs.size === 1) {
        const c = data?.components.find((k) => k.ref === [...state.sel.refs][0]); if (!c) return; e.preventDefault();
        const nl = (state.draft.scenario.netlist ||= { remove: [], add: [], connect: [], lock: [], unlock: [], place: [] });
        nl.lock = (nl.lock || []).filter((r) => r !== c.ref); nl.unlock = (nl.unlock || []).filter((r) => r !== c.ref);
        if (c.fixed) nl.unlock.push(c.ref); else { nl.lock.push(c.ref); setPlace(c.ref, c.x, c.y, c.rot); return; }
        clearTimeout(pvTimer); pvTimer = setTimeout(preview, 100); return;
      }
    });
    sv.addEventListener('keydown', (e) => {
      if ((e.key !== 'r' && e.key !== 'R') || cfg.sol !== 'draft' || state.sel.refs.size !== 1) return;
      const c = data?.components.find((k) => k.ref === [...state.sel.refs][0]); if (!c || c.fixed) return;
      e.preventDefault(); setPlace(c.ref, c.x, c.y, (c.rot + (e.shiftKey ? 270 : 90)) % 360);
    });
    sv.addEventListener('pointerdown', (e) => {
      if (cfg.sol === 'draft' && data && sv.__v && e.button === 0) {
        const [wx, wy] = toWorld(e); const c = hitComp(wx, wy);
        if (c && !c.fixed) { sv.focus(); sv.setPointerCapture(e.pointerId); cdrag = { c, off: [wx - c.x, wy - c.y], cx: e.clientX, cy: e.clientY, moved: false, from: [c.x, c.y] }; return; }
      }
      if (!sv.__v) return; sv.setPointerCapture(e.pointerId); drag = { p: toWorld(e), v: { ...sv.__v }, cx: e.clientX, cy: e.clientY }; });
    sv.addEventListener('pointermove', (e) => {
      if (cdrag) {
        if (!cdrag.moved && Math.hypot(e.clientX - cdrag.cx, e.clientY - cdrag.cy) < 4) return; cdrag.moved = true;
        const [wx, wy] = toWorld(e), nx = snap(wx - cdrag.off[0]), ny = snap(wy - cdrag.off[1]), c = cdrag.c, dx = nx - c.x, dy = ny - c.y;
        const mv = (r) => [r[0] + dx, r[1] + dy, r[2] + dx, r[3] + dy]; c.court = mv(c.court); (c.slots || []).forEach((q, i) => { c.slots[i] = mv(q); }); c.pads.forEach((q) => { q.r = mv(q.r); }); c.x = nx; c.y = ny; draw(); return;
      }
      if (!drag) return; const r = sv.getBoundingClientRect(), dx = ((e.clientX - drag.cx) / r.width) * drag.v.w, dy = ((e.clientY - drag.cy) / r.height) * drag.v.h; vb = { x: drag.v.x - dx, y: drag.v.y + dy, w: drag.v.w, h: drag.v.h }; draw(); });
    sv.addEventListener('pointerup', (e) => {
      if (cdrag) { const k = cdrag; cdrag = null; if (k.moved) { setPlace(k.c.ref, k.c.x, k.c.y, k.c.rot); setSel({ refs: [k.c.ref], net: null }, 'layout'); return; } }
      const moved = drag && Math.hypot(e.clientX - drag.cx, e.clientY - drag.cy) > 4; drag = null;
      if (moved || !data || !sv.__v) return;
      const [wx, wy] = toWorld(e); const inR = (r) => wx >= r[0] && wx <= r[2] && wy >= r[1] && wy <= r[3];
      for (const c of data.components) { const p = c.pads.find((q) => inR(q.r)); if (p) { setSel({ refs: e.shiftKey ? [...state.sel.refs, c.ref] : [c.ref], net: p.net || null }, 'layout'); return; } }
      const c = data.components.find((k) => inR(k.court));
      if (c) pickComp(c.ref, e.shiftKey, 'layout'); else setSel({ refs: [], net: null }, 'layout');
    }); sv.addEventListener('dblclick', () => { vb = null; draw(); });
    let refresh = () => { fillRunOpts(); fillSolOpts(); load(); fillComps(); };
    let lastN = -1;
    const offs = [state.bus.on('active', () => { if (!cfg.runId) refresh(); }), state.bus.on('runs', () => { fillRunOpts(); const r = state.runs.get(rid()); const n = r?.solutions.length ?? -1; if (n !== lastN) { lastN = n; fillSolOpts(); load(); } else if (!data && r?.initial && r?.info) load(); }),
      state.bus.on('pick', () => { const p = state.pickSolution; if (p && (!cfg.runId || cfg.runId === p.run)) { cfg.runId = p.run; cfg.sol = String(p.i); fillRunOpts(); fillSolOpts(); load(); } })];
    function fitSel() {
      if (cfg.follow === false || !data) return;
      const rs = state.sel.refs, nt = state.sel.net; if (!rs.size && !nt) return;
      let a = Infinity, b = Infinity, c = -Infinity, d = -Infinity;
      data.components.forEach((k) => { const hit = rs.has(k.ref); k.pads.forEach((p) => { if (hit || (nt && p.net === nt && !rs.size)) { a = Math.min(a, p.r[0]); b = Math.min(b, p.r[1]); c = Math.max(c, p.r[2]); d = Math.max(d, p.r[3]); } }); });
      if (!isFinite(a)) return;
      const v = sv.__v; if (v && a >= v.x && c <= v.x + v.w && b >= v.y && d <= v.y + v.h) return;     // já visível: não mexe no zoom
      const m = Math.max(14, (c - a) * 0.8, (d - b) * 0.8); vb = { x: a - m, y: b - m, w: c - a + 2 * m, h: d - b + 2 * m };
    }
    offs.push(state.bus.on('selection', (src) => { if (src !== 'layout') fitSel(); fillComps(); draw(); }), state.bus.on('draft', () => { if (cfg.sol === 'draft') load(); }));
    let liveOff = null, liveFor = null;
    const hookLive = () => { const id = rid(); if (id === liveFor) return; liveOff?.(); liveFor = id; liveOff = id ? state.bus.on('live:' + id, () => { if (liveMode()) load(); }) : null; };
    offs.push(state.bus.on('active', hookLive), state.bus.on('runs', hookLive));
    const _refresh = refresh; refresh = () => { hookLive(); _refresh(); };
    refresh();
    return { destroy() { play(false); liveOff?.(); offs.forEach((f) => f()); root.remove(); }, resize: raf(draw) };
  },
};
