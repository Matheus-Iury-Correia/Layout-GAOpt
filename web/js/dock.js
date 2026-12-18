// Gerenciador de painéis em grade de 12 colunas: arrastar pelo cabeçalho, redimensionar pelo canto,
// compactação vertical automática, teclado (setas = mover, Shift+setas = redimensionar), persistência.
import { h } from './util.js';
const COLS = 12, ROW = 36, GAP = 8;

const hit = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
export function compact(items, movingId) {
  const order = [...items].sort((a, b) => (a.id === movingId ? -1 : b.id === movingId ? 1 : a.y - b.y || a.x - b.x));
  const placed = [];
  for (const p of order) {
    p.w = Math.min(Math.max(p.w, p.minW || 2), COLS); p.x = Math.min(Math.max(p.x, 0), COLS - p.w);
    p.h = Math.max(p.h, p.minH || 4); p.y = Math.max(p.y, 0);
    if (p.id !== movingId) { p.y = 0; }
    while (placed.some((q) => hit(p, q))) p.y++;
    placed.push(p);
  }
}

export class Dock {
  constructor(root, { onChange, factory, title }) {
    this.root = root; this.items = []; this.els = new Map(); this.onChange = onChange; this.factory = factory; this.title = title;
    this.ph = h('div', { class: 'ph', hidden: true }); root.append(this.ph);
    new ResizeObserver(() => this.layout()).observe(root);
  }
  get colW() { return (this.root.clientWidth - 16 - GAP * (COLS - 1)) / COLS; }
  setItems(items) {
    this.els.forEach((e) => e.el.remove()); this.els.clear(); this.items = items.map((i) => ({ ...i }));
    compact(this.items); this.items.forEach((it) => this.mount(it)); this.layout(); this.changed(false);
  }
  add(it) { this.items.push({ ...it, y: 1e3 }); compact(this.items, null); this.mount(this.items.at(-1)); this.layout(); this.changed(); this.els.get(it.id).el.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); }
  remove(id) { const e = this.els.get(id); e?.inst?.destroy?.(); e?.el.remove(); this.els.delete(id); this.items = this.items.filter((i) => i.id !== id); compact(this.items); this.layout(); this.changed(); }
  changed(save = true) { if (save) this.onChange?.(this.items); }
  mount(it) {
    const body = h('div', { class: 'panel-body' });
    const tools = h('div', { class: 'panel-tools' });
    const titleEl = h('h2', { text: this.title(it) });
    const head = h('div', { class: 'panel-head', tabindex: 0, role: 'group', 'aria-label': `Painel ${this.title(it)}. Setas movem, Shift e setas redimensionam.` },
      titleEl, tools,
      h('button', { class: 'btn sm', title: 'Maximizar/restaurar', 'aria-label': 'Maximizar', onclick: () => this.toggleMax(it.id) }, '⤢'),
      h('button', { class: 'btn sm danger', title: 'Fechar painel', 'aria-label': 'Fechar painel', onclick: () => this.remove(it.id) }, '✕'));
    const rz = h('div', { class: 'rz', title: 'Redimensionar' });
    const el = h('section', { class: 'panel', 'data-id': it.id }, head, body, rz);
    this.root.append(el);
    const entry = { el, body, tools, titleEl };
    this.els.set(it.id, entry);
    entry.inst = this.factory(it, { body, tools, setTitle: (t) => (titleEl.textContent = t), save: () => this.changed() });
    this.drag(it, el, head, 'move'); this.drag(it, el, rz, 'size');
    head.addEventListener('dblclick', (e) => { if (e.target === head || e.target === titleEl) this.toggleMax(it.id); });
    head.addEventListener('keydown', (e) => {
      const d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key]; if (!d) return;
      e.preventDefault();
      if (e.shiftKey) { it.w += d[0]; it.h += d[1] * 2; } else { it.x += d[0]; it.y += d[1]; }
      compact(this.items, it.id); this.layout(); this.changed();
    });
  }
  toggleMax(id) {
    const it = this.items.find((i) => i.id === id);
    if (it._prev) { Object.assign(it, it._prev); delete it._prev; } else { it._prev = { x: it.x, y: it.y, w: it.w, h: it.h }; Object.assign(it, { x: 0, y: 0, w: COLS, h: Math.max(it.h, 16) }); }
    compact(this.items, id); this.layout(); this.changed();
  }
  drag(it, el, handle, mode) {
    handle.addEventListener('pointerdown', (e) => {
      if (e.button !== 0 || e.target.closest('button,select,input,label') || innerWidth <= 820) return;
      e.preventDefault(); handle.setPointerCapture(e.pointerId);
      const sx = e.clientX, sy = e.clientY, o = { x: it.x, y: it.y, w: it.w, h: it.h };
      el.classList.add(mode === 'move' ? 'dragging' : 'resizing'); this.ph.hidden = false;
      const move = (ev) => {
        const cw = this.colW + GAP, rh = ROW + GAP, dx = Math.round((ev.clientX - sx) / cw), dy = Math.round((ev.clientY - sy) / rh);
        const tgt = mode === 'move' ? { x: o.x + dx, y: o.y + dy } : { w: o.w + dx, h: o.h + dy };
        const before = JSON.stringify([it.x, it.y, it.w, it.h]); Object.assign(it, tgt); compact(this.items, it.id);
        if (JSON.stringify([it.x, it.y, it.w, it.h]) !== before) this.layout(true);
        // elemento acompanha o ponteiro
        const r = this.rect(it); this.ph.style.cssText = `left:${r.l}px;top:${r.t}px;width:${r.w}px;height:${r.h}px`;
        if (mode === 'move') { el.style.left = `${r.l + ev.clientX - sx - dx * cw}px`; el.style.top = `${r.t + ev.clientY - sy - dy * rh}px`; }
        else { el.style.width = `${Math.max(180, (o.w * this.colW + (o.w - 1) * GAP) + ev.clientX - sx)}px`; el.style.height = `${Math.max(120, (o.h * ROW + (o.h - 1) * GAP) + ev.clientY - sy)}px`; }
      };
      const up = () => { handle.removeEventListener('pointermove', move); handle.removeEventListener('pointerup', up); handle.removeEventListener('pointercancel', up);
        el.classList.remove('dragging', 'resizing'); this.ph.hidden = true; this.layout(); this.changed(); };
      handle.addEventListener('pointermove', move); handle.addEventListener('pointerup', up); handle.addEventListener('pointercancel', up);
    });
  }
  rect(it) { const cw = this.colW; return { l: 8 + it.x * (cw + GAP), t: 8 + it.y * (ROW + GAP), w: it.w * cw + (it.w - 1) * GAP, h: it.h * ROW + (it.h - 1) * GAP }; }
  layout(skipMoving = false) {
    let maxY = 0;
    for (const it of this.items) {
      const e = this.els.get(it.id); if (!e) continue;
      const r = this.rect(it); const live = skipMoving && (e.el.classList.contains('dragging') || e.el.classList.contains('resizing'));
      if (!live) Object.assign(e.el.style, { left: `${r.l}px`, top: `${r.t}px`, width: `${r.w}px`, height: `${r.h}px` });
      maxY = Math.max(maxY, r.t + r.h);
      if (innerWidth <= 820) e.el.style.height = `${Math.max(it.h * 22, 240)}px`;
    }
    this.root.style.minHeight = innerWidth > 820 ? `${maxY + 16}px` : '';
    this.els.forEach((e) => e.inst?.resize?.());
  }
}
