# Orquestração e economia de tokens

## Papel do Claude daqui em diante
Orquestrador: escreve/ajusta contratos `tasks/`, revisa atas e diffs (`git diff --stat`, `tools/verify.py`), decide escalonamentos e mantém
ADRs/`memory/DECISOES.md`. **Não** implementa tarefas padrão nem faz pesquisa longa: delega a operários com contrato estreito.
Implementa diretamente só o que for `critical` ou transversal (integração entre camadas, bugs de produção reprodutíveis).

## Diagnóstico do consumo (sessão de 15–21/dez)
Estimativa por inspeção do transcript (sem contador exato de tokens):
- **Maior custo é o contexto repetido**: cada turno reenvia prompt de sistema + ~35 ferramentas/skills (≈ 25–30 KB por anexo, ~20 anexos no trecho pós-compactação). Sessões longas pagam isso a cada chamada.
- **Segundo maior**: saídas de ferramentas grandes (suíte completa, logs de GA, `sed` de arquivos de 100+ linhas, JSON de runs) e leituras de arquivos inteiros para mexer em 5 linhas.
- **Terceiro**: retrabalho por falta de memória entre compactações (re-ler `AGENTS.md`, DECISOES, refazer investigação, ex.: `reference_point` investigado 2×) e esperas com `sleep` + polling.
- Compactação ocorreu por acúmulo de saídas longas; o resumo é caro de reler.

## Regras de economia (valem para mim e para os operários)
1. **Uma sessão, uma tarefa**; contexto inicial = contrato + `memory/INDEX.md` + Digests pedidos. Nada de ler o repositório.
2. Saídas limitadas: `| tail -20`, `-q`, `--stat`, `grep -n` com contexto curto, `sed -n a,bp` em faixas; testes alvo (`-k`) e a suíte completa só no fim, uma vez, em segundo plano com log.
3. Pesquisa só por briefs P-NN (formato fixo); circula o Digest, não a página.
4. Comandos que esperam (GA, servidor): iniciar em segundo plano, verificar o log uma vez, não fazer polling em laço.
5. Ao concluir: ata ≤ 25 linhas + linha em `DECISOES.md`; a próxima sessão recupera por `tools/memo.py`/ai-memory em vez de reler histórico.
6. Cache de desempenho local (`.cache/refpoint/`): evita recomputar o ponto de referência do HV (~66 s no inversor).
7. Usar modelos baratos para `simple`/pesquisa (ver `docs/PAPEIS_AGENTES.md`); o forte só em `critical`, síntese e revisão.

## Como crio contratos (checklist do orquestrador; revisado em 26/dez)
Princípio: **o operário não vê esta conversa**. Se o contrato depende de algo que só existe aqui, falha silenciosa garantida. Dois canais cobrem lacunas diferentes:
- **Conhecimento do mundo** (convenções, números, normas, práticas): vira tarefa de **pesquisa** antes da implementação. O brief P-NN termina com `## Decisões fechadas para o implementador` (o que aplicar sem reabrir) e `## Casos de referência` (entrada → saída esperada, vira teste); `pesquisa_check` exige as duas seções. Pesquisa nova obrigatória sempre que o contrato precisa de uma unidade, convenção ou valor padrão que eu "sei" mas não está em arquivo.
- **Intenção e material do usuário** (pedidos, capturas, preferências): pesquisa NÃO substitui. Entra por *intake*: (1) arquivo versionado em `docs/referencias/`; (2) contrato com `contexto_usuario` (citação curta e datada do pedido) e `artefatos` (arquivos a abrir); (3) o teste `test_contract_context_is_in_repo` falha se o artefato não existe ou se o contrato cita captura/referência do Altium sem listar `artefatos`.
Checklist antes de publicar um contrato:
1. Para cada item do `spec`, quais arquivos ele toca (inclusive chamadores de função cuja assinatura muda)? Todos em `files_allowed`.
2. Unidades, origem de coordenadas, convenções de pino/nome e valores padrão estão no contrato ou num brief citado em `memory_refs`? Se não, criar pesquisa ou fechar a decisão no `spec`.
3. Há exemplo numérico (entrada → saída) para cada regra? Senão o operário inventa.
4. O que o operário não deve decidir está dito ("ABERTO" vira pergunta ao orquestrador, não palpite).
5. Gate da aceitação roda no ambiente do operário? (ex.: `python -m ruff` sem módulo falha; indicar o binário alternativo).
6. Tudo que o contrato cita existe no repositório (o teste confere os `artefatos`).
7. Dependências declaradas (`depends_on`) e arquivos disjuntos entre tarefas independentes.

