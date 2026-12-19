// Guia rápido em janela: 6 passos, navegação por teclado, "não mostrar de novo", atalho para rodar um exemplo.
import { h } from './util.js';

const STEPS = [
  { t: '1 · Escolha a placa', b: 'No painel “Cenário e setup”, campo Placa: comece pela Meia-ponte (10 peças, roda em segundos). Para a sua, clique em “Importar .kicad_pcb” (do Altium, exporte via Fenolite).', hint: 'Peças travadas no projeto nunca se movem; a netlist nunca muda.' },
  { t: '2 · Confira as regras', b: 'Aba “Regras de projeto”: largura, folga, via, tensão de cada classe de rede, regras por par e IPC-2221. Os valores vêm da placa; só mexa se precisar. 🔒 = fixo (grade 0,25 mm, camadas).', hint: 'Avisos em amarelo/vermelho aparecem no rodapé do painel antes de rodar.' },
  { t: '3 · Escolha preset e tempo', b: 'Rodapé do painel: Preset “Recomendado” para valer, “Rápido” para testar. Na aba “Algoritmo e roteador” ficam todos os parâmetros, incluindo “Trilhas a 45°” e a “Parada forçada” (no máximo 1 h).', hint: 'Mais avaliações = resultado melhor e mais lento.' },
  { t: '4 · Inicie e acompanhe', b: '▶ Iniciar. Em “Convergência”, o hipervolume sobe quando o conjunto de soluções melhora; “Fronteira de Pareto” mostra cada layout (área × comprimento × vias); “Resumo” mostra tempo e progresso. ■ Parar guarda o que já foi achado.', hint: 'Várias execuções ficam sobrepostas nos gráficos para comparar.' },
  { t: '5 · Inspecione as soluções', b: 'Clique num ponto do Pareto: o layout abre no painel “Layout”. Troque a solução no seletor, compare com “Inicial (antes)”, ligue/desligue camadas, destaque uma rede, use a roda do mouse para zoom.', hint: 'Menor área nem sempre é a melhor: veja também comprimento e vias.' },
  { t: '6 · Exporte e confira', b: 'No painel “Layout”, botão Exportar: JSON (qualquer placa) ou .kicad_pcb (placas importadas). Abra no KiCad/Altium e rode o DRC oficial antes de usar: o DRC da ferramenta é próprio e ainda não foi validado contra o seu fluxo.', hint: 'Dica: arraste painéis pelo título, redimensione pelo canto, “＋ Painel” adiciona mais gráficos.' },
];

export function openTutorial({ onExample } = {}) {
  let i = 0;
  const prev = document.activeElement;
  const dots = h('div', { class: 'tour-dots', 'aria-hidden': 'true' });
  const title = h('h2', { id: 'tourTitle' }); const text = h('p'); const hint = h('p', { class: 'muted tour-hint' });
  const back = h('button', { class: 'btn', onclick: () => go(i - 1) }, '← Voltar');
  const next = h('button', { class: 'btn primary', onclick: () => (i === STEPS.length - 1 ? close() : go(i + 1)) });
  const ex = h('button', { class: 'btn', hidden: true, onclick: () => { close(); onExample?.(); } }, '▶ Rodar exemplo rápido agora');
  const never = h('input', { type: 'checkbox', id: 'tourNever' });
  const box = h('div', { class: 'tour-box', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': 'tourTitle' },
    h('div', { class: 'tour-head' }, h('strong', { text: 'Guia rápido' }), h('button', { class: 'btn sm', 'aria-label': 'Fechar', onclick: () => close() }, '✕')),
    dots, title, text, hint, h('div', { class: 'row', style: { marginTop: '12px' } }, back, next, ex),
    h('label', { class: 'muted', style: { fontSize: '12px', display: 'flex', gap: '6px', marginTop: '10px' } }, never, 'Não mostrar ao abrir'));
  const veil = h('div', { class: 'tour-veil', onclick: (e) => e.target === veil && close() }, box);
  function go(n) {
    i = Math.max(0, Math.min(STEPS.length - 1, n)); const s = STEPS[i];
    title.textContent = s.t; text.textContent = s.b; hint.textContent = s.hint;
    back.disabled = i === 0; next.textContent = i === STEPS.length - 1 ? 'Concluir' : 'Próximo →'; ex.hidden = i !== STEPS.length - 1;
    dots.replaceChildren(...STEPS.map((_, k) => h('i', { class: k === i ? 'on' : '' })));
  }
  function key(e) { if (e.key === 'Escape') close(); else if (e.key === 'ArrowRight') go(i + 1); else if (e.key === 'ArrowLeft') go(i - 1); }
  function close() {
    document.removeEventListener('keydown', key); veil.remove();
    try { if (never.checked) localStorage.setItem('pcbc.tour.done', '1'); } catch { /* sem storage */ }
    prev?.focus?.();
  }
  document.addEventListener('keydown', key); document.body.append(veil); go(0); next.focus();
}
export const tourSeen = () => { try { return localStorage.getItem('pcbc.tour.done') === '1'; } catch { return false; } };
