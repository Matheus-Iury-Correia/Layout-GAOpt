"""Motor de otimização de layout de PCB (modelo, geometria, roteador, GA)."""
# Versão de COMPATIBILIDADE DE RESULTADOS: aumente quando uma mudança alterar o que o GA/roteador produz para a
# mesma configuração e semente (operadores, sementes, roteador, regras). Mudanças só de desempenho (vetorização,
# paralelismo) com teste de equivalência NÃO aumentam. O cache de experimentos usa este número (ADR-006).
RESULT_COMPAT = 7   # 7: legalização com busca ampla quando não há vaga perto (T-067); sementes analíticas só mudam resultado quando analytic_frac > 0 (entra na chave); 5: vias do mesmo caminho respeitam o furo; 3: ordem dos parceiros estável entre processos; 4: via-furo entre vias da mesma rede + DRC de plano por conectividade