## Fluxo de pesquisa → implementação
`T-031…T-041` (pesquisa, paralelas) → `T-042` síntese (tabela de regras candidatas) → `T-043` ADR-012 + contratos `T-050…` → execução por operários → eu reviso `verify` + ata.

## Atualizar-se rápido
`python tools/atualizar.py` (fetch + commits novos + estado de cada tarefa pela ata + escalonamentos + últimas decisões, ~60 linhas).
Depois ler só `memory/INDEX.md` e as atas novas. Skill pessoal equivalente: `atualize-se-do-projeto` (proposta ao usuário).

## Pontos críticos dos contratos (revisão por simulação de operário)
1. Base de escopo: `verify` compara com a branch local `develop`; se estiver velha, acusa dezenas de arquivos "fora do escopo". Sempre `git fetch && git checkout -B agent/T-xxx origin/develop` (ou `verify --base origin/develop`).
2. Colisão de IDs (T-/ADR-) entre agentes em paralelo: reservar faixas (pesquisa T-030..T-049) e conferir `ls tasks memory/adr` antes de criar.
3. Pesquisa exige web: operário sem busca deve escalar, nunca preencher números de memória.
4. O `verify` roda a suíte completa em tarefas de pesquisa: usar `--quick` (nenhum código muda).
5. Orçamento de tokens de pesquisa subiu para 60000 (8 páginas + tabela); síntese e ADR (critical) seguem 30000, lendo só Digests.
6. Aceitação de pesquisa só checa formato; qualidade depende do Revisor (amostrar 3 números contra a fonte).

## Achados da tarefa-teste T-044 (eu como operário)
1. `files_allowed` precisa incluir o próprio `tasks/T-xxx.yaml` e as saídas geradas (ex.: `experiments/*.json`), senão o escopo reprova.
2. Tarefas independentes (`depends_on` sem relação) **não podem compartilhar arquivo**: `tests/test_tools_smoke.py` reprova. Se tocar em arquivo de outra tarefa, declare `depends_on`.
3. `memory/DECISOES.md` é arquivo compartilhado: **o operário não o edita** (quebra escopo e disjunção). Ele escreve na ata `- Decisão: <ID> | <decisão> | <evidência>`; `tools/decisao.py consolidar` (script, sem LLM, também chamado por `tools/atualizar.py`) copia para a tabela. Custo de tokens do orquestrador: zero.
4. Tarefa que gera contratos reserva a faixa de IDs (T-050+) para não colidir com outras.
5. `python -m ruff check .` exige ruff instalado no ambiente do operário; sem ele o gate falha por ambiente, não por código.
6. Base do escopo: `--base origin/develop` (develop local desatualizado reprova por escopo).

## Achados da tarefa-teste T-031 (pesquisa; eu como operário sem o contexto do orquestrador)
1. Os contratos de pesquisa tinham texto residual: nome de arquivo genérico (`P-01-tema.md` ≠ `files_allowed`), instrução antiga de gravar no ai-memory por MCP (conflitava com `tools/memoria.py`) e `memo.py` apontando para briefs que não estavam em `memory_refs`. Corrigido em T-032..T-042 (gerar contratos por script e conferir por `grep` no fim; um `replace` com placeholder que não casa falha em silêncio).
2. Faltava dizer: criar a branch a partir de `origin/develop`, `breaker start`, o gate certo para pesquisa (`verify --quick --base origin/develop`) e a linha `- Decisão:` da ata. Agora está em cada contrato.
3. A coluna "campo sugerido" convida a inventar campos de `Rules`; o contrato manda marcar `(novo)` quando o campo não existe em `engine/rules.py`.
4. Fontes web trazem fórmulas como imagem: o operário precisa recalcular e marcar `derivado`; o brief P-01 faz isso e declara a lacuna (norma paga não lida). O Revisor deve amostrar os números "derivado" com calculadora externa.
5. `tools/memoria.py gravar` sem `ai-memory` instalado só guarda na fila local (PENDENTE): aceitável, mas o operário deve citar isso na resposta final.
6. Ainda aberto: nenhum gate checa a linha `- Decisão:` nem que cada número do Digest tem unidade/fonte (só a tabela é validada).

