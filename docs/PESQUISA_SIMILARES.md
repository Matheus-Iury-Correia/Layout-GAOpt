# Projetos e trabalhos semelhantes: o que fazem e o que estamos deixando passar

Pesquisa de 2026-12-16. "Verificado" = li a página citada; os números de fornecedores são alegações deles.

| Referência | O que faz | Decisão de projeto que difere da nossa | O que nos falta |
|---|---|---|---|
| [Ngô, MIT 2024, otimização genética multiobjetivo de posicionamento](https://dspace.mit.edu/handle/1721.1/155911) (verificado: resumo) | GA multiobjetivo com HPWL e **roteabilidade** como objetivos, placa de duas faces | roteabilidade estimada, não roteada de verdade | duas faces; uma estimativa barata de roteabilidade (congestionamento) para pré-triagem melhor que HPWL |
| [PA-ICM, posicionamento de módulos em duas camadas (arXiv 2502.14012)](https://arxiv.org/pdf/2502.14012) (verificado) | método **analítico** em dois estágios (colocação global com gradiente conjugado + legalização), topo e base tratados separadamente, restrições de proximidade pino-componente, 3 a 33 s em casos industriais | analítico + legalização em vez de busca evolutiva | semente analítica (nossa semente por molas é uma versão rudimentar); posições nos dois lados; regra "perto do pino" |
| [BBOPlace-Bench (arXiv 2510.23472)](https://arxiv.org/pdf/2510.23472) (verificado) | compara GA, SA, CMA-ES, PSO e BO para posicionamento de chips em várias formulações; GA costuma ser o melhor, e a formulação pesa mais que o otimizador | formulações com decodificador (sequence pair, máscara de grade) | comparar nossa codificação direta de coordenadas com uma formulação por grade/máscara; ter benchmark público e métricas padronizadas |
| [Freerouting](https://github.com/freerouting/freerouting/) (descrição de terceiro: deterministic rip-up-and-retry, de uma página concorrente) | autorouter aberto, rota rede a rede e **desfaz e refaz** quando há conflito | rip-up and retry | rip-up real no nosso roteador (hoje só reordenação) |
| [OrthoRoute](https://github.com/bbenchoff/OrthoRoute) (verificado) | PathFinder: **negociação de congestionamento**, custos históricos, desfaz as piores redes até não haver recurso compartilhado; GPU; foco em backplanes densos; o autor diz que é ruim para placas comuns, e num benchmark de terceiros (PCBWorld) o Freerouting foi bem melhor | negociação de congestionamento | custo histórico por célula e iteração de negociação no nosso A* (ideia útil, implementação pesada não) |
| [DeepPCB](https://deeppcb.com/kicad-autorouter-alternative/) (verificado: página de fornecedor; números não verificáveis) | agente de aprendizado por reforço que roteia todas as redes e **a atribuição de camadas** em conjunto; só roteia, não posiciona; chama 4 camadas de "ponto ideal" | camadas como variável de decisão | camadas como objetivo ou orçamento (nossa pilha é fixa) |
| [Proto Express, estimativa de camadas](https://www.protoexpress.com/blog/the-importance-of-pcb-layer-count-estimation/) (verificado) | fatores da contagem de camadas: aplicação, frequência, térmica, densidade de pinos, espessura; 2→4 camadas custa cerca de 30–40 % mais | — | fatores elétricos e térmicos que nosso modelo não tem (laço de corrente, retorno, impedância) |

## Lacunas, em ordem de impacto esperado
1. **Roteador sem negociação nem rip-up.** Todos os roteadores sérios citados desfazem e refazem. É o gargalo apontado pelas
   rodadas anteriores (nicho e penalização aumentaram diversidade sem ganho de HV).
2. **Camadas como decisão.** Nada nos nossos experimentos escolhe a contagem de camadas; DeepPCB trata isso junto com a rota.
3. **Roteabilidade barata na pré-triagem** (MIT): hoje a pré-triagem usa área × HPWL.
4. **Sementes analíticas** (PA-ICM) no lugar de molas simples.
5. **Duas faces** (MIT, PA-ICM): limitação conhecida da prova de conceito.
6. **Benchmark e métricas padronizadas** (BBOPlace-Bench, PCBWorld): taxa de conclusão, vias, tempo em placas públicas.
7. Restrições elétricas reais (comprimento casado, par diferencial, laço de comutação): fora do escopo da PoC.

## O que já fazemos melhor ou igual
Roteador **dentro** do laço de avaliação (não uma estimativa), DRC independente, ordem das redes como gene, regras por classe
vindas do Altium via Fenolite, linha de base aleatória com o mesmo orçamento e testes estatísticos, reprodutibilidade
entre processos (corrigida hoje).
