# ADR-009 — Gravação obrigatória no ai-memory ao finalizar cada tarefa

Status: **aceito** pelo humano (sessão de 2026-12-21, pedido explícito de que a gravação seja comum a todos os agentes).

## Contexto

O ADR-007 define o ai-memory como memória de longo prazo, mas nada obrigava um agente a gravar o que fez. Na prática, o resultado de uma tarefa ficava só na ata e no chat, e o próximo agente não o encontrava pela memória. A sessão de 2026-12-21 gravou o estado do projeto à mão; esta decisão faz isso virar rotina.

## Decisões

| ID | Decisão |
|---|---|
| D-001 | Ao finalizar uma tarefa, PASS ou escalonamento, o agente grava a ata no ai-memory com `python tools/memoria.py gravar T-xxx`. É passo obrigatório do fluxo do AGENTS.md (passo 6). |
| D-002 | A página é `tarefas/T-xxx.md`, tier `semantic`, kind `fact`, contendo o objetivo do contrato, o commit mais recente com o id, e o conteúdo da ata. Regravar o mesmo T-xxx sobrescreve a página. |
| D-003 | Só a ferramenta grava. Nenhum agente chama o `ai-memory` diretamente para isso. |
| D-004 | Segredos são recusados antes do envio (chave de API, token, senha com valor, `MINHA_CHAVE_API=`). Nada é enviado nem enfileirado nesse caso. |
| D-005 | Se o servidor estiver indisponível, o payload vai para a fila local `.agent_state/memoria_pendente.jsonl`. O agente informa `PENDENTE` na resposta final, e `python tools/memoria.py reenviar` esvazia a fila depois. A indisponibilidade não bloqueia o merge. |
| D-006 | Projeto padrão derivado do remoto git (`owner-repo`, minúsculas); workspace `default`. Sobrescrevíveis por `--project` e `--workspace`. |
| D-007 | O registro episódico continua não automatizado: o formato de `POST /hook/batch` não está documentado localmente. Esta decisão não o substitui. |

## Consequências

- Toda tarefa concluída deixa uma página recuperável por `ai-memory search` e pelo briefing do projeto.
- A ata continua sendo a fonte no repositório; a página do ai-memory é um resumo com ponteiros, não uma cópia de código.
- Quem falhar em gravar deixa `PENDENTE` visível na resposta; a fila evita perda quando o servidor cai.
- Não altera nenhum ADR anterior; complementa o ADR-007 (D-004 e D-005) e o ADR-006 (registro de decisões).

## Referências

- `tools/memoria.py` — ferramenta de gravação, fila e status.
- `tests/test_memoria.py` — testes com binário falso.
- `AGENTS.md` — passos 5a, 5b e 6 do fluxo.