## Achados da tarefa-teste T-061 (pesquisa de esquemático)
1. Material que só existe na conversa (captura do Altium) não chega ao operário: foi versionada em `docs/referencias/` e citada nos contratos T-062 e T-064. Regra: tudo que o contrato cita precisa estar no repositório.
2. A documentação do fornecedor não trazia as cores: o operário recorreu à amostra de pixels da captura (confiança B/C) e declarou a lacuna. Contratos devem prever "fonte alternativa aceita" e a confiança correspondente.
3. Inferência misturada com fato: eu tinha escrito "30 = 300 mil" onde a fonte não informa a unidade. O Revisor deve procurar afirmações com "=" no Digest que não estejam na fonte.
4. `verify` imprime `[skip] lint` e `>>> AVISO` do ai-memory sem reprovar: visível, mas é preciso ler a saída; a ata registra o aviso.
5. Gravação no ai-memory ficou PENDENTE (sem binário e sem token neste ambiente): entra no checklist (`memoria.py pendentes`).


### Achados do teste T-062 (orquestrador como operário)
- `files_allowed` omitia `app/scenario.py` e `web/js/panels/netlist.js`, que o próprio texto da tarefa exigia mudar (repassar `values/mpn`, trocar o renderizador). Um operário sem contexto teria parado no `verify` sem saber se escalava. Regra: ao escrever o contrato, percorrer cada item do `spec` e listar todo arquivo que ele toca (inclusive o chamador de uma função cuja assinatura muda).
- Faltava a unidade da geometria dos símbolos e a convenção de pinos de amp-op e capacitor polarizado; o operário teve de decidir sozinho (registrado na ata). Contratos de dados devem fixar unidade, origem e convenções.
- O gate `python -m ruff check .` falha em ambiente sem o módulo ruff mesmo com código limpo; o operário precisa saber que isso não é defeito dele (rodar o binário).

### Achados do teste T-063 (orquestrador como operário)
- Contrato exigia "captura do inversor" para o revisor, mas não permitia o PNG em `files_allowed` (lacuna repetida da T-062: artefato de saída não listado). Regra nova no checklist: toda saída citada em `acceptance_notes` (captura, relatório) entra em `files_allowed`.
- Faltavam regras de classificação (o que é porta de alimentação, o que fazer com pino sem rede) e o tratamento de `lock` sem posição inicial; um operário sem contexto teria inventado. Teriam ido para uma pesquisa curta (P-14, "regras de decisão do esquemático") com decisões fechadas e casos de referência.
- A invariante testável (reconstruir a conectividade do desenho) foi o que deu autonomia: contratos de geração devem sempre trazer um verificador independente do gerador.

### Achados do teste T-064 (orquestrador como operário)
- O contrato citava `web/css/*.css`, pasta inexistente: verifique caminhos com `ls` antes de listá-los em `files_allowed`. Também faltavam os arquivos de servidor necessários para entregar o que a UI consome (geometria com desenho, gêmeos) e as capturas de aceitação.
- "Mostrar sugestões no desenho" não dizia como; sem pesquisa/decisão fechada o operário escolhe (aqui: regerar a geometria com as sugestões aplicadas). Contratos de UI devem trazer o comportamento esperado em frases testáveis.
- Testes de UI ganham muito com dois ajustes: ignorar o tour inicial via `localStorage` e esperar o redesenho com debounce antes de interagir (veja `tests/test_ui_schematic.py`).
- Bug anterior descoberto de passagem (painel de netlist não recarregava ao trocar de placa): testes de interface de ponta a ponta acham falhas que testes de API não acham.

## Achados ao criar T-069/T-070 (BOM por gathering)
- Pedido ambíguo em quatro pontos (fonte da conectividade, definição de gathering, formato, regra de match) mais o casamento de refs genéricas com designators da empresa: resolvido com duas rodadas de AskUserQuestion antes de escrever os contratos; as respostas estão em `contexto_usuario`.
- Uma BOM não traz conectividade; por isso a importação só confere circuitos existentes (decisão do usuário). Criar circuito novo a partir de BOM + netlist fica como tarefa futura.
- T-060 passou a depender de T-069 e T-070 (arquivos compartilhados: app/server.py, web/js/main.js, web/index.html).
