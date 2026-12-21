# Pesquisas dirigidas (física e fabricação)

Cada tarefa de pesquisa (T-031 a T-042) produz **um brief** `P-NN-tema.md` aqui. O brief é para ser *consumido por outros agentes*,
então tem formato fixo e curto (validado por `python tools/pesquisa_check.py <arquivo>`):

| Seção | Regra |
|---|---|
| `## Digest` | até 25 linhas, só fatos com número+unidade+fonte curta. **É o único trecho que circula** (ai-memory e prompts). |
| `## Parâmetros para o projeto` | tabela de 6 colunas: nome, valor placeholder, unidade, fonte, confiança (A norma/datasheet, B nota de fabricante, C estimativa), campo sugerido em `Rules`. |
| `## Fontes` | no mínimo 3 URLs, cada uma com "usado para…". |
| `## Lacunas` | o que não foi confirmado. |

Total máximo: 160 linhas. Exemplo de formato: `P-00-exemplo.md`.

## Passagem de contexto (ai-memory)

1. O operário **lê** só os Digests de `memory_refs` (`python tools/memo.py P-01 P-03`, ou a recuperação do ai-memory; teto 5 trechos / 3500 tokens, ADR-007).
2. Ao terminar, **publica** o Digest como página OKF `pesquisa/P-NN` (tags: tema, tarefa) e escreve a ata (≤ 25 linhas).
3. Quem decide (síntese T-042, ADR T-043) lê Digests, nunca briefs completos nem históricos de chat.
4. Armadilhas e perguntas em aberto vão na ata; decisão de projeto vira ADR (não fica só na memória).

## Mapa das tarefas

| Grupo | Tarefas | Briefs |
|---|---|---|
| Infra de memória | T-030 | (publicar/recuperar Digests) |
| Física/elétrica | T-031 corrente, T-032 isolação, T-033 térmica, T-034 laço de potência/gate drive | P-01 a P-04 |
| Fabricação/montagem | T-035 DFA, T-036 vias, T-037 pads/máscara, T-038 trilhas, T-039 depanelização, T-040 contorno, T-041 capacidades | P-05 a P-11 |
| Decisão | T-042 síntese, T-043 ADR-009 + contratos de implementação T-044… | P-12 |

Paralelismo: T-031…T-040 são independentes (podem rodar em sessões separadas); T-041 espera T-036 e T-038; T-042 espera todas.
