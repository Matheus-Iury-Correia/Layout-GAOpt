# Registro de decisões e experimentos (fonte única; ADR-006)

**Antes de propor ou rodar um experimento:** `python tools/registro.py buscar <termo>` e
`python tools/registro.py checar <variante>`. **Ao concluir qualquer mudança ou experimento:** acrescente uma linha
aqui (status ADOTADA / DESCARTADA / EM TESTE / PENDENTE) e, se foi decisão de projeto, um ADR. Descartado não volta
sem fato novo (coluna "Só reabrir se").

## Restrições do projeto (não renegociar)
| ID | Decisão | Motivo | Só reabrir se |
|---|---|---|---|
| R-01 | Grade do roteador fixa em 0,25 mm | Faz parte da simulação; pedido do autor | o autor pedir |
| R-02 | Sem reescrita em C/C++; Python + numpy/scipy | Retrabalho enorme; ganhos vieram de algoritmo/vetorização | gargalo provado que Python não resolve |
| R-03 | Tudo local/offline no produto; IA só no desenvolvimento | Escopo (ADR-001) | — |
| R-04 | Fenolite só como processo externo; nenhuma função dele copiada | Pedido do autor; licença/escopo | — |
| R-05 | Larguras: potência 1,0 mm, demais 0,3 mm; GND só stub de 0,3 mm até o plano | Pedido do autor | — |
| R-06 | Netlist nunca muda (`netlist_hash`) e peças travadas não se movem | ADR-003 | — |

## Experimentos (meia ponte, 400 roteamentos; HV = hipervolume 2D normalizado)
| ID | O que | Resultado | Status | Só reabrir se |
|---|---|---|---|---|
| E-01 | Pontuação penalizada para roteamento incompleto (`mode=penalized`) | HV ≈ igual; diversidade +22 % | **ADOTADA** (mantém diversidade) | — |
| E-02 | Ilhas + reinício por estagnação + sigma adaptativo | HV +3,5 %, área −4 %, diversidade +23 % (p=0,11) | **ADOTADA** | — |
| E-03 | Resgate (afastar peças até rotear): `rescue_k` | 417/417 resgatados, mas placas grandes; HV sem ganho | **DESCARTADA como padrão** (código fica, desligado) | métrica de eficiência nova ou passo < 3 % |
| E-04 | Nichos (qualidade-diversidade) sozinhos | diversidade +11 %, HV sem ganho; com sementes não somou | **DESCARTADA como padrão** (`qd_frac=0`) | descritor de nicho mais discriminante (cobertura hoje 3–5 células) |
| E-05 | Sementes guiadas pela netlist (`seed_mode=mixed`) | HV +4,8 %, p=0,039 vs E-02 | **ADOTADA** | — |
| E-06 | Compactação local em 30 % dos filhos | HV ≈ F, área −2,6 %, diversidade +19 % | superada por E-07 | — |
| E-07 | Compactação local em 70 % dos filhos (`compact_frac=0.7`) | HV +7,6 %, área −7,7 % vs E-05, ambos p=0,015; diversidade mantida | **ADOTADA** | — |
| E-09 | Pilhas de camadas na meia ponte (2C, 2C+plano, 4C), `tools/camadas.py` | áreas equivalentes (mediana 251 / 232 / 232 mm²); INNER2 leva 33–39 % do comprimento em 4C mas não é necessária | **ACHADO** (informa o plano de camadas) | placa com ≥ 25 peças ou mais sementes |
| E-10 | Pilhas na ponte completa (1 semente, 400 roteamentos) | 2C 5191 · 2C+plano 1836 · 4C 1100 mm² | **ACHADO** (indicativo: 1 semente) | bateria com ≥ 3 sementes (P-04) |
| E-08 | Seleção por Deb (feasível-primeiro) como base | referência histórica | superada por E-01 | — |

## Bugs e lições (não repetir)
| ID | Lição |
|---|---|
| L-01 | Layout ilegal (reparo sem espaço) era contado como factível; o DRC independente pegou. Teste: `test_every_archived_feasible_solution_passes_drc`. Sempre conferir a melhor solução no DRC. |
| L-02 | Cache de avaliação precisa incluir modo/α/β/orçamento na chave (já inclui). |
| L-03 | Processos em segundo plano morrem quando a sessão encerra: rodar baterias em blocos de ≤ 10 min no primeiro plano e usar o cache de execuções (`tools/expcache.py`). |
| L-04 | O gargalo da ponte de 35 componentes era o `legalize` (80 % do tempo), não o roteador. Medir com cProfile antes de otimizar. Vetorização conferida bit a bit contra a referência. |
| L-05 | `legalize` e avaliação paralela mudam só desempenho: não aumentam `RESULT_COMPAT`; mudar operadores/sementes/roteador aumenta. |
| L-06 | Fenolite: `plan_id` está em `result.plan_id` do JSON; placas com plano interno exigem `--allow-lossy`; as placas de exemplo dele têm 1 peça móvel (não servem para medir ganho do GA). |

| L-07 | Resultados variavam entre processos porque a ordem de um `set` de strings (parceiros de rede) dependia de `PYTHONHASHSEED`. Agora ordenado; `RESULT_COMPAT=3`; teste `test_reproducible_across_processes`. Resultados antigos do cache são amostras válidas, não reproduzíveis bit a bit. |
| L-08 | Router com camadas configuráveis (`Rules.layers`, `ground_plane`): com o padrão a saída é idêntica à anterior (conferido em 6 layouts com PYTHONHASHSEED fixo). |

## Pendente
| ID | Item |
|---|---|
| P-01 | Rip-up real no roteador (hoje só reordenação no último passo do resgate) |
| P-02 | Busca por novidade como objetivo de seleção |
| P-03 | ~~Slide de evolução do circuito~~ — **adiado pelo autor** (fora da PoC; retomar no desenvolvimento completo) |
| P-04 | Bateria na ponte completa com ≥ 3 sementes (hoje só um teste de tempo e uma semente por pilha) |
| P-05 | Etapa R do roteamento (negociação de congestionamento, limpeza, busca na ordem) — `docs/PLANO_ROTEAMENTO_E_CAMADAS.md` |
| P-06 | Menor pilha de camadas por solução / compactação de camadas / camadas como objetivo |
| P-07 | Pré-triagem por roteabilidade (congestionamento) em vez de só área × HPWL |
| P-08 | Sementes analíticas e posicionamento nas duas faces (ver `docs/PESQUISA_SIMILARES.md`) |
