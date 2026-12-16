# Plano: otimização do roteamento depois do posicionamento e uso das camadas

## 1. O que medimos (2026-12-16, GA `J_F+compacta70`, 400 roteamentos, DRC 0 em todos)
Pilhas: **2C** = TOP+BOTTOM, GND roteado (1,0 mm, sem plano); **2C+plano** = TOP+BOTTOM + plano de GND em L1 (INNER2 sem uso);
**4C** = TOP+INNER2+BOTTOM + plano de GND em L1 (padrão atual).

| Placa | Pilha | Melhor área (mm²) | Leitura |
|---|---|---|---|
| Meia ponte (3 sementes) | 2C | 225 / 256 / 251 (mediana 251) | viável nas 3 |
| | 2C+plano | 232 / 227 / 232 (mediana 232) | viável nas 3 |
| | 4C | 232 / 228 / 241 (mediana 232) | viável nas 3 |
| Ponte completa 35 peças (1 semente) | 2C | 5191 | viável, mas 4,7× a área da 4C |
| | 2C+plano | 1836 | 1,7× |
| | 4C | 1100 | referência (piso 473) |

Uso da INNER2 na meia ponte com 4C: **33 a 39 % do comprimento de trilha** (3 a 4 redes por solução, entre elas GH, GHQ, SW, VIN,
BOOT, GL…), apesar de a placa ser viável sem ela. Na ponte completa com 4C: TOP 31 %, INNER2 38 %, BOTTOM 31 %, 20 redes
na INNER2, e as pilhas de 2 camadas perdem muita área.

**Resposta curta:** sim, os layouts usam as camadas internas quando existem, mas na meia ponte elas não são necessárias (2
camadas dão área equivalente); na ponte completa elas valem muito. Ressalvas: a meia ponte tem 10 peças, a ponte completa foi 1
semente com orçamento curto, e o modelo não conhece laço de corrente, retorno de GND, impedância nem térmica (um plano de GND
contínuo costuma ser exigido por razões que a PoC não mede). Custo: de 2 para 4 camadas ≈ +30–40 % no preço da placa
([Proto Express](https://www.protoexpress.com/blog/the-importance-of-pcb-layer-count-estimation/)).

## 2. Estratégia: otimização do roteamento pós-posicionamento (etapa R)
Roda só nos K melhores do arquivo (poucos indivíduos, custo alto), nunca na população inteira.

| Passo | O que faz | Por quê | Teste de aceite |
|---|---|---|---|
| R1 | Negociação de congestionamento (PathFinder): custo histórico por célula, desfaz as redes que mais disputam e refaz, N iterações | roteadores sérios fazem isso; nosso roteador é guloso | mais pinos roteados no mesmo layout; nunca pior que o atual |
| R2 | Busca local na ordem das redes (troca de pares, 1ª melhora) sobre o layout fixo | a ordem já é gene, mas só evolui junto com o posicionamento | menos pinos abertos / menos comprimento, mesmo layout |
| R3 | Preferência de direção por camada (H/V alternados) e custo de via | menos vias, trilhas mais regulares, mais fácil esvaziar camadas | vias −X %, comprimento ±5 % |
| R4 | Limpeza pós-rota: fundir colineares, tentar refazer cada segmento sem via, encurtar | comprimento e vias menores sem mudar conectividade | DRC 0; comprimento e vias ≤ antes |
| R5 | Roteamento com orçamento de camadas (ver 3) | custo de fabricação | menor pilha que fecha 100 % |
| R6 | Reotimizar só as redes de potência (larguras de 1,0 mm) em separado | são as que mais bloqueiam | pinos abertos de potência = 0 |

Regra de decisão: um passo entra como padrão só se vencer a base com Mann-Whitney em ≥ 2 placas e DRC 0, e é registrado em
`memory/DECISOES.md` antes de qualquer reexecução.

## 3. Estratégia: menos camadas para reduzir custo
1. **Tentar a menor pilha primeiro** em cada solução do arquivo: roteia com 2C; se fechar 100 %, marca "2 camadas"; senão 2C+plano;
   senão 4C. Saída: menor contagem de camadas por solução, ao lado da área.
2. **Compactação de camadas:** em soluções 4C, tenta refazer as redes da INNER2 nas camadas externas (rip-up dirigido); se a
   INNER2 esvaziar, a solução vira 2C+plano.
3. **Camadas como objetivo:** adicionar `camadas_usadas` (2, 3 ou 4) como quarto objetivo ou como orçamento fixo por execução;
   comparar frentes de Pareto área × custo estimado (preço relativo 1,0 / 1,35 por pilha).
4. **Restrição elétrica explícita:** opção `plano_gnd_obrigatorio` (EMI/retorno) que impede a pilha 2C; o engenheiro decide.
5. **Validar com mais placas:** ponte completa com ≥ 3 sementes e orçamento maior; placas do Fenolite com várias peças móveis.

## 4. Ordem sugerida
R1 e R4 (maior ganho esperado, base para o resto) → item 1 de camadas (barato, usa o que existe) → R2/R3 → item 2/3 de camadas.
