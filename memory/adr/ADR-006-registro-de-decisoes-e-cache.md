# ADR-006 — Registro de decisões, cache de experimentos e desempenho

Status: aceito.
- `memory/DECISOES.md`: fonte única (restrições, experimentos com status e "só reabrir se", lições, pendências).
  Consulta por `tools/registro.py`.
- `experiments/cache/` + `experiments/registro.jsonl` (via `tools/expcache.py`): cada execução tem chave
  (placa, `GAConfig` completo sem `eval_workers`, `RESULT_COMPAT`); `tools/ablation.py` reutiliza o que existe
  (`--force` ignora) e registra cada bateria com commit e hash do motor.
- `RESULT_COMPAT` (engine/__init__.py) sobe quando resultados mudam; mudança só de desempenho precisa de teste de
  equivalência bit a bit (legalize vetorizado; avaliação paralela com `eval_workers`).
- Desempenho: `legalize` vetorizado (ponte de 35 peças: 166 s → 21 s no mesmo perfil), avaliação paralela por lote
  (`eval_workers`, 1,6× em 2 núcleos), compactação local (`compact_frac`) como operador de diversidade controlada.
