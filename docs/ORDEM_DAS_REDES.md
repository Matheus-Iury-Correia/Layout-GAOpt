# Ordem de roteamento das redes em layout fixo

Estado: 17/12/2026, branch `feature/camadas`. Código: `engine/ordering.py`; dados e análises em `tools/ordem_*.py` e `experiments/ordem_*.json`.

## 1. O que a literatura diz (verificado nas páginas citadas)

| Fonte | Achado |
|---|---|
| [The Effects of Net Ordering in Global Routing](https://sbmicro.org.br/sforum-eventos/sforum2020/The%20Effects%20of%20Net%20Ordering%20in%20Global%20Routing.pdf) | Compara 7 ordens (HPWL, HPWL+pinos, pinos, natural, ↑ e ↓). HPWL crescente dá menos vias em todos os testes; HPWL decrescente dá ~6 % mais vias mas reduz refazimentos em alguns casos. Explicação: redes longas primeiro ocupam as trilhas baixas e forçam desvios nas curtas. Congestionamento só como trabalho futuro. |
| [ML Optimal Ordering in Global Routing](https://arxiv.org/html/2412.21035v1) | Pontuação heurística `α/comprimento + β·pinos + γ·densidade` (ordem decrescente). Modelo aprendido (pinos, vértices, estouro, caixa) acerta a ordem ótima exata 2× a 10× mais que a heurística, mas só em instâncias de 3 a 5 redes. |
| [Transformer RL for Net Ordering (IJCAI 2025)](https://www.ijcai.org/proceedings/2025/1055) | Aprende política de ordem a partir de sucessos e falhas do roteador; só o resumo foi lido, sem números. |
| [Routing (EDA), Wikipedia](https://en.wikipedia.org/wiki/Routing_(electronic_design_automation)) | Rip-up and reroute: escolhe-se uma ordem, e se redes falham a ordem das restantes é alterada e tenta-se de novo; em passes seguintes a ordem pode ser sorteada. |

Em resumo: não há ordem universal. As heurísticas clássicas (curtas primeiro; pinos; densidade) disputam entre vias e refazimentos, e o que se faz na prática é reordenar após falhas.

## 2. O que medimos aqui

Dados: 10 layouts apertados da ponte completa e 8 da meia ponte (o roteamento guloso com ordem natural falha), cada um com 26 ordens heurísticas e 40 ordens aleatórias, roteamento guloso puro.

**Ordem aleatória na ponte completa: só 4 % das ordens completam.** Pinos abertos médios: natural 6,0; aleatória 5,5; melhores heurísticas 3,4 a 3,7.

Melhores heurísticas (ponte completa): `min_gap+` (redes com a menor folga entre pads primeiro) 3,4; pontuação combinada 3,5; `ncomp−` e `pins−` (mais pinos primeiro) 3,7; `power−` (potência primeiro) 3,9. Piores: `aspect−`, `min_gap−`, `mean_dist−` (7,2 a 7,3). Ou seja, **"difícil primeiro"** vence. Na meia ponte (poucos casos difíceis) nenhuma heurística se destaca de forma consistente.

Correlação de Spearman (290 redes da ponte completa) entre features e a taxa de falha da rede em ordens aleatórias:

| Feature | ρ com dificuldade | ρ com efeito da posição |
|---|---|---|
| folga mínima entre pads (`min_gap`) | **−0,40** | −0,09 |
| potência | +0,24 | +0,10 |
| distância ao centro | −0,22 | +0,02 |
| nº de pinos / componentes | +0,20 | +0,07 |
| distância média entre componentes | −0,18 | −0,15 |
| HPWL | −0,03 | −0,05 |
| congestionamento da caixa | +0,09 a +0,18 | ≈ 0 |

- **A dificuldade de uma rede vem da geometria local dos pads (folga apertada), de ser potência e de ter muitos pinos, não do comprimento.**
- **A posição de uma rede isolada explica pouco** (|ρ| < 0,15): a falha é interação entre redes. Por isso ordens fixas por feature só dão ganho moderado e uma **busca** é necessária.

## 3. Estratégias de busca com orçamento (ponte completa, layouts difíceis)

| Estratégia | Resultado |
|---|---|
| Ordem natural, guloso | 0/8 completos, 6,3 abertos |
| Melhor heurística (`min_gap+`), guloso | 0/8, 5,1 abertos |
| Melhor de ~20 ordens aleatórias | 1/8, 2,3 abertos |
| Busca guiada (falhas à frente, com troca ocasional), ~15 roteamentos | 4/8, 1,25 abertos |
| **Rip-up 40, ordem natural (1 roteamento, 1,3 s)** | **8/8** nos layouts moderados; 7/8 nos mais apertados |
| Layouts em que o rip-up falha: rip-up 200 ou 600 | **0/6** (o laço esgota sem o que desfazer) |
| Mesmos layouts: **busca guiada + rip-up 40 (8 roteamentos)** | **4/6**, 12,7 s/layout |
| Mesmos layouts: busca aleatória + rip-up 40 (8 roteamentos) | 3/6, 17,5 s/layout |

Conclusão operacional (estratégia quando não há indivíduos válidos), por custo crescente:
1. rip-up 40 com a ordem do indivíduo (já resolve a maior parte);
2. se sobrarem poucos pinos abertos, **busca guiada de ordem + rip-up** no layout fixo (resgata cerca de 2/3 do resto);
3. só então espalhar as peças (resgate por afastamento, já existente).
Mais orçamento de rip-up não ajuda; reordenar sim.

## 4. Dentro do GA

- `order_k`/`order_budget`: resgate por reordenação, grava a ordem achada no indivíduo. Sem rip-up (cenário de estresse), na ponte completa a fração factível sobe de 4 a 8 % para 29 a 33 %, a custo de ~3× tempo; com rip-up quase não sobra indivíduo para resgatar (meia ponte: resultado idêntico à base).
- `order_seeds`: sementes com ordem de redes vinda de uma heurística "difícil primeiro" (mais pequena perturbação). Meia ponte: diversidade +31 % (3,82 vs 2,92), HV 0,516 vs 0,539 (não significativo, sinal negativo). Ponte completa, 4 sementes: área 899 vs 912 mm², HV 0,306 vs 0,277 (3 de 4 sementes melhores; Mann-Whitney p = 0,10, pareado p = 0,19).
