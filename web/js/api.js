const j = async (r) => { const d = await r.json().catch(() => ({})); if (!r.ok) throw new Error(d.error || r.statusText); return d; };
export const api = {
  boards: () => fetch('/api/boards').then(j),
  schema: () => fetch('/api/schema').then(j),
  history: () => fetch('/api/history').then(j),
  runs: () => fetch('/api/runs').then(j),
  run: (id) => fetch(`/api/runs/${id}`).then(j),
  solutions: (id) => fetch(`/api/runs/${id}/solutions`).then(j),
  solution: (id, i) => fetch(`/api/runs/${id}/solutions/${i}`).then(j),
  initial: (id) => fetch(`/api/runs/${id}/initial`).then(j),
  boardInitial: (b) => fetch(`/api/boards/${encodeURIComponent(b)}/initial`).then(j),
  boardSetup: (b) => fetch(`/api/boards/${encodeURIComponent(b)}/setup`).then(j),
  start: (board, params, label, scenario) => fetch('/api/runs', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ board, params, label, scenario }) }).then(j),
  stop: (id) => fetch(`/api/runs/${id}/stop`, { method: 'POST' }).then(j),
  del: (id) => fetch(`/api/runs/${id}`, { method: 'DELETE' }).then(j),
  upload: (name, buf) => fetch(`/api/boards/upload?name=${encodeURIComponent(name)}`, { method: 'POST', body: buf }).then(j),
};
