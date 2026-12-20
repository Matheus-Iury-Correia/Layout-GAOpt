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
| BUG-H1 | router 45° | trilha diagonal 0,168 < 0,200 mm | quadrado por célula não cobria a faixa | corrigido | `tests/test_diag.py` |
| BUG-H2 | ga.py | placement ignorava folga de classe/HV | `component_gap` escalar | corrigido (`gapm`) | fuzz de `test_diag.py` |
| BUG-H3 | app | `NaN` no JSON quebrava o navegador | `best_area` sem solução | corrigido (`clean()`) | `test_infeasible_scenario…` |
