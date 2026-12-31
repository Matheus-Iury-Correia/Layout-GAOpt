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

| E-11 | Rip-up + negociação de congestionamento (`ripup=40`) em layouts compactados, 40 meia ponte | guloso completa 25/40, `retries=2` 39/40, rip-up 40/40; DRC 0 | **ADOTADO** | ver E-12 |
| E-12 | `K_J+ripup` vs J (meia ponte, 6 sementes, 400 rot.) | HV 0,514→0,539 (p=0,066), área 232→226, factíveis 92→100 %. Ponte completa (1 sem.): factíveis 12,5→100 %, área 1100→973 mm², +50 % tempo/avaliação | **ADOTADO** (config padrão do GA passa a incluir `ripup=40`) | confirmar com ≥ 3 sementes (P-04) |
| E-13 | Polimento (`polish=1/2`, refaz cada rede com as demais fixas) | sem ganho de HV (0,541 vs 0,539) nem de comprimento relevante; custa 2× tempo | **DESCARTADO** como padrão (continua disponível) | só reavaliar com roteador que mude a ordem das redes |

| E-14 | Pré-triagem com 3º objetivo RUDY (`prescreen="rudy"`) + oversample 3 (MIT: roteabilidade além de HPWL) | meia ponte 6 sem.: HV 0,534 (M) / 0,542 (N) vs 0,539 (K), p ≥ 0,53, diversidade 3,64 com RUDY. Ponte completa 2 sem.: área 925/890 (M) vs 1005/890 (K), HV 0,241/0,266 vs 0,244/0,290. Correlação de Spearman RUDY×dificuldade ≈ 0,3 (área tem sinal oposto) | **INCONCLUSIVO**, fica como opção desligada | repetir com ≥ 3 sementes na ponte completa (P-04) |
| E-15 | Sementes analíticas (posicionamento quadrático + espalhamento por postos + rotação por pads; `analytic_frac=0.4`) | sementes sozinhas: ponte completa área mediana 1324 vs 1803 mm², HPWL 783 vs 991, 100 % legais, 83 ms/semente. No GA: meia ponte HV 0,535 vs 0,539 (p 0,71); ponte completa 2 sem.: área 989/902 (P), 947/947 (Q = P+RUDY) vs 1005/890 (K), HV médio 0,248 (P), 0,274 (Q) vs 0,267 (K) | **INCONCLUSIVO** no GA (sementes melhores, ganho final dentro do ruído de ±50 mm²), fica como opção | testar com orçamento maior e ≥ 3 sementes; sementes boas podem ser perdidas pelo operador de mutação |
| E-16 | Camadas como variável de decisão | **REJEITADO pelo autor**: o número de camadas é varredura paramétrica fora do otimizador (`tools/camadas.py`) | não implementar |

| E-17 | R4 limpeza geométrica (`engine/cleanup.py`: fundir colineares, podar pontas, remover vias sem troca de camada) em 8 layouts apertados completos | só funde segmentos (trilhas 410→403 e 2260→2238); comprimento e vias não mudam; DRC 0 | **RESULTADO NEGATIVO** (o roteador não deixa cobre morto); mantida como utilitário seguro | — |
| E-18 | R4 polimento com custo de via × 3/6 e aceitação por dominância de Pareto (`polish_via`) | layouts apertados: meia ponte comprimento −0,1 a −0,5 %, vias 0 a −1 %; ponte completa −2,7 % comprimento, −2 % vias; arquivo real do GA: 0 % (meia ponte, 5 soluções) e −1,0 % comprimento (ponte completa, 2 soluções); DRC 0 | **DESCARTADO** como padrão; `refine()` fica como passo final opcional | ganho real está na ordem das redes (R2) e na camada preferida (R3), não na limpeza |
| E-19 | Custo de via na passada principal (4/8/16/32), 10 layouts meia ponte e 6 da ponte completa | é um botão de compromisso: meia ponte comprimento 1055→1201 mm e vias 210→179. Na ponte completa, via mais cara perde conexões (completos 5/6 → 3/6) | **INFORMATIVO**: não é ganho grátis; candidato a parâmetro da varredura paramétrica | decidir junto com R3 |

