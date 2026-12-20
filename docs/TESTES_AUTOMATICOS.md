# Bateria automática por estados de instância

Um **caso** = placa + cenário (regras e edição de netlist) + parâmetros do GA + expectativas. Formato em `tests/cases/*.json`:

```json
{"id": "nl-remove-rp", "board": "halfbridge", "scenario": {"netlist": {"remove": ["RP"]}},
 "params": {"max_evals": 60, "seed": 1}, "run": true, "expect": {"feasible": true}}
```
`expect.error` = trecho da mensagem quando a edição deve ser recusada; `run: false` só aplica o cenário e checa invariantes.

Invariantes sempre checadas: `validate_board`, posições iniciais ↔ componentes, redes com ≥ 2 pinos, hash do relatório = hash da placa,
hot nets existentes; com GA: soluções com DRC = 0, só componentes existentes, todos os móveis posicionados.

```bash
python tools/cases.py                         # todos os casos de tests/cases
python tools/cases.py --fuzz 200 --seed 5 --no-ga   # edições aleatórias de netlist (rápido)
python tools/cases.py --fuzz 30 --seed 5      # com GA em metade dos casos (lento; inversor ≈ 1–2 min por caso)
python tools/cases.py --state estado.json     # grava o estado resumido (hash, n_comp, evals, melhor área) para comparar versões
python -m pytest tests/test_cases.py -q
```
Falha → JSON com o estado completo em `tests/cases/falhas/` (reproduz com `tools/cases.py --pattern`), depois registre em `docs/BUGS.md`.
