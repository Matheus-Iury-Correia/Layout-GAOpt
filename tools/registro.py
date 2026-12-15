"""Consulta ao registro de decisões e experimentos (ADR-006).

  python tools/registro.py buscar <termo>        procura em memory/DECISOES.md e experiments/registro.jsonl
  python tools/registro.py checar <variante> ... diz se a variante (de tools/ablation.py) já tem execuções em cache
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tools import expcache  # noqa: E402


def buscar(term: str) -> int:
    t = term.lower()
    n = 0
    for line in (expcache.ROOT / "memory" / "DECISOES.md").read_text().splitlines():
        if t in line.lower():
            print("DECISOES |", line)
            n += 1
    if expcache.REGISTRO.exists():
        for line in expcache.REGISTRO.read_text().splitlines():
            if t in line.lower():
                e = json.loads(line)
                print(f"REGISTRO | {e['data']} {e['tipo']} {e['board']} {e['variantes']} seeds={e['seeds']} evals={e['evals']} "
                      f"({e['reutilizados']}/{e['total']} do cache) -> {e['saida']}")
                n += 1
    print(f"{n} ocorrência(s)" if n else "nada registrado com esse termo")
    return 0


def checar(variants: list[str]) -> int:
    from engine.ga import GAConfig
    from tools.ablation import VARIANTS
    for v in variants:
        if v not in VARIANTS:
            print(f"{v}: variante desconhecida (veja VARIANTS em tools/ablation.py)")
            continue
        seeds = []
        for s in range(0, 64):
            for board in ("halfbridge", "chain8", "inverter35"):
                for evals in (400,):
                    if expcache.load(expcache.run_key(board, GAConfig(pop=24, max_evals=evals, seed=s, **VARIANTS[v]))):
                        seeds.append((board, s))
        print(f"{v}: {len(seeds)} execução(ões) em cache {sorted(set(seeds))[:12]}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "buscar":
        sys.exit(buscar(" ".join(sys.argv[2:])))
    if len(sys.argv) >= 3 and sys.argv[1] == "checar":
        sys.exit(checar(sys.argv[2:]))
    print(__doc__)
