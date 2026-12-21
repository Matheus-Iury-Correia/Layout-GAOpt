# Memória dos agentes de desenvolvimento

A memória de agentes é separada em três tipos. A IA fica restrita ao tooling de desenvolvimento; não é adicionada ao motor nem à interface do PCB.

| Tipo | Conteúdo | Fonte de verdade e persistência |
|---|---|---|
| **Semântica** | Decisões de arquitetura, schemas e padrões do projeto | Páginas Markdown OKF do servidor local `ai-memory`; decisões aprovadas também permanecem nos ADRs versionados |
| **Episódica** | Eventos, traces e resultados de execuções anteriores | Banco gerido pelo `ai-memory`, recebido pela API pública `POST /hook/batch`; nunca gravar diretamente no banco interno |
| **Procedural** | Regras de execução, ferramentas e fluxos de trabalho | Arquivos versionados, principalmente `AGENTS.md`, contratos `tasks/` e documentação; não são sobrescritos por episódios ou saídas de agentes |

## Gravação ao finalizar tarefa (ADR-009)

Todo agente, ao terminar uma tarefa (PASS ou escalonamento), grava a ata com `python tools/memoria.py gravar T-xxx`, depois do commit. A página vai para `tarefas/T-xxx.md` (tier semantic). Se o servidor estiver fora do ar, o item fica em `.agent_state/memoria_pendente.jsonl` e `python tools/memoria.py reenviar` o envia depois. Segredos são recusados antes do envio. Ver `tools/memoria.py status` para checar o servidor.

## Estado e captura

- O `ai-memory` mantém o armazenamento, a recuperação e a consolidação das memórias OKF.
- LangGraph usa SQLite local em `.agent_state/` para checkpoints de execução retomáveis. Esse estado é separado do banco do `ai-memory`.
- Um adaptador externo envia traces pelo endpoint documentado; IDs estáveis permitem retries idempotentes dentro da janela de deduplicação do servidor. A captura respeita sanitização/políticas do serviço e não se mistura com hooks nativos na mesma execução.
- Não inserir segredos nos traces. `.env` é ignorado pelo Git, mas é texto local, não armazenamento criptografado.

## Limite de contexto

O agente operário nunca recebe histórico bruto nem traces completos. O adaptador monta o bloco de memória com:

- um resumo consolidado;
- até **5** snippets relevantes;
- no máximo **3500 tokens no total**, contando resumo e snippets.

Se o conjunto exceder o teto, reduzir o resumo primeiro e preservar os snippets por ordem de relevância. O limite se aplica ao bloco de memória, não ao prompt inteiro. Traces capturados permanecem armazenados no `ai-memory`, sujeitos à sanitização e às políticas de captura do servidor.

Antes de conectar qualquer LLM, a captura, a separação dos três tipos e o limite de contexto precisam estar implementados e testados. Modelos do Freebuff só entram depois que existir uma CLI ou API invocável documentada.
