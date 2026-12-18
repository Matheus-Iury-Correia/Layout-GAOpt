// Estado global com pub/sub. Tópicos: runs, run:<id>, active, visible, theme.
export class Emitter {
  constructor() { this.h = new Map(); }
  on(t, fn) { (this.h.get(t) || this.h.set(t, new Set()).get(t)).add(fn); return () => this.h.get(t)?.delete(fn); }
  emit(t, d) { this.h.get(t)?.forEach((fn) => { try { fn(d); } catch (e) { console.error(e); } }); }
}
const PALETTE = 8;
export const state = {
  bus: new Emitter(),
  runs: new Map(),      // id -> {s: summary, rows, front, info, initial, solutions:[meta], color, es}
  visible: new Set(),   // execuções exibidas nos gráficos
  active: null,         // execução "em foco" (layout, KPIs)
  schema: null, boards: [],
  history: null,
  nextColor: 0,
};
export const colorVar = (i) => `var(--c${i % PALETTE})`;
