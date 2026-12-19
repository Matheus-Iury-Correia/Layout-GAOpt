// Gráfico SVG genérico: séries de linha/dispersão, eixos "agradáveis", zoom (roda / seleção), pan (arrastar com Shift),
// duplo clique restaura, tooltip por ponto mais próximo, legenda com liga/desliga, escala log opcional.
import { svg, h, niceTicks, fmt, raf } from './util.js';

export class Chart {
  /** @param {HTMLElement} host */
  constructor(host, { xLabel = '', yLabel = '', onPick = null, empty = 'sem dados' } = {}) {
    this.empty = empty; this.host = host; this.opt = { xLabel, yLabel }; this.onPick = onPick;
    this.series = []; this.off = new Set(); this.view = null; this.logY = false; this.logX = false;
    this.m = { l: 54, r: 14, t: 12, b: 36 };
    this.wrap = h('div', { class: 'stack' }); this.legend = h('div', { class: 'legend' });
    this.fill = h('div', { class: 'fill' }); this.tip = h('div', { class: 'tip', hidden: true });
    this.svg = svg('svg', { class: 'chart', role: 'img', tabindex: 0 });
    this.fill.append(this.svg, this.tip); this.wrap.append(this.legend, this.fill); host.append(this.wrap);
    this.draw = raf(() => this._draw());
    this.ro = new ResizeObserver(() => this.draw()); this.ro.observe(this.fill);
    this._events();
  }
  destroy() { this.ro.disconnect(); this.wrap.remove(); }
  /** series: [{id,label,color,pts:[[x,y]...],kind:'line'|'dots',dash,w,r,meta:[...]}] */
  set(series, { xLabel, yLabel, logY, logX } = {}) {
    this.series = series; if (xLabel != null) this.opt.xLabel = xLabel; if (yLabel != null) this.opt.yLabel = yLabel;
    if (logY != null) this.logY = logY; if (logX != null) this.logX = logX;
    this._legend(); this.draw();
  }
  resetView() { this.view = null; this.draw(); }
  _legend() {
    this.legend.replaceChildren(...this.series.filter((s) => s.label).map((s) => h('button', {
      class: this.off.has(s.id) ? 'off' : '', title: 'Mostrar/ocultar',
      onclick: () => { this.off.has(s.id) ? this.off.delete(s.id) : this.off.add(s.id); this._legend(); this.draw(); },
    }, h('span', { class: 'dot', style: { background: s.color } }), s.label)));
  }
  _bounds() {
    let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
    for (const s of this.series) if (!this.off.has(s.id)) for (const [x, y] of s.pts) {
      if (y == null || Number.isNaN(y) || (this.logY && y <= 0) || (this.logX && x <= 0)) continue;
      x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y);
    }
    if (!isFinite(x0)) return null;
    if (x0 === x1) { x0 -= 1; x1 += 1; } if (y0 === y1) { y0 -= 1; y1 += 1; }
    const pad = (a, b, lg) => (lg ? [a / 1.1, b * 1.1] : [a - (b - a) * 0.05, b + (b - a) * 0.05]);
    const [ya, yb] = pad(y0, y1, this.logY), [xa, xb] = this.logX ? pad(x0, x1, true) : [x0, x1 + (x1 - x0) * 0.02];
    return { x0: xa, x1: xb, y0: ya, y1: yb };
  }
  _draw() {
    const W = this.fill.clientWidth, H = this.fill.clientHeight, m = this.m; if (W < 40 || H < 40) return;
    const sv = this.svg; sv.setAttribute('viewBox', `0 0 ${W} ${H}`); sv.replaceChildren();
    const b = this.view || this._bounds();
    if (!b) { sv.append(svg('text', { x: W / 2, y: H / 2, 'text-anchor': 'middle' }, this.empty)); return; }
    this.b = b; const iw = W - m.l - m.r, ih = H - m.t - m.b;
    const tx = (v) => (this.logX ? Math.log(v / b.x0) / Math.log(b.x1 / b.x0) : (v - b.x0) / (b.x1 - b.x0));
    const ty = (v) => (this.logY ? Math.log(v / b.y0) / Math.log(b.y1 / b.y0) : (v - b.y0) / (b.y1 - b.y0));
    this.X = (v) => m.l + tx(v) * iw; this.Y = (v) => m.t + (1 - ty(v)) * ih;
    const tk = (lo, hi, lg) => (lg ? decades(lo, hi) : niceTicks(lo, hi, Math.max(3, Math.floor((lg === 0 ? ih : iw) / 70))));
    const xt = tk(b.x0, b.x1, this.logX), yt = tk(b.y0, b.y1, this.logY ? true : 0);
    const g = svg('g'); sv.append(g);
    for (const v of yt) { const y = this.Y(v); g.append(svg('line', { x1: m.l, x2: W - m.r, y1: y, y2: y, stroke: 'var(--grid)' }), svg('text', { x: m.l - 6, y: y + 4, 'text-anchor': 'end' }, fmtTick(v))); }
    for (const v of xt) { const x = this.X(v); g.append(svg('line', { y1: m.t, y2: H - m.b, x1: x, x2: x, stroke: 'var(--grid)' }), svg('text', { x, y: H - m.b + 15, 'text-anchor': 'middle' }, fmtTick(v))); }
    g.append(svg('line', { x1: m.l, x2: W - m.r, y1: H - m.b, y2: H - m.b, stroke: 'var(--border)' }), svg('line', { x1: m.l, x2: m.l, y1: m.t, y2: H - m.b, stroke: 'var(--border)' }),
      svg('text', { x: m.l + iw / 2, y: H - 4, 'text-anchor': 'middle' }, this.opt.xLabel),
      svg('text', { transform: `translate(12 ${m.t + ih / 2}) rotate(-90)`, 'text-anchor': 'middle' }, this.opt.yLabel));
    const cid = 'c' + Math.random().toString(36).slice(2);
    sv.append(svg('clipPath', { id: cid }, svg('rect', { x: m.l, y: m.t, width: iw, height: ih })));
    const body = svg('g', { 'clip-path': `url(#${cid})` }); sv.append(body);
    this.hit = [];
    for (const s of this.series) {
      if (this.off.has(s.id)) continue;
      const ok = s.pts.map((p, i) => [p, i]).filter(([p]) => p[1] != null && !Number.isNaN(p[1]) && (!this.logY || p[1] > 0) && (!this.logX || p[0] > 0));
      if (s.kind === 'dots') {
        for (const [p, i] of ok) {
          const sel = s.sel?.has?.(i);
          body.append(svg('circle', { cx: this.X(p[0]), cy: this.Y(p[1]), r: sel ? (s.r || 3.5) + 2.5 : s.r || 3.5, fill: s.color, 'fill-opacity': sel ? 1 : 0.65, stroke: sel ? 'var(--text)' : 'none', 'stroke-width': 1.5 }));
        }
      } else if (ok.length) {
        const d = ok.map(([p], i) => `${i ? 'L' : 'M'}${this.X(p[0]).toFixed(1)},${this.Y(p[1]).toFixed(1)}`).join('');
        body.append(svg('path', { d, fill: 'none', stroke: s.color, 'stroke-width': s.w || 1.8, 'stroke-dasharray': s.dash || null, 'stroke-linejoin': 'round', opacity: s.opacity ?? 1 }));
      }
      for (const [p, i] of ok) this.hit.push({ s, p, i, x: this.X(p[0]), y: this.Y(p[1]) });
    }
    this.cross = svg('g'); sv.append(this.cross);
    this.selBox = svg('rect', { fill: 'var(--accent)', 'fill-opacity': 0.15, stroke: 'var(--accent)', hidden: true }); sv.append(this.selBox);
  }
  _events() {
    const sv = this.svg; let drag = null;
    const pos = (e) => { const r = sv.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
    const inv = (px, py) => { const b = this.b, m = this.m, W = this.fill.clientWidth, H = this.fill.clientHeight; const fx = (px - m.l) / (W - m.l - m.r), fy = 1 - (py - m.t) / (H - m.t - m.b);
      return [this.logX ? b.x0 * (b.x1 / b.x0) ** fx : b.x0 + fx * (b.x1 - b.x0), this.logY ? b.y0 * (b.y1 / b.y0) ** fy : b.y0 + fy * (b.y1 - b.y0)]; };
    sv.addEventListener('wheel', (e) => {
      if (!this.b) return; e.preventDefault(); const [px, py] = pos(e), [cx, cy] = inv(px, py), k = e.deltaY < 0 ? 0.8 : 1.25, b = this.b;
      const z = (lo, hi, c, lg) => (lg ? [c * (lo / c) ** k, c * (hi / c) ** k] : [c + (lo - c) * k, c + (hi - c) * k]);
      const [x0, x1] = e.shiftKey ? [b.x0, b.x1] : z(b.x0, b.x1, cx, this.logX), [y0, y1] = e.ctrlKey ? [b.y0, b.y1] : z(b.y0, b.y1, cy, this.logY);
      this.view = { x0, x1, y0, y1 }; this.draw();
    }, { passive: false });
    sv.addEventListener('dblclick', () => this.resetView());
    sv.addEventListener('pointerdown', (e) => { if (!this.b || e.button !== 0) return; sv.setPointerCapture(e.pointerId); drag = { p: pos(e), pan: e.shiftKey, b: { ...this.b } }; });
    sv.addEventListener('pointermove', (e) => {
      const [px, py] = pos(e);
      if (drag) {
        const [sx, sy] = drag.p;
        if (drag.pan) { const [ax, ay] = inv(sx, sy), [bx, by] = inv(px, py), b = drag.b; this.view = this.logX || this.logY ? this.view : { x0: b.x0 + ax - bx, x1: b.x1 + ax - bx, y0: b.y0 + ay - by, y1: b.y1 + ay - by }; this.draw(); }
        else { Object.entries({ x: Math.min(sx, px), y: Math.min(sy, py), width: Math.abs(px - sx), height: Math.abs(py - sy) }).forEach(([k, v]) => this.selBox.setAttribute(k, v)); this.selBox.removeAttribute('hidden'); }
        return;
      }
      this._hover(px, py);
    });
    sv.addEventListener('pointerup', (e) => {
      if (!drag) return; const [px, py] = pos(e), [sx, sy] = drag.p; const wasPan = drag.pan; drag = null;
      if (this.selBox) this.selBox.setAttribute('hidden', '');
      if (wasPan) return;
      if (Math.abs(px - sx) > 6 && Math.abs(py - sy) > 6) { const [ax, ay] = inv(Math.min(sx, px), Math.max(sy, py)), [bx, by] = inv(Math.max(sx, px), Math.min(sy, py)); this.view = { x0: ax, x1: bx, y0: ay, y1: by }; this.draw(); }
      else { const n = this._near(px, py, 14); if (n && this.onPick) this.onPick(n); }
    });
    sv.addEventListener('pointerleave', () => { if (!drag) { this.tip.hidden = true; this.cross?.replaceChildren(); } });
  }
  _near(px, py, rad = 30) {
    let best = null, bd = rad * rad; for (const p of this.hit || []) { const d = (p.x - px) ** 2 + (p.y - py) ** 2; if (d < bd) { bd = d; best = p; } } return best;
  }
  _hover(px, py) {
    const n = this._near(px, py, 40); this.cross.replaceChildren();
    if (!n) { this.tip.hidden = true; return; }
    this.cross.append(svg('circle', { cx: n.x, cy: n.y, r: 5, fill: 'none', stroke: n.s.color, 'stroke-width': 2 }));
    const lines = n.s.tip ? n.s.tip(n.p, n.i) : `${fmt(n.p[0], 0)} · ${fmt(n.p[1], 3)}`;
    this.tip.replaceChildren(h('b', { text: n.s.label || '' }), h('br'), lines); this.tip.hidden = false;
    const W = this.fill.clientWidth; this.tip.style.left = `${Math.min(n.x + 10, W - 170)}px`; this.tip.style.top = `${Math.max(n.y - 40, 0)}px`;
  }
}
function decades(lo, hi) { const out = []; for (let e = Math.floor(Math.log10(lo)); e <= Math.ceil(Math.log10(hi)); e++) for (const m of [1, 2, 5]) { const v = m * 10 ** e; if (v >= lo && v <= hi) out.push(v); } return out; }
const fmtTick = (v) => (Math.abs(v) >= 1e4 || (Math.abs(v) < 0.01 && v !== 0) ? v.toExponential(0) : +v.toPrecision(4) + '');
