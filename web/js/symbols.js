// Desenho de símbolos de esquemático a partir dos DADOS (data/symbols/*.json, entregues em `component.geom` pelo servidor).
// Não há código por símbolo: adicionar um símbolo = adicionar um JSON. Unidades da geometria: 1 u = 10 mil (grade 10 u); SCALE px por u.
// Estilos: 'ansi' e 'iec' (se o símbolo não tem 'iec', usa 'ansi'); 'caixa' é tratado pelo painel.
import { svg } from './util.js';

export const SCALE = 2;
const num = (v) => v * SCALE;

// primitiva → elemento SVG (coordenadas em u)
function prim(pr, stroke) {
  const p = pr.p || [];
  switch (pr.t) {
    case 'line': return svg('line', { x1: num(p[0]), y1: num(p[1]), x2: num(p[2]), y2: num(p[3]) });
    case 'rect': return svg('rect', { x: num(p[0]), y: num(p[1]), width: num(p[2]), height: num(p[3]), ...(pr.fill ? { fill: stroke, 'fill-opacity': 0.85 } : {}) });
    case 'circle': return svg('circle', { cx: num(p[0]), cy: num(p[1]), r: num(p[2]), ...(pr.fill ? { fill: stroke } : {}) });
    case 'poly': {
      const pts = []; for (let i = 0; i < p.length; i += 2) pts.push(`${num(p[i])},${num(p[i + 1])}`);
      return svg(pr.closed === false ? 'polyline' : 'polygon', { points: pts.join(' '), ...(pr.fill ? { fill: stroke } : {}) });
    }
    case 'path': return svg('path', { d: pr.d, transform: `scale(${SCALE})`, 'vector-effect': 'non-scaling-stroke' }); // escala o caminho todo (flags de arco intactas)
    case 'text': return svg('text', { x: num(p[0]), y: num(p[1]), 'font-size': (pr.size || 10) * SCALE * 0.6, 'text-anchor': 'middle', fill: stroke, stroke: 'none' }, pr.s);
    default: return null;
  }
}

export const hasGeom = (c) => !!(c && c.geom);
export const size = (geom) => ({ w: num(geom.w), h: num(geom.h) });
// posição de cada pino em px, relativa ao canto do símbolo: [{role,pad,x,y,side}]
export const pinPos = (geom) => geom.pins.map((p) => ({ ...p, x: num(p.x), y: num(p.y) }));

// devolve <g> com o desenho (coordenadas locais 0..w × 0..h em px). `st` = 'ansi' | 'iec'
export function draw(geom, st, stroke = 'var(--text)') {
  const g = svg('g', { stroke, 'stroke-width': 1.6, fill: 'none', 'stroke-linecap': 'round', 'stroke-linejoin': 'round' });
  (geom.prims[st] || geom.prims.ansi).forEach((pr) => { const e = prim(pr, stroke); if (e) g.append(e); });
  return g;
}
