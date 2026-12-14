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
