# AGENTS.md — regras para qualquer agente neste repositório

Leia este arquivo inteiro antes de agir. Ele vale para todos os agentes e modelos (Arquiteto, Executor, Revisor, etc.).

## O projeto em 5 linhas

Ferramenta **local, em Python**, que reduz a **área total de uma PCB** reposicionando componentes SMD (só no top, rotação em múltiplos de 90°) e refazendo o roteamento das trilhas, usando um **algoritmo genético**. IA existe **apenas no processo de desenvolvimento**, nunca dentro do produto. O resultado serve de indicativo para o engenheiro refazer o roteamento oficial no Altium. **O objetivo principal é entender a convergência do GA**, não entregar uma placa perfeita.

## Antes de começar qualquer tarefa

1. Leia `memory/adr/` (ADR-001, ADR-002, ADR-003) e `memory/GLOSSARIO.md`.
2. Leia **o seu contrato**: `tasks/T-xxx.yaml`. Ele define o seu escopo, e nada além dele.
3. **Não leia o repositório inteiro.** Leia só o que o contrato referencia (`memory_refs`, `files_allowed` e o que esses arquivos importam). Contexto pequeno é requisito, não preferência.

## Regras invioláveis

- Edite **somente** os arquivos de `files_allowed`. Nunca toque em `forbidden`. Se precisar mexer fora do escopo, **pare** e escreva um pedido de escalonamento (veja `docs/PAPEIS_AGENTES.md`).
- **Unidades:** coordenadas e dimensões são **inteiros em nanômetros (nm)**. Nunca armazene `float` de coordenada. Floats só em cálculo intermediário, convertidos com `round()`.
- **Rotação:** somente 0, 90, 180, 270 (anti-horário). **Lado:** somente TOP nesta fase.
- **Determinismo:** toda aleatoriedade vem de um gerador passado por argumento (`random.Random(seed)` ou `numpy.random.Generator`). **Proibido** `random.random()` global, `np.random.seed()` e similares.
- **A netlist nunca muda.** Nenhuma função do motor cria, remove ou altera nets nem as conexões pad↔net. Existe teste para isso (`netlist_hash`).
- **Sem dependências novas** sem registrar em ADR. O ambiente pode estar sem internet; use o que `pyproject.toml` já lista.
- **Sem dados reais de projetos ou clientes.** Só placas sintéticas ou de tutoriais públicos. O Freebuff pode analisar prompts para anúncios, então nada confidencial em chat.
- Type hints em tudo que for público. Comentários em português, identificadores em inglês.
- **Não "melhore" o que não foi pedido.** Sem refatorações fora do contrato, sem renomear, sem reformatar arquivos alheios.

## Memória de decisões (ADR-006) — evita refazer o que já foi decidido

- **Antes de propor ou rodar um experimento:** `python tools/registro.py buscar <termo>` e `checar <variante>`.
  Item DESCARTADO em `memory/DECISOES.md` só volta com o "fato novo" da última coluna.
- **Experimentos** passam por `tools/ablation.py`: ele usa o cache (`experiments/cache/`, chave = placa + configuração
  completa + `RESULT_COMPAT`) e registra em `experiments/registro.jsonl`. Mudou operador, semente, roteador ou regra?
  Aumente `RESULT_COMPAT` em `engine/__init__.py`. Mudança só de desempenho exige teste de equivalência e não aumenta.
- **Ao terminar:** escreva na SUA ata uma linha `- Decisão: <ID> | <decisão> | <evidência>` (status + evidência); **não edite `memory/DECISOES.md`** — `python tools/decisao.py consolidar` (sem LLM; roda no `tools/atualizar.py`) copia para lá. Decisão de projeto → ADR novo.
- Baterias longas: blocos de ≤ 10 min no primeiro plano (processos em segundo plano morrem com a sessão).

## Memória dos agentes de desenvolvimento

