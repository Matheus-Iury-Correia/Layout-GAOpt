# ADR-010 — Registro episódico padronizado via POST /hook/batch

Status: **aceito** pelo humano (sessão de 2026-12-21).

## Contexto

O ADR-007 (D-004) manda guardar os eventos episódicos no ai-memory pelo endpoint público `POST /hook/batch`. O ADR-009 (D-007) deixou esse registro sem automação, porque o formato do payload não estava documentado localmente. Nesta data o formato foi verificado contra o servidor 3.7.5 em execução (ver a ata de T-019), e um evento real foi gravado.

## Formato verificado

- Corpo: uma **lista JSON**. Cada item é `{"url": "...", "body": "..."}`.
- `url`: `<servidor>/hook?event=<evento>&agent=<agente>&session_id=<sessão>&workspace=<ws>&project=<projeto>`.
  - Sem `session_id` na URL o item é descartado (`dropped_invalid`, log: "hook batch item has no session id").
  - Sem `workspace` e `project` na URL o evento cai no projeto `scratch`, não no do repositório.
- `body`: string com o JSON do evento. Para o evento `stop`, o servidor lê `hook_event_name`.
- Resposta por item: `outcome` = `stored` quando gravado. Qualquer outro valor não é gravação.
- Autenticação: `Authorization: Bearer <token>`. O token fica em `<data_dir>/auth-token`. Sem ele, 401.

## Decisões

| ID | Decisão |
|---|---|
| D-001 | Cada tarefa concluída (PASS ou escalonada) gera um evento episódico com `python tools/memoria.py episodio T-xxx`. É o passo 6 do fluxo do AGENTS.md, junto com `gravar`. |
| D-002 | A sessão é `task-T-xxx` e o agente é `other` (D-008 do ADR-007). O evento é `stop`, com `hook_event_name: Stop`. |
| D-003 | O evento leva id, título, objetivo, resultado (linha `Resultado` da ata) e o commit mais recente da tarefa. A ata inteira não entra no evento. |
| D-004 | O token é lido de `<data_dir>/auth-token`. Nunca é impresso, nunca vai para arquivo do repositório nem para a fila local. |
| D-005 | Segredos são recusados antes do envio, na ata e no evento. |
| D-006 | Sem servidor, o item vai para a fila local; `reenviar` envia para o endereço atual do servidor. |
| D-007 | Esta decisão **substitui o D-007 do ADR-009**. O ADR-009 não é editado. |

## Consequências

- O registro episódico passa a ser gravado sem depender de hooks nativos de um agente específico.
- Uma observação de sessão não aparece na busca de páginas (`memory_query` retorna páginas). Ela aparece na contagem do briefing e do `status`.
- Gravar o mesmo `episodio` duas vezes cria duas observações. Rode uma vez por tarefa.
- A sessão `scratch` recebeu, em 2026-12-21, uma observação de teste enviada sem roteamento. Não foi removida: `purge-project` é irreversível e depende de confirmação humana.

## Referências

- `tools/memoria.py episodio` e `tests/test_memoria.py` (servidor HTTP de mentira).
- `docs/MEMORIA.md`, seção de formato do batch.
- ADR-007 (D-004, D-008), ADR-009 (D-007, substituído aqui).
