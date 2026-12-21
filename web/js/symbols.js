// Banco de símbolos de esquemático (SVG vetorial, sem imagens externas). Estilos: 'ansi' (zigue-zague) e 'iec' (retângulo);
// 'caixa' é tratado pelo painel (caixa genérica com lista de pinos). Cada símbolo: tamanho, terminais por papel e o desenho.
// Convenção: diodo/LED com pino 1 = catodo (lado direito); MOSFET: G à esquerda, D em cima, S embaixo; BJT: B, C em cima, E embaixo.
import { svg } from './util.js';

const W = 150;
const L = (x1, y1, x2, y2) => svg('line', { x1, y1, x2, y2 });
const P = (d, extra = {}) => svg('path', { d, fill: 'none', ...extra });

export const KINDS = {
  resistor: { h: 46, pins: { 1: [0, 23], 2: [W, 23] } },
  capacitor: { h: 46, pins: { 1: [0, 23], 2: [W, 23] } },
  inductor: { h: 46, pins: { 1: [0, 23], 2: [W, 23] } },
  diode: { h: 46, pins: { A: [0, 23], K: [W, 23] } },
  led: { h: 56, pins: { A: [0, 28], K: [W, 28] } },
  nmos: { h: 84, pins: { G: [0, 42], D: [W, 14], S: [W, 70] } },
  pmos: { h: 84, pins: { G: [0, 42], D: [W, 14], S: [W, 70] } },
  npn: { h: 84, pins: { B: [0, 42], C: [W, 14], E: [W, 70] } },
  pnp: { h: 84, pins: { B: [0, 42], C: [W, 14], E: [W, 70] } },
};
export const hasSymbol = (kind) => kind in KINDS;

// papel de cada pad: por nome quando coincide (G/S/D…), senão pela ordem dos pads (1,2,3…) na ordem dos papéis do símbolo
export function assignRoles(kind, padNames) {
  const roles = Object.keys(KINDS[kind].pins);
  const byName = roles.every((r) => padNames.includes(r)) ? Object.fromEntries(roles.map((r) => [r, r])) : null;
  if (byName) return byName;
  const ord = [...padNames].sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
  if (ord.length < roles.length) return null;
  const map = {}; // papéis do símbolo na ordem canônica: resistor 1,2; diodo K,A → pad 1 = K (catodo); MOSFET 1,2,3 = G,S,D; BJT 1,2,3 = B,E,C
  const canon = { diode: ['K', 'A'], led: ['K', 'A'], nmos: ['G', 'S', 'D'], pmos: ['G', 'S', 'D'], npn: ['B', 'E', 'C'], pnp: ['B', 'E', 'C'] }[kind] || roles;
  canon.forEach((r, i) => { map[r] = ord[i]; });
  return map;
}

// devolve <g> com o desenho (coordenadas locais 0..W × 0..h). `st` = 'ansi' | 'iec'
export function draw(kind, st, stroke = 'var(--text)') {
  const g = svg('g', { stroke, 'stroke-width': 1.6, fill: 'none', 'stroke-linecap': 'round', 'stroke-linejoin': 'round' });
  const add = (...e) => g.append(...e);
  switch (kind) {
    case 'resistor':
      if (st === 'iec') add(L(0, 23, 45, 23), svg('rect', { x: 45, y: 15, width: 60, height: 16 }), L(105, 23, W, 23));
      else add(P('M0 23 H42 L48 9 L60 37 L72 9 L84 37 L96 9 L102 23 H150'));
      break;
    case 'capacitor':
      add(L(0, 23, 68, 23), L(68, 8, 68, 38), L(82, 8, 82, 38), L(82, 23, W, 23)); break;
    case 'inductor':
      if (st === 'iec') add(L(0, 23, 40, 23), svg('rect', { x: 40, y: 15, width: 70, height: 16, fill: stroke, 'fill-opacity': 0.85 }), L(110, 23, W, 23));
      else add(P('M0 23 H35 a10 10 0 0 1 20 0 a10 10 0 0 1 20 0 a10 10 0 0 1 20 0 a10 10 0 0 1 20 0 H150'));
      break;
    case 'diode': case 'led': {
      const y = kind === 'led' ? 28 : 23;
      add(L(0, y, 62, y), svg('path', { d: `M62 ${y - 14} L62 ${y + 14} L90 ${y} Z` }), L(90, y - 14, 90, y + 14), L(90, y, W, y));
      if (kind === 'led') add(L(70, 10, 80, 2), L(80, 2, 76, 3), L(80, 2, 79, 6), L(82, 14, 92, 6), L(92, 6, 88, 7), L(92, 6, 91, 10));
      break;
    }
    case 'nmos': case 'pmos':
      add(L(0, 42, 52, 42), L(52, 24, 52, 60),                     // porta
        L(62, 24, 62, 34), L(62, 37, 62, 47), L(62, 50, 62, 60),   // canal tracejado
        L(62, 29, W - 40, 29), L(W - 40, 29, W - 40, 14), L(W - 40, 14, W, 14),                   // dreno
        L(62, 55, W - 40, 55), L(W - 40, 55, W - 40, 70), L(W - 40, 70, W, 70),                   // fonte
        kind === 'nmos' ? P('M62 42 L74 36 M62 42 L74 48') : P('M74 42 L62 36 M74 42 L62 48'), L(62, 42, W - 40, 42), L(W - 40, 42, W - 40, 55));
      break;
    case 'npn': case 'pnp':
      add(L(0, 42, 60, 42), L(60, 24, 60, 60), L(60, 33, W - 40, 14), L(W - 40, 14, W, 14), L(60, 51, W - 40, 70), L(W - 40, 70, W, 70),
        kind === 'npn' ? svg('path', { d: 'M80 64 L88 58 L92 66 Z', fill: stroke }) : svg('path', { d: 'M70 50 L78 50 L74 58 Z', fill: stroke }));
      break;
    default: break;
  }
  return g;
}
