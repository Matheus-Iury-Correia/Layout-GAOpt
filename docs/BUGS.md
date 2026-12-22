# Registro de bugs e casos de regressão

Cada bug aponta o **caso** (`tests/cases/*.json` ou teste) que o reproduz. Falhas novas da bateria/fuzz são gravadas com o estado
completo em `tests/cases/falhas/` (mover o JSON para `tests/cases/` o transforma em caso permanente).

| ID | Onde | Sintoma | Causa | Estado | Caso/teste |
|----|------|---------|-------|--------|------------|
| BUG-001 | tools/cases.py | invariante "rede com 1 pino" acusava placas sem edição | `chain20` sintética já tem a rede VIN com 1 pino | corrigido (compara com a base) | fuzz `--no-ga` |
| BUG-002 | web/netlist.js | texto "null" nos cabeçalhos | `replaceChildren(null)` cria nó de texto | corrigido (`filter(Boolean)`) | Playwright (`/tmp/pw.py` → ver docs/INTERFACE.md) |
| BUG-003 | web/netlist.js | rótulos de rede dos pinos esquerdos cortados no esquemático | caixas começavam em x=10 | corrigido (margem 90) | idem |
| BUG-004 | web/netlist.js | pinos de U1 passam da largura da tabela | `nowrap` herdado | corrigido | idem |
| BUG-005 | engine/ga.py | `max_seconds` não contava a população inicial (inversor: 60 s → 115 s) | `t_start` depois da avaliação inicial | corrigido | `test_hard_stop_counts_initial_population` |
| BUG-006 | engine/ga.py | avaliação da população inicial não é interrompível (≈1 min no inversor) | `evaluate_many` sem checagem de tempo | **aberto**, mitigado (terminate após 20 s do Parar; watchdog max_seconds+120) | — |
| BUG-007 | engine/router.py, drc.py | via sobre pad da mesma rede (62–86 % das vias) | DRC só olhava redes diferentes | corrigido (R-10) | `tests/test_dfm.py` |
| BUG-008 | app/magic.py | sugestão não idempotente: depois de aplicar, o espelho era "candidato" e sugeria espelhar de volta | candidatos = tudo que não existia na base | corrigido (existência do espelho com rede interna por forma/grau, e grupo inteiro) | `test_group_with_internal_net_mirrored_and_idempotent` |
| BUG-009 | app/magic.py | R9 (GHQ–NOVA) "já existia" por casar com RG2 | rede interna aceitava qualquer rede local de mesmo grau, peça a peça | corrigido (casamento por grupo com ligação consistente da rede interna) | idem |
| BUG-010 | app/magic.py | inversor sem gêmeos (QHA/QLA/QHB… = 6 > limite 5) | limite de tamanho do grupo gêmeo | corrigido (limite 8) | `test_inverter_phase_and_half_targets` |
| BUG-011 | web/netlist.js | caixas de sugestão voltavam a "marcadas" ao passar o mouse | re-render recriava o estado | corrigido (estado `suggOn` fora do render) | revisão + Playwright |
| BUG-H1 | router 45° | trilha diagonal 0,168 < 0,200 mm | quadrado por célula não cobria a faixa | corrigido | `tests/test_diag.py` |
| BUG-H2 | ga.py | placement ignorava folga de classe/HV | `component_gap` escalar | corrigido (`gapm`) | fuzz de `test_diag.py` |
| BUG-H3 | app | `NaN` no JSON quebrava o navegador | `best_area` sem solução | corrigido (`clean()`) | `test_infeasible_scenario…` |

## BUG-006 / BUG-012 — execução longa sem resultado (corrigidos)
- Sintoma: inversor 45° (600 avaliações, 900 s) terminava como "falhou — vigia de tempo" e o painel Layout mostrava só o inicial.
- Causas: relógio de `max_seconds` começava depois do ponto de referência (~66 s) e da população inicial (100–150 s); resultados só no `final`; vigia matava o processo sem salvar nada.
- Correção: relógio desde o início, população inicial interrompível, quadros ao vivo por SSE, parada suave antes do kill, solução parcial (drc=-1) quando o processo morre, cache em disco do ponto de referência.
- Pendente: teste automático do salvamento parcial; execução de 150 s ainda gasta ~125 s até a 1ª geração (inversor, 2 núcleos).
