"""Motor de otimização de layout de PCB (modelo, geometria, roteador, GA)."""
# Versão de COMPATIBILIDADE DE RESULTADOS: aumente quando uma mudança alterar o que o GA/roteador produz para a
# mesma configuração e semente (operadores, sementes, roteador, regras). Mudanças só de desempenho (vetorização,
# paralelismo) com teste de equivalência NÃO aumentam. O cache de experimentos usa este número (ADR-006).
RESULT_COMPAT = 3   # 3: ordem dos parceiros de rede estável (reprodutível entre processos)
