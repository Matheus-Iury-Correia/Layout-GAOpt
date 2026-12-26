// Renderizador do esquemático conectado (estilo Altium). Entrada: a geometria de /api/netlist/schematic (unidade 10 mil, y para baixo).
// Sem bibliotecas externas (offline, R-03). Cores por variáveis CSS (.sch em styles.css): paleta clássica do Altium (P-13) nos temas claro e escuro.
import { svg, h } from './util.js';

export const LIGHT = { '--sch-wire': '#000080', '--sch-body': '#FFFFB0', '--sch-line': '#800000', '--sch-text': '#000080', '--sch-port': '#800000', '--sch-bg': '#ffffff', '--sch-hot': '#0b7285', '--sch-ghost': '#c2255c' };
const TWIN = ['#e8590c', '#2f9e44', '#7048e8', '#1098ad', '#c2255c', '#e67700'];
const FONT = '"Times New Roman", Times, serif';
const PASSIVE = new Set(['resistor', 'capacitor', 'capacitor_pol', 'inductor', 'diode', 'zener', 'led']);

const key = (x, y) => `${x},${y}`;

// primitiva → elemento SVG (coordenadas já em u). `closed` = formas fechadas recebem o preenchimento do corpo.
function prim(pr, st) {
  const p = pr.p || [], line = { stroke: st.line, 'stroke-width': 1.2, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' };
  const fillAttr = pr.fill ? st.line : 'var(--sch-body)';
  switch (pr.t) {
    case 'line': return svg('line', { x1: p[0], y1: p[1], x2: p[2], y2: p[3], ...line });
    case 'rect': return svg('rect', { x: p[0], y: p[1], width: p[2], height: p[3], fill: fillAttr, ...line });
    case 'circle': return svg('circle', { cx: p[0], cy: p[1], r: p[2], fill: pr.fill ? st.line : 'none', ...line });
    case 'poly': { const pts = []; for (let i = 0; i < p.length; i += 2) pts.push(`${p[i]},${p[i + 1]}`); return svg(pr.closed === false ? 'polyline' : 'polygon', { points: pts.join(' '), fill: pr.closed === false ? 'none' : fillAttr, ...line }); }
    case 'path': return svg('path', { d: pr.d, fill: 'none', ...line });
    case 'text': return svg('text', { x: p[0], y: p[1], 'font-size': (pr.size || 10) * 0.7, 'text-anchor': 'middle', fill: st.line, 'font-family': FONT }, pr.s);
    default: return null;
  }
}

const sideDir = { left: [-1, 0], right: [1, 0], top: [0, -1], bottom: [0, 1] };

// o: {style:'ansi'|'iec', hot, selRefs:Set, ghosts:Set, twins:bool, values:{ref:{value,mpn}}, vb, onVB, onNet, onComp, onValue, onConnect}
export function renderSchematic(geo, o = {}) {
  const st = { line: 'var(--sch-line)', wire: 'var(--sch-wire)', text: 'var(--sch-text)', port: 'var(--sch-port)' };
  const style = o.style === 'iec' ? 'iec' : 'ansi';
  const [bx0, by0, bx1, by1] = geo.bounds;
  const vb = o.vb ? { ...o.vb } : { x: bx0, y: by0, w: bx1 - bx0, h: by1 - by0 };
  const root = svg('svg', { class: 'sch', 'data-sch': '1', viewBox: `${vb.x} ${vb.y} ${vb.w} ${vb.h}`, width: '100%', role: 'img', 'aria-label': 'Esquemático conectado', style: 'touch-action:none;height:clamp(300px,52vh,720px)' });
  root.append(svg('rect', { class: 'sch-bg', x: bx0 - 1e4, y: by0 - 1e4, width: bx1 - bx0 + 2e4, height: by1 - by0 + 2e4, fill: 'var(--sch-bg)' }));
  const gWires = svg('g', { class: 'sch-wires' }), gSyms = svg('g', { class: 'sch-syms' }), gLabels = svg('g', { class: 'sch-labels' }), gHit = svg('g', { class: 'sch-hit' }), gTop = svg('g', { class: 'sch-top' });
  root.append(gWires, gSyms, gLabels, gTop, gHit);
  const ghosts = o.ghosts || new Set(), hot = o.hot || null, selRefs = o.selRefs || new Set();

  // rede de cada ponto de pino (para dica e para ligar pino a pino)
  const ptNet = new Map();
  geo.wires.forEach((w) => { ptNet.set(key(...w.pts[0]), w.net); ptNet.set(key(...w.pts[w.pts.length - 1]), w.net); });
  geo.labels.forEach((l) => ptNet.set(key(l.x, l.y), l.net));
  const ghostPts = new Set();
  geo.symbols.filter((s) => ghosts.has(s.ref)).forEach((s) => s.pins.forEach((p) => { const d = sideDir[p.side]; ghostPts.add(key(p.x, p.y)); ghostPts.add(key(p.x + d[0] * geo.stub, p.y + d[1] * geo.stub)); }));

  // fios
  geo.wires.forEach((w) => {
    const pts = w.pts.map((q) => q.join(',')).join(' ');
    const g = w.pts.length && (ghostPts.has(key(...w.pts[0])) || ghostPts.has(key(...w.pts[w.pts.length - 1])));
    const on = hot && w.net === hot;
    gWires.append(svg('polyline', { points: pts, fill: 'none', stroke: g ? 'var(--sch-ghost)' : on ? 'var(--sch-hot)' : st.wire, 'stroke-width': on ? 2.6 : 1.3, 'stroke-dasharray': g ? '4 2' : null, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'data-net': w.net, class: 'sch-wire' + (on ? ' hot' : '') }));
    const hit = svg('polyline', { points: pts, fill: 'none', stroke: 'transparent', 'stroke-width': 7, 'data-net': w.net, style: 'cursor:pointer' }, svg('title', {}, w.net));
    hit.addEventListener('click', (ev) => { ev.stopPropagation(); o.onNet?.(w.net); });
    gHit.append(hit);
  });
  geo.junctions.forEach((j) => gWires.append(svg('circle', { cx: j.x, cy: j.y, r: 2.4, fill: hot && j.net === hot ? 'var(--sch-hot)' : st.wire, class: 'sch-junc' })));

  // rótulos e portas de alimentação
  geo.labels.forEach((l) => {
    const on = hot && l.net === hot, col = on ? 'var(--sch-hot)' : l.kind === 'power' ? st.port : st.text;
    const g = svg('g', { stroke: col, fill: 'none', 'stroke-width': 1.2, 'data-net': l.net, class: 'sch-label', style: 'cursor:pointer' });
    const d = l.dir; let tx = l.x + 4, ty = l.y - 3, anchor = 'start';
    if (l.kind === 'power' && l.symbol === 'power_gnd') {
      g.append(svg('line', { x1: l.x, y1: l.y, x2: l.x, y2: l.y + 4 }), svg('line', { x1: l.x - 7, y1: l.y + 4, x2: l.x + 7, y2: l.y + 4 }), svg('line', { x1: l.x - 4.5, y1: l.y + 7, x2: l.x + 4.5, y2: l.y + 7 }), svg('line', { x1: l.x - 2, y1: l.y + 10, x2: l.x + 2, y2: l.y + 10 }));
      tx = l.x + 9; ty = l.y + 11;
    } else if (l.kind === 'power') {
      g.append(svg('line', { x1: l.x, y1: l.y, x2: l.x, y2: l.y - 5 }), svg('line', { x1: l.x - 7, y1: l.y - 5, x2: l.x + 7, y2: l.y - 5 }));
      tx = l.x + 9; ty = l.y - 3;
    } else {
      const q = { left: [-1, 0], right: [1, 0], up: [0, -1], down: [0, 1] }[d] || [1, 0];
      g.append(svg('circle', { cx: l.x, cy: l.y, r: 1.6, fill: col }));
      tx = l.x + q[0] * 4 + (q[0] === 0 ? 3 : 0); ty = l.y + q[1] * 5 + (q[1] === 0 ? -3 : (q[1] > 0 ? 6 : 0)); anchor = q[0] < 0 ? 'end' : 'start';
    }
    g.append(svg('text', { x: tx, y: ty, 'font-size': 8, 'text-anchor': anchor, fill: col, stroke: 'none', 'font-family': FONT, 'font-weight': on ? 700 : 400 }, l.net));
    g.addEventListener('click', (ev) => { ev.stopPropagation(); o.onNet?.(l.net); });
    g.append(svg('title', {}, l.net));
    gLabels.append(g);
  });

  // gêmeos: mesma cor e letra A, B… por grupo
  const twinInfo = {};
  if (o.twins) {
    const seen = new Set(); let gi = 0;
    Object.entries(geo.twins || {}).forEach(([r, tw]) => {
      const grp = [r, ...tw].sort(); const gk = grp.join('|'); if (seen.has(gk)) return; seen.add(gk);
      grp.forEach((m, i) => { twinInfo[m] = { color: TWIN[gi % TWIN.length], letter: String.fromCharCode(65 + (i % 26)), group: grp }; }); gi++;
    });
  }

  // símbolos
  geo.symbols.forEach((s) => {
    const gh = ghosts.has(s.ref), vals = (o.values || {})[s.ref] || {}, tw = twinInfo[s.ref];
    const g = svg('g', { transform: `translate(${s.x},${s.y})`, 'data-ref': s.ref, class: 'sch-sym' + (gh ? ' ghost' : ''), style: 'cursor:pointer' });
    if (selRefs.has(s.ref)) g.append(svg('rect', { x: -4, y: -4, width: s.w + 8, height: s.h + 8, rx: 3, fill: 'none', stroke: 'var(--sch-hot)', 'stroke-width': 1.6, 'stroke-dasharray': '3 2' }));
    if (tw) g.append(svg('rect', { x: -6, y: -6, width: s.w + 12, height: s.h + 12, rx: 4, fill: tw.color, 'fill-opacity': 0.12, stroke: tw.color, 'stroke-width': 1.4 }), svg('text', { x: -4, y: -9, 'font-size': 9, 'font-weight': 700, fill: tw.color, 'font-family': FONT }, tw.letter));
    const body = svg('g', gh ? { opacity: 0.85, 'stroke-dasharray': '4 2' } : {});
    (s.prims[style] || s.prims.ansi).forEach((pr) => { const e = prim(pr, st); if (e) body.append(e); });
    g.append(body);
    const ra = s.ref_anchor, va = s.val_anchor;
    g.append(svg('text', { x: ra[0], y: ra[1], 'text-anchor': 'middle', 'font-size': 9, fill: gh ? 'var(--sch-ghost)' : st.text, 'font-family': FONT, class: 'sch-ref' }, s.ref + (gh ? ' (sugerido)' : '')));
    const vt = svg('text', { x: va[0], y: va[1], 'text-anchor': 'middle', 'font-size': 8, fill: st.text, 'font-family': FONT, class: 'sch-val', style: 'cursor:text' }, vals.value || s.fp);
    vt.addEventListener('click', (ev) => ev.stopPropagation());   // sem selecionar: o redesenho entre os dois cliques perderia o duplo clique
    vt.addEventListener('dblclick', (ev) => {
      ev.stopPropagation();
      const fo = svg('foreignObject', { x: va[0] - 35, y: va[1] - 10, width: 70, height: 14 });
      const inp = h('input', { type: 'text', value: vals.value || '', maxlength: 60, 'aria-label': `Valor de ${s.ref}`, style: { width: '66px', height: '12px', font: '8px sans-serif', padding: 0, boxSizing: 'border-box' } });
      fo.append(inp); g.append(fo); inp.focus(); inp.select();
      let done = false; const fin = (ok) => { if (done) return; done = true; fo.remove(); if (ok && inp.value !== (vals.value || '')) o.onValue?.(s.ref, inp.value); };
      inp.addEventListener('keydown', (e) => { e.stopPropagation(); if (e.key === 'Enter') fin(true); else if (e.key === 'Escape') fin(false); });
      inp.addEventListener('blur', () => fin(true));
    });
    g.append(vt);
    if (!(PASSIVE.has(s.kind) && s.pins.length <= 2) && !s.kind.startsWith('power') && s.kind !== 'netlabel') {
      s.pins.forEach((p) => {
        const lx = p.x - s.x, ly = p.y - s.y, d = sideDir[p.side];
        const px = lx + d[0] * 3, py = ly + d[1] * 3 + (d[1] === 0 ? -2 : d[1] > 0 ? 7 : -1);
        g.append(svg('text', { x: px, y: py, 'font-size': 6, 'text-anchor': d[0] > 0 ? 'start' : d[0] < 0 ? 'end' : 'middle', fill: st.text, 'font-family': FONT, class: 'sch-pin' }, p.pad));
      });
    }
    g.append(svg('title', {}, `${s.ref}${vals.value ? ' ' + vals.value : ''} · ${s.fp}${vals.mpn ? ' · ' + vals.mpn : ''}\n${s.pins.map((p) => `${p.pad}${p.role !== p.pad ? '·' + p.role : ''} → ${ptNet.get(key(p.x, p.y)) || '—'}`).join('\n')}`));
    g.addEventListener('click', (ev) => { ev.stopPropagation(); o.onComp?.(s.ref, ev.shiftKey); });
    gSyms.append(g);
    // áreas de arrastar pino a pino
    s.pins.forEach((p) => {
      const c = svg('circle', { cx: p.x, cy: p.y, r: 3.2, fill: 'transparent', 'data-ref': s.ref, 'data-pad': p.pad, 'data-net': ptNet.get(key(p.x, p.y)) || '', class: 'sch-pinhit', style: 'cursor:crosshair' }, svg('title', {}, `${s.ref}.${p.pad} → ${ptNet.get(key(p.x, p.y)) || '—'} (arraste até outro pino para ligar)`));
      gHit.append(c);
    });
  });

  // zoom (roda), pan (arrastar o fundo) e ligação pino a pino
  const apply = () => { root.setAttribute('viewBox', `${vb.x} ${vb.y} ${vb.w} ${vb.h}`); o.onVB?.({ ...vb }); };
  const toU = (ev) => { const r = root.getBoundingClientRect(); const k = Math.max(vb.w / r.width, vb.h / r.height); return [vb.x + (ev.clientX - r.left) * k, vb.y + (ev.clientY - r.top) * k, k]; };
  root.addEventListener('wheel', (ev) => {
    ev.preventDefault(); const [ux, uy] = toU(ev), f = ev.deltaY < 0 ? 0.85 : 1 / 0.85;
    vb.x = ux - (ux - vb.x) * f; vb.y = uy - (uy - vb.y) * f; vb.w *= f; vb.h *= f; apply();
  }, { passive: false });
  let pan = null, wire = null;
  root.addEventListener('pointerdown', (ev) => {
    const t = ev.target;
    if (t.classList?.contains('sch-pinhit')) {
      const [ux, uy] = toU(ev); wire = { from: { ref: t.dataset.ref, pad: t.dataset.pad, net: t.dataset.net }, x0: +t.getAttribute('cx'), y0: +t.getAttribute('cy'), el: svg('line', { x1: +t.getAttribute('cx'), y1: +t.getAttribute('cy'), x2: ux, y2: uy, stroke: 'var(--sch-ghost)', 'stroke-width': 1.5, 'stroke-dasharray': '3 2', 'pointer-events': 'none' }) };
      gTop.append(wire.el); root.setPointerCapture(ev.pointerId); return;
    }
    if (t === root || t.classList?.contains('sch-bg')) { pan = { x: ev.clientX, y: ev.clientY, vx: vb.x, vy: vb.y }; root.setPointerCapture(ev.pointerId); }
  });
  root.addEventListener('pointermove', (ev) => {
    if (wire) { const [ux, uy] = toU(ev); wire.el.setAttribute('x2', ux); wire.el.setAttribute('y2', uy); return; }
    if (pan) { const [, , k] = toU(ev); vb.x = pan.vx - (ev.clientX - pan.x) * k; vb.y = pan.vy - (ev.clientY - pan.y) * k; apply(); }
  });
  root.addEventListener('pointerup', (ev) => {
    if (wire) {
      wire.el.remove(); const w = wire; wire = null;
      const t = document.elementFromPoint(ev.clientX, ev.clientY);
      if (t?.classList?.contains('sch-pinhit') && (t.dataset.ref !== w.from.ref || t.dataset.pad !== w.from.pad)) o.onConnect?.(w.from, { ref: t.dataset.ref, pad: t.dataset.pad, net: t.dataset.net });
    }
    pan = null;
  });
  root.addEventListener('click', (ev) => { if (ev.target === root || ev.target.classList?.contains('sch-bg')) o.onBackground?.(); });

  return {
    el: root,
    fit() { Object.assign(vb, { x: bx0, y: by0, w: bx1 - bx0, h: by1 - by0 }); apply(); },
    // SVG autônomo (paleta clara fixa, sem camadas de interação) para exportar
    svgText() {
      const c = root.cloneNode(true);
      c.querySelectorAll('.sch-hit,.sch-top').forEach((e) => e.remove());
      c.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
      c.setAttribute('viewBox', `${bx0} ${by0} ${bx1 - bx0} ${by1 - by0}`);
      c.setAttribute('width', String((bx1 - bx0) * 2)); c.setAttribute('height', String((by1 - by0) * 2));
      c.removeAttribute('style'); c.setAttribute('style', Object.entries(LIGHT).map(([k, v]) => `${k}:${v}`).join(';'));
      return `<?xml version="1.0" encoding="UTF-8"?>\n${new XMLSerializer().serializeToString(c)}`;
    },
  };
}
