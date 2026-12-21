// Sincroniza execuções com o backend (lista + SSE por execução em andamento).
import { state, colorVar } from './store.js';
import { api } from './api.js';
const FINAL = ['done', 'stopped', 'timeout', 'failed'];
export const isFinal = (s) => FINAL.includes(s);

function ensure(s) {
  let r = state.runs.get(s.id);
  if (!r) {
    r = { s, rows: [], front: [], info: null, initial: null, frames: [], solutions: [], color: colorVar(state.nextColor++), es: null, log: [] };
    state.runs.set(s.id, r);
    state.visible.add(s.id);
  } else r.s = s;
  return r;
}
export async function loadAll() {
  const [list] = await Promise.all([api.runs()]);
  list.forEach(ensure);
  for (const s of list) {
    const r = state.runs.get(s.id);
    if (isFinal(s.status)) await hydrate(r); else follow(r);
  }
  if (!state.active && list.length) state.active = list[list.length - 1].id;
  state.bus.emit('runs'); state.bus.emit('active');
}
export async function hydrate(r) {
  const d = await api.run(r.s.id);
  r.rows = d.rows || []; r.front = d.front || []; r.info = d.info; r.frames = d.frames || r.frames || []; r.s = { ...r.s, ...d };
  if (d.n_solutions) r.solutions = await api.solutions(r.s.id);
  state.bus.emit('run:' + r.s.id); state.bus.emit('runs');
}
export function follow(r) {
  if (r.es) return;
  const es = new EventSource(`/api/runs/${r.s.id}/events`);
  r.es = es;
  const upd = () => { state.bus.emit('run:' + r.s.id); state.bus.emit('runs'); };
  const log = (t) => { r.log.push(`[${new Date().toLocaleTimeString()}] ${t}`); if (r.log.length > 500) r.log.shift(); state.bus.emit('log:' + r.s.id); };
  es.addEventListener('snapshot', (e) => {
    const d = JSON.parse(e.data); Object.assign(r, { info: d.info, initial: d.initial, rows: d.rows, front: d.front, frames: d.frames || [] });
    r.s = { ...r.s, ...d.summary }; log(`conectado (${d.status})`); upd();
  });
  es.addEventListener('info', (e) => { r.info = JSON.parse(e.data); upd(); });
  es.addEventListener('initial', (e) => { r.initial = JSON.parse(e.data); upd(); });
  es.addEventListener('row', (e) => {
    const row = JSON.parse(e.data); r.rows.push(row);
    r.s = { ...r.s, evals: row.evals, t: row.t, hv: row.hv, best_area: row.best_area };
    log(`ger ${row.gen} · ${row.evals} aval · HV ${row.hv.toFixed(3)} · área ${row.best_area?.toFixed?.(1)} · factíveis ${(row.feas_frac * 100).toFixed(0)}%`);
    upd();
  });
  es.addEventListener('live', (e) => {      // melhor layout atual: a cada melhora o quadro novo chega aqui
    const f = JSON.parse(e.data); r.frames.push(f);
    for (const o of r.frames.slice(0, -3)) { o.tracks = []; o.vias = []; }    // só os 3 últimos guardam trilhas
    log(`melhor atual: ger ${f.gen} · área ${f.area} mm² · ${f.length} mm · ${f.n_vias} vias`); state.bus.emit('live:' + r.s.id); upd();
  });
  es.addEventListener('front', (e) => { r.front = JSON.parse(e.data); r.s = { ...r.s, n_front: r.front.length }; upd(); });
  es.addEventListener('status', (e) => { r.s = { ...r.s, status: JSON.parse(e.data) }; log(`estado: ${r.s.status}`); upd(); });
  es.addEventListener('end', async (e) => {
    es.close(); r.es = null; r.s = { ...r.s, ...JSON.parse(e.data) }; log(`fim: ${r.s.status}${r.s.error ? ' – ' + r.s.error : ''}`);
    await hydrate(r);
  });
  es.onerror = () => { if (es.readyState === 2) r.es = null; };
}
export async function startRun(board, params, label, scenario) {
  const s = await api.start(board, params, label, scenario);
  const r = ensure(s); follow(r);
  state.active = s.id; state.bus.emit('runs'); state.bus.emit('active');
  return r;
}
export function setActive(id) { state.active = id; state.bus.emit('active'); }
export function toggleVisible(id) { state.visible.has(id) ? state.visible.delete(id) : state.visible.add(id); state.bus.emit('visible'); }
export async function remove(id) {
  const d = await api.del(id);
  if (d.ok) { state.runs.delete(id); state.visible.delete(id); if (state.active === id) state.active = [...state.runs.keys()].pop() ?? null; state.bus.emit('runs'); state.bus.emit('active'); }
  return d.ok;
}
