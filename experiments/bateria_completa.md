# Relatório da bateria `completa`

Gerado em 2026-12-17 21:12 · commit abbcbe0 · engine 6631960f13

## inverter: 450 avaliações, 5 sementes planejadas

| variante | n | HV médio ± dp | HV mediana | área média (mm²) | área mín | diversidade | factíveis | tempo médio (s) | DRC | paradas |
|---|---|---|---|---|---|---|---|---|---|---|
| K_J+ripup | 5 | 0.313 ± 0.037 | 0.338 | 898 | 836 | 5.36 | 95% | 156 | 0 | 0 |
| M_K+rudy | 5 | 0.297 ± 0.029 | 0.285 | 900 | 862 | 5.39 | 98% | 168 | 0 | 0 |
| P_K+analitica40 | 5 | 0.303 ± 0.023 | 0.292 | 892 | 832 | 4.73 | 95% | 152 | 0 | 0 |
| V_K+sem.ordem | 5 | 0.326 ± 0.025 | 0.339 | 871 | 836 | 4.23 | 97% | 165 | 0 | 0 |
| F_RA | 5 | 0.305 ± 0.014 | 0.312 | 908 | 851 | 5.84 | 96% | 169 | 0 | 0 |
| F_RO | 5 | 0.312 ± 0.026 | 0.322 | 907 | 844 | 4.44 | 95% | 181 | 0 | 0 |
| F_AO | 5 | 0.325 ± 0.026 | 0.330 | 878 | 825 | 4.65 | 93% | 153 | 0 | 0 |
| F_RAO | 5 | 0.299 ± 0.019 | 0.302 | 891 | 827 | 5.85 | 95% | 174 | 0 | 0 |
| W_J_sem_ripup | 5 | 0.259 ± 0.028 | 0.265 | 1016 | 898 | 5.21 | 11% | 99 | 0 | 0 |
| BASE_busca_aleatoria+compact | 5 | 0.292 ± 0.006 | 0.294 | 846 | 786 | 8.03 | 72% | 496 | 0 | 0 |

### Comparação pareada contra `K_J+ripup` (mesmas sementes; Wilcoxon bilateral; p ajustado por Holm)

| variante | pares | ΔHV médio | sementes melhores (HV) | p HV (Holm) | Δárea média (mm²) | sementes melhores (área) | p área (Holm) |
|---|---|---|---|---|---|---|---|
| M_K+rudy | 5 | -0.017 | 2/5 | 1.000 | +2 | 2/5 | 1.000 |
| P_K+analitica40 | 5 | -0.010 | 2/5 | 1.000 | -6 | 2/5 | 1.000 |
| V_K+sem.ordem | 5 | +0.013 | 3/5 | 1.000 | -27 | 4/5 | 1.000 |
| F_RA | 5 | -0.008 | 2/5 | 1.000 | +10 | 2/5 | 1.000 |
| F_RO | 5 | -0.001 | 2/5 | 1.000 | +10 | 2/5 | 1.000 |
| F_AO | 5 | +0.011 | 4/5 | 1.000 | -20 | 3/5 | 1.000 |
| F_RAO | 5 | -0.014 | 2/5 | 1.000 | -7 | 3/5 | 1.000 |
| W_J_sem_ripup | 5 | -0.054 | 0/5 | 0.562 | +118 | 0/5 | 0.562 |
| BASE_busca_aleatoria+compact | 5 | -0.021 | 1/5 | 1.000 | -52 | 4/5 | 1.000 |

**Efeitos principais no HV** (fatorial 2³ com bloco por semente, 5 sementes completas): RUDY = -0.013 (t = -1.6); sementes analíticas = -0.004 (t = -0.5); sementes com ordem = +0.011 (t = +1.4). |t| > 2 sugere efeito real.

**Efeitos principais no área** (fatorial 2³ com bloco por semente, 5 sementes completas): RUDY = +17 mm² (t = +1.5); sementes analíticas = -2 mm² (t = -0.2); sementes com ordem = -13 mm² (t = -1.1). |t| > 2 sugere efeito real.

### Convergência (HV médio em frações do orçamento)

| variante | 25 % | 50 % | 75 % | 100 % |
|---|---|---|---|---|
| K_J+ripup | 0.187 | 0.250 | 0.278 | 0.311 |
| M_K+rudy | 0.191 | 0.231 | 0.266 | 0.294 |
| P_K+analitica40 | 0.227 | 0.255 | 0.270 | 0.291 |
| V_K+sem.ordem | 0.193 | 0.260 | 0.306 | 0.325 |
| F_RA | 0.223 | 0.268 | 0.282 | 0.302 |
| F_RO | 0.199 | 0.239 | 0.275 | 0.311 |
| F_AO | 0.229 | 0.270 | 0.295 | 0.321 |
| F_RAO | 0.223 | 0.262 | 0.281 | 0.299 |
| W_J_sem_ripup | 0.122 | 0.197 | 0.207 | 0.256 |
| BASE_busca_aleatoria+compact | 0.258 | 0.271 | 0.278 | 0.287 |

