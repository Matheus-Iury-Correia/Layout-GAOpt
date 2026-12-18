import { h, raf } from '../util.js';
import { state } from '../store.js';

export default {
  label: 'Registro', defaults: { w: 6, h: 6 }, minW: 3,
  create(host) {
    const pre = h('div', { class: 'log', 'aria-live': 'off' }); host.append(pre); let un = null, cur = null;
    const draw = raf(() => { const r = state.runs.get(state.active); pre.textContent = r ? r.log.join('\n') || '(sem eventos nesta sessão)' : 'Sem execução ativa.'; host.scrollTop = host.scrollHeight; });
    const bind = () => { un?.(); cur = state.active; un = cur ? state.bus.on('log:' + cur, draw) : null; draw(); };
    const off = [state.bus.on('active', bind)]; bind();
    return { destroy() { un?.(); off.forEach((f) => f()); pre.remove(); }, resize() {} };
  },
};
