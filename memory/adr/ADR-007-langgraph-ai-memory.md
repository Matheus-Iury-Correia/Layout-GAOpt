# ADR-007 — Orquestração de agentes de desenvolvimento com LangGraph e ai-memory

Status: **aceito** pelo humano.

## Contexto

O motor e a interface da PCB continuam sem chamadas de IA, conforme D-001 do ADR-001. A camada de agentes é tooling local de desenvolvimento, não parte do produto.

O usuário quer orquestrar agentes hierarquicamente com LangGraph, usar o formato OKF do `ai-memory`, persistir estados e trabalhos entre sessões e evitar que traces extensos explodam o contexto. A chave da API Claude fica local em `.env`, sob o nome `MINHA_CHAVE_API`.

## Decisões

| ID | Decisão |
|---|---|
| D-001 | Usar `akitaonrails/ai-memory` como servidor externo de memória. Páginas semânticas são Markdown OKF; leitura/escrita deliberada usa MCP sobre HTTP. O binário Rust é instalado separadamente, não é dependência Python do PCB. |
| D-002 | Usar LangGraph para a hierarquia e o fluxo de execução dos agentes de desenvolvimento, isolados do motor e da interface do PCB. |
| D-003 | Separar três tipos de memória: semântica para decisões, schemas e padrões do projeto; episódica para eventos/traces e resultados de runs; procedural para regras e fluxos de execução versionados no repositório. |
| D-004 | Guardar memória semântica em páginas OKF do `ai-memory`. Guardar eventos episódicos no banco gerido pelo `ai-memory`, usando a API pública `POST /hook/batch`; o adaptador não acessa nem grava diretamente no banco interno. Usar IDs estáveis de ingestão para retries idempotentes dentro da janela de deduplicação do servidor, respeitando a sanitização e a política de captura. |
| D-005 | A memória procedural tem como fonte de verdade `AGENTS.md`, contratos `tasks/` e documentação versionada. Conteúdo episódico ou saídas de LLM não sobrescrevem essas regras automaticamente. |
| D-006 | Os checkpoints retomáveis do LangGraph ficam em SQLite local sob `.agent_state/`, separado do banco do servidor `ai-memory`. Não confundir checkpoint transacional com memória semântica/episódica. |
| D-007 | Nunca injetar histórico bruto ou traces completos no prompt de um agente operário. Injetar somente resumo consolidado e até 5 snippets relevantes, com limite rígido de 3500 tokens para o bloco total de memória. Se exceder, reduzir o resumo antes de descartar snippets, mantendo a ordem de relevância. |
| D-008 | Um orquestrador que capture eventos externos usa `POST /hook/batch` e um único produtor por execução, evitando duplicação com hooks nativos. Chamadas diretas à API Claude usam o agente genérico `other` e a extensão `langgraph`, não são rotuladas como a CLI Claude Code; relações lógicas entre workers ficam no adaptador. |
| D-009 | Chamar Claude pela API oficial via `langchain-anthropic`. Ler a chave de `MINHA_CHAVE_API` em `.env`; nunca registrar, imprimir, testar com valor real ou versionar a chave. `.env` deve permanecer ignorado. O arquivo é texto local, não um cofre criptográfico. |
| D-010 | Manter LangChain/LangGraph e adaptadores em extra opcional de desenvolvimento, separado do runtime do PCB. Adicionar ou instalar essas dependências somente depois de implementar e testar captura, separação de memória e limite de contexto. Avaliar `langchain`, `langgraph`, `langchain-anthropic`, `langchain-mcp-adapters`, `langgraph-checkpoint-sqlite` e `python-dotenv`; não declarar `langchain-community` ou `pydantic` diretamente sem uso direto demonstrado. |
| D-011 | Não inventar integração com modelos do Freebuff com base apenas nos nomes apresentados. Um adaptador exige documentação de CLI/API invocável; nomes de modelos Freebuff não são presumidos como IDs da API Anthropic. |
| D-012 | Nenhuma dessas decisões altera resultados do GA; não mudar `engine/__init__.py` nem `RESULT_COMPAT`. |

## Consequências

- A busca semântica usa MCP e páginas OKF; eventos de sessão são persistidos pelo endpoint público do servidor e podem ser consolidados em memória recuperável.
- O bloco de memória injetado é limitado a 3500 tokens e até 5 snippets; traces capturados permanecem no `ai-memory`, sujeitos à sanitização e às políticas do servidor, e não são copiados para prompts dos operários.
- O setup de `ai-memory` e dos harnesses é separado da instalação Python do PCB. Usuários do produto não precisam instalar tooling de agentes.
- Windows nativo é experimental no `ai-memory`; quando os agentes rodam em WSL2, instalar e configurar o servidor no mesmo ambiente.
- A integração Freebuff fica pendente até haver uma interface invocável documentada.

## Referências

- `docs/MEMORIA.md` — classificação, persistência e limites de contexto.
- Documentação oficial de `ai-memory`: `docs/programmatic-memory.md` e `docs/external-lifecycle.md`.