## halfbridge: 800 avaliações, 8 sementes planejadas

| variante | n | HV médio ± dp | HV mediana | área média (mm²) | área mín | diversidade | factíveis | tempo médio (s) | DRC | paradas |
|---|---|---|---|---|---|---|---|---|---|---|
| K_J+ripup | 8 | 0.553 ± 0.013 | 0.551 | 222 | 213 | 1.81 | 100% | 27 | 0 | 0 |
| M_K+rudy | 8 | 0.566 ± 0.022 | 0.572 | 218 | 210 | 1.55 | 100% | 29 | 0 | 0 |
| P_K+analitica40 | 8 | 0.558 ± 0.007 | 0.555 | 221 | 215 | 1.58 | 100% | 28 | 0 | 0 |
| V_K+sem.ordem | 8 | 0.548 ± 0.027 | 0.546 | 224 | 206 | 2.41 | 100% | 27 | 0 | 0 |
| F_RA | 8 | 0.558 ± 0.013 | 0.559 | 221 | 208 | 1.92 | 100% | 28 | 0 | 0 |
| F_RO | 8 | 0.549 ± 0.017 | 0.548 | 227 | 213 | 2.01 | 100% | 28 | 0 | 0 |
| F_AO | 8 | 0.566 ± 0.016 | 0.562 | 217 | 203 | 1.96 | 100% | 28 | 0 | 0 |
| F_RAO | 8 | 0.576 ± 0.013 | 0.577 | 218 | 211 | 1.71 | 100% | 29 | 0 | 0 |
| W_J_sem_ripup | 8 | 0.551 ± 0.016 | 0.550 | 226 | 209 | 2.01 | 93% | 24 | 0 | 0 |
| BASE_busca_aleatoria+compact | 8 | 0.536 ± 0.014 | 0.537 | 223 | 211 | 4.30 | 100% | 43 | 0 | 0 |

### Comparação pareada contra `K_J+ripup` (mesmas sementes; Wilcoxon bilateral; p ajustado por Holm)

| variante | pares | ΔHV médio | sementes melhores (HV) | p HV (Holm) | Δárea média (mm²) | sementes melhores (área) | p área (Holm) |
|---|---|---|---|---|---|---|---|
| M_K+rudy | 8 | +0.013 | 5/8 | 1.000 | -4 | 6/8 | 1.000 |
| P_K+analitica40 | 8 | +0.005 | 5/8 | 1.000 | -1 | 3/8 | 1.000 |
| V_K+sem.ordem | 8 | -0.005 | 3/8 | 1.000 | +2 | 2/8 | 1.000 |
| F_RA | 8 | +0.005 | 6/8 | 1.000 | -1 | 4/8 | 1.000 |
| F_RO | 8 | -0.004 | 4/8 | 1.000 | +5 | 2/8 | 1.000 |
| F_AO | 8 | +0.013 | 6/8 | 0.625 | -5 | 4/8 | 1.000 |
| F_RAO | 8 | +0.023 | 8/8 | 0.070 | -4 | 6/8 | 0.984 |
| W_J_sem_ripup | 8 | -0.002 | 4/8 | 1.000 | +4 | 2/8 | 1.000 |
| BASE_busca_aleatoria+compact | 8 | -0.017 | 3/8 | 1.000 | +1 | 3/8 | 1.000 |

**Efeitos principais no HV** (fatorial 2³ com bloco por semente, 8 sementes completas): RUDY = +0.006 (t = +1.3); sementes analíticas = +0.010 (t = +2.2); sementes com ordem = +0.001 (t = +0.2). |t| > 2 sugere efeito real.

**Efeitos principais no área** (fatorial 2³ com bloco por semente, 8 sementes completas): RUDY = -0 mm² (t = -0.2); sementes analíticas = -3 mm² (t = -1.7); sementes com ordem = +1 mm² (t = +0.5). |t| > 2 sugere efeito real.

### Convergência (HV médio em frações do orçamento)

| variante | 25 % | 50 % | 75 % | 100 % |
|---|---|---|---|---|
| K_J+ripup | 0.481 | 0.525 | 0.542 | 0.552 |
| M_K+rudy | 0.498 | 0.528 | 0.553 | 0.564 |
| P_K+analitica40 | 0.505 | 0.530 | 0.549 | 0.557 |
| V_K+sem.ordem | 0.476 | 0.512 | 0.534 | 0.545 |
| F_RA | 0.505 | 0.531 | 0.545 | 0.557 |
| F_RO | 0.486 | 0.512 | 0.538 | 0.548 |
| F_AO | 0.484 | 0.525 | 0.547 | 0.566 |
| F_RAO | 0.495 | 0.532 | 0.554 | 0.575 |
| W_J_sem_ripup | 0.481 | 0.515 | 0.537 | 0.551 |
| BASE_busca_aleatoria+compact | 0.512 | 0.520 | 0.531 | 0.536 |

