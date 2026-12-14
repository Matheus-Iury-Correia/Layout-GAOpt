"""Compara variantes do GA com o mesmo orçamento de chamadas ao roteador.

uso: python tools/ablation.py --board halfbridge --seeds 5 --evals 400 --out experiments/ablation_halfbridge.json
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict, replace
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine.ga import GAConfig, best_solution, reference_point, run  # noqa: E402
from engine.synth import make_chain, make_halfbridge  # noqa: E402

VARIANTS = {
    "A_base_deb": dict(mode="deb"),
    "B_penalizado": dict(mode="penalized"),
    "C_pen+resgate": dict(mode="penalized", rescue_k=2),
    "D_pen+ilhas": dict(mode="penalized", islands=3, stagnation=4, adaptive_sigma=True),
    "E_tudo": dict(mode="penalized", rescue_k=2, islands=3, stagnation=4, adaptive_sigma=True),
    # ADR-005: mantém o que aumentou diversidade (penalizado + ilhas + reinício + sigma adaptativo) e soma:
    "F_D+sementes": dict(mode="penalized", islands=3, stagnation=4, adaptive_sigma=True, seed_mode="mixed"),
    "G_D+nichos": dict(mode="penalized", islands=3, stagnation=4, adaptive_sigma=True, qd_frac=0.3),
    "H_D+sementes+nichos": dict(mode="penalized", islands=3, stagnation=4, adaptive_sigma=True, seed_mode="mixed", qd_frac=0.3),
}
BOARDS = {"halfbridge": lambda: make_halfbridge(), "chain8": lambda: make_chain(8)}


def one(args):
    board_name, variant, seed, evals, pop = args
    board, pl = BOARDS[board_name]()
    ref = reference_point(board)
    cfg = GAConfig(pop=pop, max_evals=evals, seed=seed, **VARIANTS[variant])
    t = time.time()
    first = {"e": None}

    def cb(row):
        if first["e"] is None and row["best_area"] == row["best_area"]:
            first["e"] = row["evals"]
    P, H = run(board, cfg, pl, ref, cb)
    last = H.rows[-1]
    sol = best_solution(P, H)
    return dict(board=board_name, variant=variant, seed=seed, hv=last["hv"], best_area=last["best_area"],
                diversity=last["diversity"], coverage=last["coverage"], feas_frac=last["feas_frac"], first_feasible_eval=first["e"],
                evals=last["evals"], rescues=last["rescues"], restarts=last["restarts"],
                drc_violations=None if sol is None else len(sol[3]), floor=P.floor,
                curve=[(r["evals"], r["hv"], r["best_area"], r["diversity"]) for r in H.rows],
                secs=round(time.time() - t, 1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--board", default="halfbridge")
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--evals", type=int, default=400)
    ap.add_argument("--pop", type=int, default=24)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--variants", default=",".join(VARIANTS))
    ap.add_argument("--seed0", type=int, default=0)
    ap.add_argument("--out", default="experiments/ablation.json")
    a = ap.parse_args()
    jobs = [(a.board, v, s, a.evals, a.pop) for s in range(a.seed0, a.seed0 + a.seeds) for v in a.variants.split(",")]
    with Pool(a.workers) as p:
        res = p.map(one, jobs, chunksize=1)
    Path(a.out).write_text(json.dumps(res))
    print("ok", len(res))