- **Semântica:** decisões, schemas e padrões ficam em páginas OKF do `ai-memory`.
- **Episódica:** traces e resultados de runs ficam no banco do `ai-memory`, enviados pela API pública; nunca acessar o banco interno diretamente.
- **Procedural:** regras e fluxos de execução versionados em `AGENTS.md`, `tasks/` e documentação são a fonte de verdade; episódios não os sobrescrevem.
- Não incluir histórico bruto ou traces completos no prompt do agente operário. Injetar apenas resumo consolidado e até 5 snippets relevantes, com teto rígido de 3500 tokens para o bloco de memória; reduzir o resumo antes de descartar snippets.
- Checkpoints retomáveis do LangGraph ficam em SQLite local dentro de `.agent_state/`, separados do banco do `ai-memory`.
- **Gravação obrigatória (ADR-009):** ao finalizar uma tarefa, PASS ou escalonamento, grave a ata com `python tools/memoria.py gravar T-xxx`. Só essa ferramenta grava: nunca chame o `ai-memory` à mão para isso, e nunca grave segredo, `.env` ou traces brutos. Se a ferramenta imprimir `PENDENTE`, a página ficou na fila local (`.agent_state/memoria_pendente.jsonl`, que **não é versionada**): informe isso na resposta final e rode `python tools/memoria.py reenviar` quando o servidor voltar. A prova do registro é o marcador versionado `memory/memoria/T-xxx.json` (escrito só quando o servidor confirma; **faça commit dele**). O checklist vem das atas, não da fila: `python tools/memoria.py pendentes` lista toda ata sem marcador válido (ata editada depois de gravada volta ao checklist), e o `verify` e o `atualizar` avisam. Tarefas antigas já conferidas no servidor: `python tools/memoria.py marcar T-xxx`. Use mensagens de commit começando por `T-xxx:` (a página aponta o commit por esse prefixo).
- Estas regras se aplicam somente ao tooling de desenvolvimento; IA não entra no motor nem na interface do produto PCB.

## Fluxo de uma tarefa

```
1. git checkout develop && git checkout -b agent/T-xxx
2. python tools/breaker.py start T-xxx
3. Escreva/rode os testes de aceitação primeiro, depois implemente.
4. python tools/verify.py --task T-xxx
5a. FAIL -> python tools/breaker.py record T-xxx --status fail
        - imprimiu "RETRY"     -> corrija e volte ao passo 4
        - imprimiu "ESCALATE"  -> escreva a ata com "Resultado: escalada", rode o passo 6 e PARE. Siga "Escalonamento" abaixo.
5b. PASS -> python tools/breaker.py record T-xxx --status pass
        - escreva memory/atas/T-xxx.md (template em memory/atas/README.md)
        - git add -A && git commit -m "T-xxx: <resumo curto>"
6. python tools/memoria.py gravar T-xxx     (obrigatório em PASS e em escalonamento; depois do commit)
   python tools/memoria.py episodio T-xxx   (obrigatório na mesma situação; registra o evento episódico, ADR-010)
7. NÃO faça merge em main. Merge em develop só pelo portão (docs/COMO_INICIAR_NO_FREEBUFF.md, seção 6).
```

## O que devolver ao terminar (resposta curta)

- `git diff --stat` e o resultado de `verify` (as últimas linhas bastam);
- status da gravação no ai-memory: `gravado`, `PENDENTE` (fila local) ou `não aplicável` (só se a tarefa não chegou ao passo 6);
- uma nota de **no máximo 3 linhas**: o que foi feito, o que ficou de fora, qualquer dúvida;
- **não** cole arquivos inteiros na resposta e **não** recapitule os passos.

## Escalonamento

Pare e peça ajuda quando: o `breaker` imprimir `ESCALATE`; o contrato for ambíguo ou contraditório; for preciso tocar arquivo fora de `files_allowed`; ou você perceber que está tentando a mesma correção pela terceira vez. Ao escalar, entregue: o contrato, as últimas ~40 linhas do erro (`.agent_state/last_failure.txt`), `git diff --stat` e **3 linhas** do que já foi tentado. A ata com `Resultado: escalada` e a gravação no ai-memory (passo 6) também fazem parte da entrega. Nada além disso.

## Quando estiver em dúvida

Prefira **perguntar/escalar** a inventar uma interface. Interfaces públicas (assinaturas em `signatures`, formato do JSON, campos do modelo) só mudam por ADR.
