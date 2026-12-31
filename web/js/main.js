import { $, h, toast } from './util.js';
import { state } from './store.js';
import { api } from './api.js';
import { Dock } from './dock.js';
import { loadAll, startRun } from './runs.js';
import { openTutorial, tourSeen } from './tutorial.js';
import setup from './panels/setup.js';
import kpis from './panels/kpis.js';
import runsP from './panels/runs.js';
import conv from './panels/convergence.js';
import pareto from './panels/pareto.js';
import layout from './panels/layout.js';
import logP from './panels/log.js';
import netlist from './panels/netlist.js';
import bom from './panels/bom.js';

const TYPES = { setup, kpis, runs: runsP, convergence: conv, pareto, layout, log: logP, netlist, bom };
const LS = 'pcbc.layout.v1', LST = 'pcbc.theme';
const store = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* indisponível */ } } };

const P = (id, type, x, y, w, hh, cfg = {}) => ({ id, type, x, y, w, h: hh, cfg });
const PRESETS = {
  'Início (simples)': () => [P('c1', 'setup', 0, 0, 4, 26), P('l1', 'layout', 4, 0, 8, 15), P('k1', 'kpis', 4, 15, 8, 5), P('v1', 'convergence', 4, 20, 4, 9), P('p1', 'pareto', 8, 20, 4, 9)],
  'Monitoramento': () => [P('c1', 'setup', 0, 0, 3, 24), P('k1', 'kpis', 3, 0, 5, 6), P('r1', 'runs', 8, 0, 4, 6), P('v1', 'convergence', 3, 6, 5, 11, { y: 'hv' }), P('p1', 'pareto', 8, 6, 4, 11), P('l1', 'layout', 0, 17, 6, 14), P('v2', 'convergence', 6, 17, 6, 14, { y: 'best_area' })],
  'Comparação de execuções': () => [P('c1', 'setup', 0, 0, 3, 24), P('r1', 'runs', 3, 0, 9, 6), P('v1', 'convergence', 3, 6, 3, 11, { y: 'hv' }), P('v2', 'convergence', 6, 6, 3, 11, { y: 'best_area' }), P('v3', 'convergence', 9, 6, 3, 11, { y: 'feas_frac' }), P('p1', 'pareto', 0, 17, 6, 12), P('p2', 'pareto', 6, 17, 6, 12, { x: 0, y: 2 })],
  'Foco no layout': () => [P('c1', 'setup', 0, 0, 3, 22), P('l1', 'layout', 3, 0, 9, 18), P('k1', 'kpis', 0, 16, 3, 8), P('v1', 'convergence', 3, 18, 4, 9), P('p1', 'pareto', 7, 18, 5, 9), P('r1', 'runs', 0, 24, 3, 7)],
  'Netlist e esquemático': () => [P('c1', 'setup', 0, 0, 3, 26), P('n1', 'netlist', 3, 0, 9, 14), P('l1', 'layout', 3, 14, 9, 17, { sol: 'draft' })],
  'BOM e circuitos': () => [P('c1', 'setup', 0, 0, 3, 26), P('b1', 'bom', 3, 0, 9, 14), P('l1', 'layout', 3, 14, 9, 17, { sol: 'draft' })],
  'Cenário e regras': () => [P('c1', 'setup', 0, 0, 5, 30), P('l1', 'layout', 5, 0, 7, 16), P('k1', 'kpis', 5, 16, 7, 6), P('v1', 'convergence', 5, 22, 4, 8), P('p1', 'pareto', 9, 22, 3, 8)],
  'Dois layouts lado a lado': () => [P('c1', 'setup', 0, 0, 3, 22), P('l1', 'layout', 3, 0, 5, 16, { sol: 'initial' }), P('l2', 'layout', 8, 0, 4, 16, { sol: 'best' }), P('v1', 'convergence', 0, 16, 6, 10), P('p1', 'pareto', 6, 16, 6, 10)],
};
let dock;
const uid = () => 'p' + Math.random().toString(36).slice(2, 7);

async function boot() {
  const theme = store.get(LST); if (theme) document.documentElement.dataset.theme = theme;
  $('#themeBtn').onclick = () => { const cur = document.documentElement.dataset.theme || (matchMedia('(prefers-color-scheme:dark)').matches ? 'dark' : 'light'); const nx = cur === 'dark' ? 'light' : 'dark'; document.documentElement.dataset.theme = nx; store.set(LST, nx); };
  [state.schema, state.boards] = await Promise.all([api.schema(), api.boards()]);
  dock = new Dock($('#grid'), {
    title: (it) => TYPES[it.type].label,
    factory: (it, ctx) => { const d = JSON.parse(JSON.stringify(TYPES[it.type].defaults)); it.cfg = { ...d, ...(it.cfg || {}) }; return TYPES[it.type].create(ctx.body, ctx, it.cfg); },
    onChange: (items) => { store.set(LS, JSON.stringify(items.map(({ id, type, x, y, w, h: hh, cfg }) => ({ id, type, x, y, w, h: hh, cfg })))); $('#layoutPreset').value = 'custom'; },
  });
  const sel = $('#layoutPreset'); sel.append(h('option', { value: 'custom' }, 'Personalizado'), ...Object.keys(PRESETS).map((k) => h('option', { value: k }, k)));
  sel.onchange = () => { if (sel.value !== 'custom') { dock.setItems(PRESETS[sel.value]()); store.set(LS, JSON.stringify(dock.items.map(({ id, type, x, y, w, h: hh, cfg }) => ({ id, type, x, y, w, h: hh, cfg })))); sel.value = sel.value; } };
  const list = $('#addList'); Object.entries(TYPES).forEach(([k, t]) => list.append(h('button', { onclick: () => { dock.add({ id: uid(), type: k, x: 0, y: 1e3, w: t.defaults.w, h: t.defaults.h, minW: t.minW, cfg: JSON.parse(JSON.stringify(t.defaults)) }); list.hidden = true; } }, '＋ ' + t.label)));
  $('#addBtn').onclick = (e) => { e.stopPropagation(); list.hidden = !list.hidden; }; document.addEventListener('click', () => (list.hidden = true));
  let saved = null; try { saved = JSON.parse(store.get(LS) || 'null'); } catch { /* ignora */ }
  saved = saved?.map((i) => (i.type === 'controls' ? { ...i, type: 'setup', cfg: {} } : i)) ?? null;
  if (saved?.length && saved.every((i) => TYPES[i.type])) { dock.setItems(saved.map((i) => ({ ...i, minW: TYPES[i.type].minW }))); sel.value = 'custom'; }
  else { dock.setItems(PRESETS['Início (simples)']().map((i) => ({ ...i, minW: TYPES[i.type].minW }))); sel.value = 'Início (simples)'; }
  const example = async () => { try { await startRun('halfbridge', { ...state.schema.presets.rapido, wrong: 0 }, 'Exemplo rápido', null); toast('Exemplo em execução: acompanhe a convergência e o layout.'); } catch (e) { toast('Erro: ' + e.message); } };
  $('#exampleBtn').onclick = example; $('#guideBtn').onclick = () => openTutorial({ onExample: example });
  await loadAll().catch((e) => toast('Falha ao carregar execuções: ' + e.message));
}
boot().then(() => { if (!tourSeen()) openTutorial({ onExample: () => document.getElementById('exampleBtn').click() }); }).catch((e) => { document.body.append(h('pre', { class: 'log' }, 'Erro ao iniciar: ' + e.message)); });