| E-20 | R3 direção preferida por camada (`prefdir=("H","V","H")`, `wrong`=1/2/4) no roteador, layouts apertados (10 meia ponte, 8 ponte completa) | ponte completa: guloso abertos 34→14–23, rip-up 3→0–1, mas comprimento +25–50 % e vias +65–90 %; meia ponte: vias +33–63 %, comprimento ≈ igual | **COMPROMISSO** roteabilidade × vias | decidir no GA (E-21) |
| E-21 | R3 no GA: K vs `R_K+dir1` vs `S_K+dir2` | meia ponte 6 sem.: HV 0,539 / 0,533 / 0,540, áreas 226/228/229 (sem efeito). Ponte completa, 4 sem. (K vs dir1): área 1005, 890, 889, 863 (média 912) vs 923, 851, 958, 942 (média 919); HV médio 0,277 vs 0,286. `dir2` (2 sem.) pior: 1054/920 | **SEM GANHO** (as 2 primeiras sementes sugeriam −6 %, desapareceu com 4) | opção desligada. Lição L-11 |
| L-12 | Benchmark de rip-up com layouts filtrados por "rip-up completa" é viciado por construção (8/8 trivial). Filtrar só pela condição de partida (ordem natural falha). |
| L-11 | Comparações com 1–2 sementes na ponte completa enganam: variação entre sementes ≈ ±60 mm² (7 %). Só tirar conclusão com ≥ 4 sementes ou testes pareados. | | |

| E-22 | Features por rede × ordem (10 layouts ponte completa, 40 ordens aleatórias + 26 heurísticas cada) | dificuldade ~ folga entre pads (ρ −0,40), potência (+0,24), pinos (+0,20); HPWL ≈ 0; posição individual ρ < 0,15. Heurística "difícil primeiro" (`min_gap+`, `pins−`, `power−`, score) 3,4–3,7 abertos vs 5,5 aleatório | **ACHADO** | `docs/ORDEM_DAS_REDES.md` |
| E-23 | Busca de ordem em layouts onde rip-up(40) falha (6, ponte completa) | rip-up 200/600: 0/6. Guiada+rip-up(8 rot.): 4/6 em 12,7 s. Aleatória+rip-up: 3/6 em 17,5 s | **ADOTADO** como etapa 2 do resgate (`search_order`, `order_k`) | — |
| E-24 | `order_k` no GA | com rip-up: idêntico à base (nada a resgatar). Sem rip-up, ponte completa: factíveis 4–8 % → 29–33 %, tempo ~3×. Meia ponte sem rip-up: HV 0,499 vs 0,514 (pior, gasta orçamento) | **OPÇÃO** (cenário de estresse), desligada | — |
| E-25 | `order_seeds=0.5` (sementes com ordem heurística) | meia ponte: diversidade +31 %, HV −4 % (p 0,88 contra). Ponte completa 4 sem.: HV 0,306 vs 0,277 (p 0,10), área 899 vs 912 | **INCONCLUSIVO** (promissor na ponte completa) | repetir com ≥ 6 sementes |

| E-26 | **Bateria completa** (`tools/bateria.py`, relatório `experiments/bateria_completa.md`): ponte completa 450 aval. × 5 sementes; meia ponte 800 aval. × 8 sementes; 130 execuções, 117 min, 0 paradas forçadas, DRC 0 em todas | Rip-up (K vs W): ponte completa HV 0,313 vs 0,259, área 898 vs 1016 mm², factíveis 95 vs 11 %, 5/5 sementes melhores; meia ponte sem diferença (0,553 vs 0,551). RUDY, sementes analíticas e sementes com ordem: nenhum efeito significativo na ponte completa (HV −0,017, −0,010, +0,013). Meia ponte: F_RAO 0,576 vs 0,553 (8/8 sementes, p Holm 0,07), efeito principal das sementes analíticas t = +2,2; **não replica** na ponte completa (F_RAO 0,299 vs 0,313) | **RIP-UP CONFIRMADO; RUDY/analíticas/ordem sem ganho robusto** | ≥ 15 sementes na ponte completa (potência) |
| E-27 | Baseline busca aleatória + compactação (`random_search`) vs GA (mesmas avaliações, mesmo roteador) | Ponte completa: GA HV 0,313 vs 0,292 (4/5 sementes), mas o baseline acha **áreas menores** (média 846 vs 898 mm², 4/5 sementes) e mais diversidade (8,0 vs 5,4), com 72 % factíveis e **3,2× o tempo** por avaliação. Meia ponte: GA 0,553 vs 0,536 (5/8), áreas iguais (223 vs 222) | **ACHADO IMPORTANTE**: o ganho do GA sobre busca aleatória + compactação é pequeno em HV e inexistente em área; falta comparação por tempo igual | comparar a tempo igual e com ≥ 15 sementes |
| L-13 | Com n = 5 pares, o menor p do Wilcoxon bilateral é 0,0625; com Holm sobre 9 comparações nada pode ser significativo. Planejar potência: desvio do ΔHV pareado ≈ 0,03 na ponte completa ⇒ ~16 pares para detectar 0,015. |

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

