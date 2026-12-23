# P-01 — Corrente, largura de trilha e elevação de temperatura

## Digest
- Fórmula IPC-2221 (ajuste de curvas): I = k · ΔT^0,44 · A^0,725; I em A, ΔT em °C, A em mil² (seção do cobre). k = 0,048 (externa), 0,024 (interna). Fonte: calculadora DigiKey e Proto Express (B).
- Largura = A / espessura. 1 oz = 1,378 mil = 35 µm; 2 oz = 2,756 mil = 70 µm (padrão da indústria; A).
- Interna exige ≈2,6× a largura da externa para a mesma corrente (efeito de k). Dobrar o cobre (2 oz) reduz a largura a ≈ 1/3.
- Larguras atuais do projeto (cobre 1 oz, externa): 0,3 mm carrega ≈1,0 A (ΔT 10 °C) / 1,4 A (20 °C); 1,0 mm carrega ≈2,4 A (10 °C) / 3,2 A (20 °C) / 4,4 A (40 °C). Em camada interna, metade disso.
- IPC-2221 vem de dados de ~1955 com trilhas fora da placa, em ar livre, testes até ≈20 A; fora disso é extrapolação (Altium/Jouppi). Para trilha de 10 mil/1 oz a 68 A o 2221 prevê ≈200 °C e o 2152 mediu ≈20 °C (a fonte é inconsistente: cita também 40 °C; confiança C).
- IPC-2152 (medições, gráficos, não fórmula única): interna ≈ 2221 (363 vs 390 mil² p/ 5 A, 1 oz, ΔT 10 °C); com plano de cobre adjacente a seção cai para ≈86 mil² (−75%), mas a placa dissipa mais potência (1,3 W vs 0,3–0,5 W).
- Condições dos gráficos: ambiente ≈25 °C (±5), câmara fechada. Para projeto real use ΔT sobre o ambiente máximo (ex.: 85 °C) e tire a potência dissipada como orçamento, não só 10 °C.
- Cadence/Altium: ambos os padrões tendem a superestimar o cobre necessário em placas reais com planos; validar em protótipo (câmera térmica) quando crítico.
- Via: regra prática de 0,5 A/via é conservadora; 1 A/via é razoável (blog Altium; B). Medido: via e trilha diferem em poucos °C (Proto Express, 27 mil/4,75 A: via 64,5 °C vs trilha 66 °C).
- Vias em paralelo: dividir a corrente por N vias; use ≥2 vias por ligação de potência. Seção da parede da via 0,3 mm com 25 µm de cobre ≈0,026 mm² (cálculo; C).
- Queda de tensão: R = ρ·L/(w·t); ρ = 1,68e-8 Ω·m (20 °C); 1 oz, 1 mm de largura → 0,48 mΩ por mm de comprimento (2 oz: 0,24). Coeficiente de temperatura do cobre ≈ +0,39 %/°C.
- Proposta de regra: largura(mm) = (A_mil² · 0,0254) / espessura_mil, com A = (I/(k·ΔT^0,44))^(1/0,725); piso de 0,3 mm (sinal) e arredondar para cima ao passo permitido pela grade/roteador (R-01 não muda; verificar).
- Para meia-ponte de potência: use ΔT 20–30 °C, cobre externo (TOP), 1 oz; I = corrente RMS do ramo; sinais de gate ≤0,5 A → 0,3 mm basta.

## Parâmetros para o projeto
| nome | valor placeholder | unidade | fonte | confiança | campo sugerido |
|---|---|---|---|---|---|
| k_externa | 0.048 | adim. | https://www.digikey.com/zh/resources/conversion-calculators/conversion-calculator-pcb-trace-width | B | NetClass.ampacity_k_ext |
| k_interna | 0.024 | adim. | https://www.digikey.com/zh/resources/conversion-calculators/conversion-calculator-pcb-trace-width | B | NetClass.ampacity_k_int |
| expoente_dT | 0.44 | adim. | https://www.protoexpress.com/blog/how-to-design-via-with-current-carrying-capacity/ | B | Rules.ampacity_b |
| expoente_area | 0.725 | adim. | https://www.digikey.com/zh/resources/conversion-calculators/conversion-calculator-pcb-trace-width | B | Rules.ampacity_c |
| espessura_cobre_1oz | 35 | µm | prática da indústria (1 oz/ft² = 34,8 µm) | A | Rules.copper_um |
| elevacao_temp_padrao | 20 | °C | estimativa de projeto (10 °C é ponto de partida, Altium) | C | Rules.dT_default |
| largura_1A_ext_1oz_dT20 | 0.20 | mm | cálculo IPC-2221 com os parâmetros acima | B | derivado |
| largura_3A_ext_1oz_dT20 | 0.90 | mm | cálculo IPC-2221 com os parâmetros acima | B | derivado |
| largura_5A_ext_1oz_dT20 | 1.82 | mm | cálculo IPC-2221 com os parâmetros acima | B | derivado |
| largura_10A_ext_1oz_dT20 | 4.72 | mm | cálculo IPC-2221 com os parâmetros acima | B | derivado |
| fator_interna_sobre_externa | 2.6 | adim. | razão k_ext/k_int elevada a 1/0,725 | B | derivado |
| corrente_por_via | 1.0 | A | https://resources.altium.com/p/pcb-current-carrying-capacity-how-hot-too-hot | B | Rules.via_amp |
| resistividade_cobre | 1.68e-8 | Ω·m | https://www.protoexpress.com/blog/how-to-design-via-with-current-carrying-capacity/ | A | constante |
| queda_1oz_1mm_largura | 0.48 | mΩ/mm | cálculo ρ/(w·t) | A | derivado |

## Fontes
- https://www.digikey.com/zh/resources/conversion-calculators/conversion-calculator-pcb-trace-width — constantes k, b, c e padrão 1 oz/25 °C/10 °C
- https://www.protoexpress.com/blog/how-to-design-via-with-current-carrying-capacity/ — equação I = K·ΔT^β1·A^β2, resistividade, tabelas medido x simulado via/trilha
- https://resources.altium.com/p/ipc-2221-vs-2152-truth-about-pcb-trace-current-ratings — origem dos dados do 2221, comparação 2221 x 2152 com plano (conversa com M. Jouppi)
- https://resources.system-analysis.cadence.com/blog/ipc-2152-vs-ipc-2221-which-to-use-for-pcb-thermal-analysis — diferenças de escopo entre os padrões; recomendação de validar
- https://resources.altium.com/p/pcb-current-carrying-capacity-how-hot-too-hot — regra de 0,5–1 A por via

## Lacunas e o que NÃO foi confirmado
- Não li o texto do IPC-2221/2152 (pago): constantes vêm de calculadoras que citam a norma; tabelas numéricas do 2152 por espessura de placa e condutividade não foram obtidas.
- Corrente máxima de uma via por diâmetro/espessura de cobre: sem tabela confiável; 1 A/via é regra prática.
- Efeito da camada (TOP com cobre vizinho, plano GND adjacente do projeto) não foi quantificado para a pilha de 4 camadas do projeto.
- Relação largura x grade de 0,25 mm do roteador (R-01) e largura mínima de fabricação não analisadas aqui (ver P-08).
- Valores derivados (marcados "derivado") são cálculo meu, a conferir com uma calculadora externa antes de virar regra.
