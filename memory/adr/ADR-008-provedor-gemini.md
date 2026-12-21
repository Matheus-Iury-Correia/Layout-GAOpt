# ADR-008 — Provedor Gemini para agentes de desenvolvimento

Status: **aceito**. Este ADR substitui somente a decisão de provedor da D-009 do ADR-007; o ADR-007 permanece aceito em todas as demais decisões.

## Contexto

A conta atual não disponibiliza `gemini-2.5-flash` (resposta 404). A chamada de geração de conteúdo com `gemini-flash-latest` respondeu com sucesso. O provedor precisa permanecer configurável e isolado do runtime da PCB.

## Decisões

| ID | Decisão |
|---|---|
| D-001 | Usar `langchain-google-genai` e `ChatGoogleGenerativeAI` para chamadas de modelo dos agentes de desenvolvimento. |
| D-002 | Ler a credencial local em tempo de execução pela variável `GOOGLE_API_KEY`; aceitar `GEMINI_API_KEY` como alternativa. A chave não pode ser versionada, impressa em logs, saídas de testes ou atas. O `.env` permanece ignorado pelo Git e é texto local, não um cofre criptográfico. |
| D-003 | Configurar o modelo por `GEMINI_MODEL`, com padrão `gemini-flash-latest`. O nome do modelo não deve ficar fixo no código. |
| D-004 | Adicionar `langchain-google-genai` ao extra opcional de desenvolvimento na tarefa seguinte. `langchain-anthropic` não é dependência deste projeto. |
| D-005 | As demais decisões do ADR-007 permanecem inalteradas: LangGraph, integração com `ai-memory`, separação das memórias semântica/episódica/procedural, checkpoints SQLite locais em `.agent_state/`, limite total de 3500 tokens de memória e regras de atribuição de eventos. |
| D-006 | Não incluir chamadas de IA no produto PCB nem alterar o motor, `RESULT_COMPAT` ou as regras de memória e captura. |

## Evidência de validação

Na validação da API fornecida para esta decisão, a listagem de modelos indicou que `gemini-2.5-flash` não está disponível para a conta atual; a chamada `generateContent` com `gemini-flash-latest` respondeu `OK`. A evidência não inclui nem requer a chave, que não foi registrada.

## Consequências

- O provedor escolhido fica restrito ao tooling de desenvolvimento e pode ser trocado por novo ADR.
- A referência a `langchain-anthropic` na lista de candidatos da D-010 do ADR-007 deixa de se aplicar a este projeto; os demais itens daquela decisão continuam válidos.
- A integração de dependências acontece em extra opcional, sem alterar a instalação mínima do produto.