| L-10 | Dois bugs de DRC só vistos em layouts apertados: via da MESMA rede a < furo + hole_gap (dentro de um caminho do A*) e GND ligado por trilha a via distante (DRC antigo exigia via a < 1 mm). Corrigidos (`Router.search`, DRC por conectividade). Lição: testar roteador/DRC em layouts compactados, não só em sementes folgadas. `RESULT_COMPAT` = 5. |
| L-09 | DRC de plano exigia via a < 1 mm do pad; agora exige ligação por cobre a uma via (o roteador pode ligar por trilha). Vias da mesma rede violavam distância entre furos (0,25 mm) e podia haver via duplicada no mesmo ponto: o roteador agora proíbe vias a < furo + hole_gap e reaproveita via existente. `RESULT_COMPAT` = 4. |

## Pendente
| ID | Item |
|---|---|
| P-01 | ~~Rip-up real no roteador~~ — **feito** (E-11/E-12) |
| P-02 | Busca por novidade como objetivo de seleção |
| P-03 | ~~Slide de evolução do circuito~~ — **adiado pelo autor** (fora da PoC; retomar no desenvolvimento completo) |
| P-04 | ~~Bateria na ponte completa~~ — feita com 5 sementes (E-26); repetir com ≥ 15 para decidir RUDY/analíticas/ordem e a comparação a tempo igual com o baseline (E-27) |
| P-05 | Etapa R: rip-up/negociação feitos, limpeza (R4) feita e sem ganho (E-17/E-18); R3 (direção preferida) feito e sem ganho no GA (E-20/E-21); R2 (ordem das redes) feito: E-22..E-25 — `docs/PLANO_ROTEAMENTO_E_CAMADAS.md` |
| P-06 | Menor pilha de camadas por solução / compactação de camadas / camadas como objetivo |
| P-07 | ~~Pré-triagem por roteabilidade~~ — **implementada e inconclusiva** (E-14) |
| P-08 | ~~Sementes analíticas~~ — **implementadas e inconclusivas** (E-15); posicionamento nas duas faces segue pendente |


## Interface
- **U-01** (2026-12-18) Interface web local em vez de PySide6: backend Python stdlib (`app/`) + front-end JS sem build (`web/`), MVC com o motor como modelo. Motivo: front-end é projeto à parte, painéis flexíveis/multi-gráfico, zero dependência nova (R-03: offline). `gui/` (PySide6) fica descartado.
- **U-02** Cada execução em processo separado, 1 por vez; parada forçada ≤ 3600 s validada no servidor e vigiada fora do processo (watchdog); parada do usuário suave + terminate.
- **R-07** (2026-12-18) Trilhas somente a 0/45/90° (sem arcos), opcional (`diag`), grade 0,25 mm inalterada. Medido: comprimento −7…−11 %, vias +12…+16 %, tempo ×1,8…2,3 (docs/ROTEAMENTO_45.md).
- **R-08** Folga entre componentes por par (`Problem.gapm`) em vez de escalar; footprints que violam a regra são `footprint_clearance` (reportado à parte).
- **R-09** Regras por tensão: IPC-2221 como placeholder (`ipc_category`, `ClassRule.voltage`), a comparar com as regras reais do usuário.
- **U-03** Aba de setup: todas as regras de projeto e parâmetros do GA visíveis e editáveis por cenário; cada execução guarda o cenário (somente leitura + 'usar como novo cenário').

- **U-04** Tutorial na interface (modal de 6 passos, "Exemplo rápido", "? Guia"), exportação JSON/.kicad_pcb, layout inicial simples; README reescrito para colegas, material de desenvolvimento em `docs/DESENVOLVIMENTO.md`.
- **U-05** Multiprocessamento portátil (`engine/parallel.py`): fork se existir, senão spawn; `PCBC_MP` força.

- **R-10** Via sobre/junto de pad proibida por padrão (`Rules.via_in_pad=False`, `via_pad_gap` 0,1 mm placeholder): roteador bloqueia células (máscara `_vip_mask`, qualquer rede), DRC acusa `via_in_pad`. Antes: 86 % / 62 % das vias (halfbridge/inverter) tocavam pads da própria rede sem aviso. Opção na aba Regras para fabricante com via preenchida e tampada. `RESULT_COMPAT` = 6 (resultados antigos invalidados).

