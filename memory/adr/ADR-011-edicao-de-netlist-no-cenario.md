# ADR-011 — Edição de netlist no cenário (camada `app/`) e biblioteca de componentes

## Contexto
O AGENTS.md diz "a netlist nunca muda" para o **motor**. O usuário precisa adicionar/remover componentes, religar pinos e posicionar peças antes da otimização.

## Decisão
- O **engine** continua sem alterar netlist durante a otimização (hash testado).
- A edição é do **cenário**: `app/netlist.py::apply_netlist` aplica `remove/add/connect/lock/unlock/place` à placa de entrada, antes de o engine rodar, e devolve relatório com `hash_before/hash_after`. Redes de 1 pino (não plano) são descartadas com aviso.
- `symbols` (símbolo no esquemático) é só apresentação: não entra no hash nem em `is_empty`.
- Footprints disponíveis = biblioteca SMT (`engine/library.py`, dimensões **nominais a confirmar**) ∪ footprints da própria placa (a placa vence). PTH fica fora até novo ADR.
- "Botão mágico" (`app/magic.py`) apenas **sugere** edições (simetria de canais gêmeos); nada é aplicado sem o usuário.

## Consequências
- Mudança de dimensões da biblioteca altera resultados: aumentar `RESULT_COMPAT`.
- Edições de cenário valem por execução; o relatório de hash prova o que mudou.
