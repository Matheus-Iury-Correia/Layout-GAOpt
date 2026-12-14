# ADR-005 — Sementes guiadas pela netlist e arquivo de nichos

Status: aceito (extensão do ADR-004). Mantém tudo que aumentou diversidade: pontuação penalizada, ilhas,
reinício por estagnação, sigma adaptativo.
- `seed_mode="mixed"`: população inicial = 25 % aleatória, 25 % força (molas entre parceiros de rede),
  35 % prateleiras (BFS da netlist, razão de aspecto sorteada), 15 % perturbação do layout original. Sementes
  ilegais são refeitas (até 4 vezes).
- `qd_frac`: arquivo de nichos (razão de aspecto × dispersão das peças de potência); essa fração dos pais vem de
  células sorteadas do arquivo.
- Métricas novas por geração: `coverage` (nichos ocupados na população) e `qd_cells`.
Resultados e leitura: `docs/EXPLORACAO.md`.