- **R-11** Netlist editável por cenário (`scenario.netlist`: remove/add/connect/lock/unlock, `app/netlist.py`): R-06 vale DENTRO de uma execução; a edição é explícita, com hash antes/depois, e cada edição é uma nova otimização. Só footprints SMD da biblioteca da placa podem ser adicionados; redes que ficam com 1 pino (não-plano) são descartadas com aviso.
- **U-06** Painel "Netlist e esquemático" (tabela + esquemático gerado; sem importar `.kicad_sch` por ora). Bateria por estados de instância: `tools/cases.py`, `tests/cases/`, `docs/TESTES_AUTOMATICOS.md`; bugs em `docs/BUGS.md`.

- **U-07** Seleção cruzada compartilhada (`state.sel`: refs + rede) entre Netlist, Esquemático e Layout (modelo do Cross Select do Altium/KiCad): clicar numa peça/rede em qualquer painel destaca nos outros, Layout dá zoom na seleção (se não visível), clique no layout seleciona, lista "Componente" no Layout, opção de solução "Rascunho (netlist editada)".
- **U-08** "✨ Completar simetria" (`app/magic.py`): acha componentes gêmeos na placa original (Weisfeiler–Lehman, ignora pinos de potência), mapeia redes entre âncora e gêmeo e SUGERE espelhar componentes novos/religados (ex.: RGS no gate de cima → no de baixo; diodo turn-on/off com polaridade; grupos com rede interna). Nunca aplica sozinho; só propõe o que for seguro (redes de sinal sem correspondente → não sugere).

