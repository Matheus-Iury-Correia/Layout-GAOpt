# Pesquisas dirigidas (física e fabricação)

**A pesquisa existe para o operário não precisar de contexto de conversa**: tudo que o implementador precisaria adivinhar (unidade, convenção, valor padrão, exemplo numérico) tem de sair daqui como decisão fechada ou caso de referência. Material que só existe no chat (capturas, pedidos do usuário) NÃO é substituído por pesquisa: vai para `docs/referencias/` e é citado no contrato em `artefatos`/`contexto_usuario` (ver `docs/ORQUESTRACAO.md`, "Como crio contratos").

Cada tarefa de pesquisa (T-031 a T-042) produz **um brief** `P-NN-tema.md` aqui. O brief é para ser *consumido por outros agentes*,
então tem formato fixo e curto (validado por `python tools/pesquisa_check.py <arquivo>`):

| Seção | Regra |
|---|---|
| `## Digest` | até 25 linhas, só fatos com número+unidade+fonte curta. **É o único trecho que circula** (ai-memory e prompts). |
| `## Parâmetros para o projeto` | tabela de 6 colunas: nome, valor placeholder, unidade, fonte, confiança (A norma/datasheet, B nota de fabricante, C estimativa), campo sugerido em `Rules`. |
| `## Decisões fechadas para o implementador` | até 12 linhas, uma decisão por linha, no imperativo ("Use 100 mil de grade"), cada uma com a confiança A/B/C. É o que o operário aplica sem reabrir a discussão. Se a pesquisa não consegue fechar algo, escreva "ABERTO: <pergunta>" e o orquestrador decide antes da implementação. |
| `## Casos de referência` | até 8 linhas `entrada → saída esperada` com números (ex.: "1 oz, 10 °C de subida, 2,4 A → largura ≈ 1 mm"); viram testes do operário. |
| `## Fontes` | no mínimo 3 URLs, cada uma com "usado para…". |
| `## Lacunas` | o que não foi confirmado. |

Total máximo: 160 linhas. Exemplo de formato: `P-00-exemplo.md`.

## Passagem de contexto (ai-memory)

1. O operário **lê** só os Digests de `memory_refs` (`python tools/memo.py P-01 P-03`, ou a recuperação do ai-memory; teto 5 trechos / 3500 tokens, ADR-007).
2. Ao terminar, cola o Digest (≤ 20 linhas) na ata e conclui pelo passo 6 do AGENTS.md (`tools/memoria.py gravar`/`episodio`, ADR-009/010). Numeração: brief P-NN = tarefa T-(30+NN), ex.: P-01 = T-031, P-11 = T-041, P-12 = T-042. Exceção: P-13 (convenções de esquemático) = T-061. Exceção: P-13 (convenções de esquemático) = T-061.
   **Sem acesso à web?** Pare e escale (ata `escalada`): é proibido preencher números de memória sem fonte.
3. Quem decide (síntese T-042, ADR T-043) lê Digests, nunca briefs completos nem históricos de chat.
4. Armadilhas e perguntas em aberto vão na ata; decisão de projeto vira ADR (não fica só na memória).

## Mapa das tarefas

| Grupo | Tarefas | Briefs |
|---|---|---|
| Infra de memória | T-030 | (recuperar Digests; `memoria.py digest`) |
| Física/elétrica | T-031 corrente, T-032 isolação, T-033 térmica, T-034 laço de potência/gate drive | P-01 a P-04 |
| Fabricação/montagem | T-035 DFA, T-036 vias, T-037 pads/máscara, T-038 trilhas, T-039 depanelização, T-040 contorno, T-041 capacidades | P-05 a P-11 |
| Decisão | T-042 síntese, T-043 ADR-012 + contratos de implementação T-050… | P-12 |

Paralelismo: T-031…T-040 são independentes (podem rodar em sessões separadas); T-041 espera T-036 e T-038; T-042 espera todas.
