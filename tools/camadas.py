"""Quanto cada camada é usada e o que muda com 2/3/4 camadas (ADR-007).

uso: python tools/camadas.py halfbridge 3 400 out.json     (placa, nº de sementes, roteamentos)
Pilhas: 2C = TOP+BOTTOM, GND roteado (sem plano) | 2C+plano = TOP+BOTTOM + plano GND em L1 (INNER2 não usado)
        4C = TOP+INNER2+BOTTOM + plano GND em L1 (padrão atual)
"""
from __future__ import annotations

import json
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine.ga import GAConfig, best_solution, reference_point, run  # noqa: E402
from engine.synth import make_halfbridge, make_inverter  # noqa: E402
from tools.ablation import VARIANTS  # noqa: E402

STACKS = {"2C": dict(layers=(0, 3), ground_plane=False), "2C+plano": dict(layers=(0, 3), ground_plane=True),
          "4C": dict(layers=(0, 2, 3), ground_plane=True)}
BOARDS = {"halfbridge": make_halfbridge, "inverter35": make_inverter}


def usage(sol):
    _, ev, lay, vio = sol
    by = {}
    for t in lay.tracks:
        by[t.layer] = by.get(t.layer, 0) + abs(t.a[0] - t.b[0]) + abs(t.a[1] - t.b[1])
    tot = sum(by.values()) or 1
    nets_l2 = sorted({t.net for t in lay.tracks if t.layer == 2})
    return dict(len_mm={k: round(v / 1e6, 1) for k, v in sorted(by.items())},
                share={k: round(v / tot, 3) for k, v in sorted(by.items())}, vias=len(lay.vias),
                nets_on_inner2=nets_l2, drc=len(vio))


if __name__ == "__main__":
    name, seeds, evals, out = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
    workers = int(sys.argv[5]) if len(sys.argv) > 5 else 1
    res = []
    for stack, kw in STACKS.items():
        board, pl = BOARDS[name]()
        board = replace(board, rules=replace(board.rules, **kw))
        ref = None
        for s in range(seeds):
            ref = ref or reference_point(replace(board, rules=replace(board.rules, **STACKS["4C"])), n=12)
            cfg = GAConfig(pop=24, max_evals=evals, seed=s, eval_workers=workers, **VARIANTS["J_F+compacta70"])
            P, H = run(board, cfg, pl, ref)
            sol = best_solution(P, H)
            r = dict(board=name, stack=stack, seed=s, feasible=sol is not None, hv=H.rows[-1]["hv"],
                     best_area=H.rows[-1]["best_area"] if sol else None, feas_frac=H.rows[-1]["feas_frac"],
                     floor=P.floor, usage=usage(sol) if sol else None)
            res.append(r)
            print(json.dumps(r), flush=True)
    Path(out).write_text(json.dumps(res))