## Tooling de agentes
| ID | O que | Evidência | Status | Só reabrir se |
|---|---|---|---|---|
| M-01 | Memória separada em semântica (OKF), episódica (API pública do `ai-memory`) e procedural (arquivos versionados); checkpoints SQLite e contexto de até 5 snippets, limitado a 3500 tokens | ADR-007; `verify T-010` PASS (103 testes, Ruff, `.env` ignorado) | **ADOTADA** | requisito ou API oficial incompatível |
| M-02 | Validar componentes isoladamente antes de integrá-los: ai-memory (health/MCP, páginas/FTS, batch de páginas, hook, handoffs/mensagens, embeddings), LangGraph e SQLite | Ata T-011; ai-memory 3.7.5; adapters ausentes; `verify T-011` PASS (Ruff, 104 testes); painel de diagnóstico versionado e `verify T-013` PASS (121 testes) | **EM TESTE** | após adapters, captura externa e checkpoint LangGraph estarem instalados e validados |
| M-03 | Revalidar e encerrar T-008 após escalonamento, sem acessar credenciais | Ata T-008; `verify T-008` PASS no nível 1 (104 testes); `.env` ignorado e fora do índice | **CONCLUÍDA** | — |
| M-04 | Usar Gemini como provedor dos agentes de desenvolvimento; modelo definido por `GEMINI_MODEL` | ADR-008; `gemini-2.5-flash` indisponível (404) e `gemini-flash-latest` respondeu `generateContent` | **ADOTADA** | mudança de disponibilidade, conta ou requisito do provedor |
| M-05 | Manter dependências de agentes em extra opcional separado do runtime PCB | `tests/test_dev_extras.py`: dependências base apenas `numpy`; seis pacotes em `dev-agents`; `langchain-anthropic` ausente | **ADOTADA** | dependência direta nova ou mudança no suporte mínimo de Python |
| M-02 | Validar componentes isoladamente antes de integrá-los: ai-memory (health/MCP, páginas/FTS, batch de páginas, hook, handoffs/mensagens, embeddings), LangGraph e SQLite | Ata T-011; ai-memory 3.7.5; adapters ausentes; `verify T-011` PASS (Ruff, 104 testes) | **EM TESTE** | após adapters, captura externa e checkpoint LangGraph estarem instalados e validados |
| R-12 | Execução do app: relógio de `max_seconds` conta desde o início (inclui ponto de referência e população inicial); população inicial avaliada em blocos interrompíveis; quadros ao vivo (melhor de cada geração) via SSE; parada suave antes do kill do vigia e aproveitamento de resultado parcial; cache em disco do ponto de referência (`.cache/refpoint/`, só desempenho, sem bump) | Reproduzido o caso do inversor 45°: init 100-150 s não contado + ref 66 s levavam ao kill sem `final`; 80 testes PASS; UI ao vivo ainda sem teste de navegador |
| U-09 | Biblioteca de footprints SMT (`engine/library.py`, dimensões nominais a confirmar), símbolos de esquemático (ANSI/IEC/caixa), arrastar peças no Layout (`netlist.place`); PTH adiado | Testes manuais de add/place; falta `tests/test_library.py` e `docs/BIBLIOTECA.md` |
| O-01 | Papel do Claude = orquestrador; pesquisas T-031..T-041 em briefs P-NN com Digest para ai-memory, síntese T-042, ADR-012 T-043; regras de economia de tokens | `docs/ORQUESTRACAO.md`, `docs/pesquisa/README.md`, `tools/pesquisa_check.py`, `tools/memo.py`; testes PASS |
| R-13 | Congelar peças: `place` antes de `lock`; `notes` (motivo) só apresentação; congelar reduz o espaço de busca mas NÃO melhora HV/área no mesmo orçamento (1 chave central neutra, 2 chaves −6% HV; sobe viabilidade 80→87–96%); usar só por restrição real | `docs/CONGELAR.md`, `experiments/congelar_halfbridge.json` (n=4); `tests/test_congelar.py` |
| R-14 | Regra SELV provisória: pair_clearance entre domínios = folga em linha reta entre as fileiras de pads do opto (5,2 mm no SOP4 nominal), calculada do footprint; é proximidade, não creepage. Creepage (caminho pela superfície, contornando cortes) e clearance (ar) separados ficam adiados: exigem DRC com caminho. Sem isenção de pads do mesmo componente | usuário 27/dez (7 mm é creepage); tasks/T-065.yaml, T-066.yaml |
| P-13 | Paleta e proporções do esquemático automático seguem o Altium clássico: grade 100 mil, pino 100/200 mil, fio #000080, corpo #FFFFB0, porta #800000 | docs/pesquisa/P-13-convencoes-esquematico.md (cores B, de uma captura; tamanhos B, Octopart) (T-061) |
| T-062 | Símbolos de esquemático ficam em JSON versionado (data/symbols), validados em teste; valor e MPN são mapas de apresentação no cenário | tests/test_symbols_db.py (60 passed), suíte completa 277 passed, verificação no navegador (ANSI) (T-062) |
| T-063 | O esquemático automático garante a conectividade por construção (cruzamento só perpendicular interno; T só com junção) e é verificado por reconstrução independente a partir do desenho | tests/test_schematic.py (23 passed); inversor gerado em 0,01 s (T-063) |
| T-064 | A interface desenha o esquemático só a partir da geometria do servidor (símbolos com desenho e âncoras embutidos); sugestões de simetria são mostradas gerando a geometria com as peças sugeridas e marcando-as como fantasmas | tests/test_ui_schematic.py (10 passed), capturas em docs/referencias/T-064_*.png (T-064) |
| T-066 | Corte é atributo do footprint (Footprint.slots) tratado como obstáculo no GA, bloqueio de cobre no roteador (edge_clearance + raio) e violações slot_* no DRC; placas sem corte ficam bit a bit iguais | tests/test_cutout.py (8 passed), hash do archive idêntico a origin/develop, suíte 353 passed em 4m47 (T-066) |
| T-065 | As placas de exemplo uart_isolada e shunt_diferencial existem; a UART usa pair_clearance calculado do SOP4 e exige a T-067 para rodar no GA | tests/test_exemplos_circuitos.py, 366 passed e 2 xfailed (T-065) |
| T-067 | Legalização do GA com busca ampla de vaga quando não há vaga em 6 mm; RESULT_COMPAT = 7 | hashes halfbridge 1f8d14…→2d0a5b…, inverter b866d4…→cb8fa2…, chain6 igual; tests/test_ga_legalize.py; suíte 365 passed (T-067) |
| T-068 | O painel de netlist aplica só a resposta mais recente de sugestões, não refaz o DOM sem mudança de dados e expõe data-busy; testes esperam data-busy='0' antes de agir | 10 de 10 execuções do teste de sugestão e 11 passed no arquivo de UI (T-068) |
| T-069 | A BOM XLSX é conferida contra circuitos existentes (gathering pela coluna, refmap manual, sugestão recíproca única) com o mesmo banco de footprints e símbolos; a exportação usa o designator da empresa | tests/test_bom.py 11 passed, suíte completa verde (T-069) |
| T-070 | A aba BOM usa os endpoints da T-069 e só escreve valor/MPN/bom no cenário; exporta a solução 0 da execução ativa | tests/test_ui_bom.py 7 passed (2 repetições estáveis) (T-070) |
