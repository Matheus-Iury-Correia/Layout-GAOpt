# Exploração do GA: primeiros resultados (meia ponte, 400 roteamentos por execução, 5 sementes)

Mesmo orçamento de chamadas ao roteador para todas as variantes (resgate incluso). HV = hipervolume 2D
(área × comprimento) normalizado, do arquivo de soluções **factíveis**, com ponto de referência fixo (40 layouts
aleatórios). "DRC" = violações do DRC independente na melhor solução (soma das 5 sementes).

```
variante          HV med   área*  diver. factível% 1ª fact.  resg ok/tent  DRC   p(HV)
A_base_deb         0.465   259.7    2.50       100       48           0/0    0
B_penalizado       0.471   256.8    3.06        92       48           0/0    0   1.000
C_pen+resgate      0.461   254.5    2.58        92       50       144/144    0   1.000
D_pen+ilhas        0.481   249.4    3.07       100       48           0/0    0   0.111
E_tudo             0.466   255.2    3.71        96       56       273/273    0   1.000
área* = mediana da melhor área factível (mm²); piso (soma dos courtyards) = 150,5 mm²
```
p = Mann-Whitney unilateral contra A com Bonferroni (4 comparações).

## Leitura honesta
- **Nenhuma variante vence a base com significância** (n = 5 sementes dá pouco poder). A única tendência é D
  (ilhas + reinício + sigma adaptativo): HV +3,5 %, área −4 % (mediana), diversidade +23 %.
- O **resgate funciona mecanicamente** (417/417 tentativas acharam solução factível), mas as soluções resgatadas
  são grandes (a placa cresce até rotear) e não melhoram o hipervolume. Hipótese: com a métrica atual os candidatos
  são "fáceis" (poucos pinos abertos); falta testar `rescue_cap` menor/maior e passos menores (+3 %).
- **Pontuação penalizada** deu diversidade maior (+22 %) sem ganho de HV, o mesmo padrão do nicho no protótipo.
- As soluções (~255 mm², 70 % acima do piso) estão piores que as do protótipo antigo (38 % acima) porque as regras
  novas são bem mais duras (folga entre componentes, potência a 1,0 mm, borda 0,5 mm) e o orçamento aqui é 400
  roteamentos. Não comparar os números absolutos com a apresentação.
- Bug encontrado e corrigido durante a bateria: layout ilegal (reparo sem espaço) era contado como factível; o DRC
  independente pegou. Teste de regressão: `test_every_archived_feasible_solution_passes_drc`.

## Próximos experimentos sugeridos
1. Mais sementes (≥ 10) e orçamento maior (1500) para D e E.
2. Varredura de `rescue_cap`, `rescue_growth`, `rescue_k` e da métrica de eficiência.
3. Rip-up and reroute real dentro do roteador (hoje só há reordenação de redes no último passo do resgate).
4. Placas maiores (inversor de 35 componentes) e placas vindas do Fenolite com mais de uma peça móvel
   (as de exemplo do Fenolite têm só 1).

---
# Rodada 2: sementes guiadas e nichos (meia ponte, 400 roteamentos, 6 sementes)
Referência = D (penalizado + ilhas + reinício + sigma adaptativo). Todas mantêm esses ganhos.

```
variante               HV med   área*  diver.  cobertura  s/execução   p(HV vs D)*
D_pen+ilhas            0.480    252.7    3.16       3.0        36          —
F_D+sementes           0.503    244.0    3.26       4.0        46        0.039
G_D+nichos             0.454    258.2    3.52       3.5        36        1.000
H_D+sementes+nichos    0.495    248.6    3.02       3.0        44        0.062
```
*Mann-Whitney unilateral, Bonferroni (3 comparações). DRC: 0 violações em todas as execuções.

- **Sementes guiadas (F) são o primeiro ganho de HV com significância** (+4,8 %, área −3,5 %, cobertura de nichos
  3 → 4), com custo de ~28 % mais tempo (geração das sementes; o orçamento de roteamentos é o mesmo).
- **Nichos sozinhos (G)** aumentaram a diversidade (+11 %) mas não o HV; somados às sementes (H) não acrescentaram.
- Layouts de semente por força já nascem a ~270 mm², perto do resultado final de ~250 mm²: boa parte do GA
  atual refina uma semente boa. Isso aponta o roteador/compactação local como o próximo gargalo.

## Ponte completa (35 componentes, 88 pinos, 29 redes) — um teste de tempo
`F_D+sementes`, população 24, 72 roteamentos em **115 s (1,6 s por roteamento, 20× a meia ponte)**; 8 % da
população factível após 2 gerações; melhor área 1739 mm² (piso 473 mm²); 0 violações de DRC. Extrapolação:
400 roteamentos ≈ 11 min; 1500 ≈ 40 min (2 núcleos, sem paralelismo de avaliação ainda).

---
# Rodada 3: compactação local, desempenho e paralelismo (meia ponte, 400 roteamentos, 6 sementes)
```
variante            HV    área   diver  cobertura  DRC
D_pen+ilhas        0.480  252.7   3.16     5.0      0
F_D+sementes       0.503  244.0   3.26     4.0      0
I_F+compacta30     0.499  237.6   3.89     3.5      0
J_F+compacta70     0.541  225.2   3.51     4.0      0     <- adotada
```
J vs F (Mann-Whitney unilateral, Bonferroni ×2): HV p=0,015; área p=0,015; diversidade sem queda (3,51 vs 3,26).
Compactar 30 % dos filhos (I) aumentou a diversidade (+19 %) sem ganho de HV; 70 % (J) deu o ganho de compactação
sem perder a diversidade conquistada nas rodadas anteriores.

Tempo: execução da meia ponte 46 s → 13 s (vetorização do reparo; resultados bit a bit idênticos).
Ponte completa (35 peças), J, pop 24, 2 processos de avaliação: **318 roteamentos em 52 s** (antes 72 em 115 s);
melhor área 1102 mm² (antes 1739; piso 473 mm²); 12,5 % da população factível; DRC 0.
Atenção: layouts ilegais contam como avaliação mas não são roteados, então "s/avaliação" não é comparável com a
rodada anterior; compare área e tempo total.
