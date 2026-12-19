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

from tools import expcache  # noqa: E402
from engine.ga import GAConfig, best_solution, reference_point, run  # noqa: E402
from engine.synth import make_chain, make_halfbridge, make_inverter  # noqa: E402

FORCE = False
MAXSEC = 3600.0                    # parada forçada por execução (s); --max-seconds altera
J = dict(mode="penalized", islands=3, stagnation=4, adaptive_sigma=True, seed_mode="mixed", compact_frac=0.7)
VARIANTS = {
    "A_base_deb": dict(mode="deb"),
    "B_penalizado": dict(mode="penalized"),
    "C_pen+resgate": dict(mode="penalized", rescue_k=2),
    "D_pen+ilhas": dict(mode="penalized", islands=3, stagnation=4, adaptive_sigma=True),
    "E_tudo": dict(mode="penalized", rescue_k=2, islands=3, stagnation=4, adaptive_sigma=True),
    # ADR-005: mantém o que aumentou diversidade (penalizado + ilhas + reinício + sigma adaptativo) e soma:
    "F_D+sementes": dict(mode="penalized", islands=3, stagnation=4, adaptive_sigma=True, seed_mode="mixed"),
    "I_F+compacta30": dict(mode="penalized", islands=3, stagnation=4, adaptive_sigma=True, seed_mode="mixed", compact_frac=0.3),
    "J_F+compacta70": dict(mode="penalized", islands=3, stagnation=4, adaptive_sigma=True, seed_mode="mixed", compact_frac=0.7),
    "K_J+ripup": dict(**{**J, "ripup": 40}),
    "M_K+rudy": dict(**{**J, "ripup": 40, "prescreen": "rudy"}),
    "N_K+rudy+over3": dict(**{**J, "ripup": 40, "prescreen": "rudy", "oversample": 3}),
    "O_K+over3": dict(**{**J, "ripup": 40, "oversample": 3}),
    "P_K+analitica40": dict(**{**J, "ripup": 40, "analytic_frac": 0.4}),
    "Q_K+analitica40+rudy": dict(**{**J, "ripup": 40, "analytic_frac": 0.4, "prescreen": "rudy"}),
    "Z_K+45graus": dict(**{**J, "ripup": 40, "diag": True}),
    "R_K+dir1": dict(**{**J, "ripup": 40, "prefdir": ("H", "V", "H"), "wrong": 1}),
    "S_K+dir2": dict(**{**J, "ripup": 40, "prefdir": ("H", "V", "H"), "wrong": 2}),
    "T_K+ordem": dict(**{**J, "ripup": 40, "order_k": 3, "order_budget": 8}),
    "U_K+ordem+sem.ordem": dict(**{**J, "ripup": 40, "order_k": 3, "order_budget": 8, "order_seeds": 0.5}),
    "V_K+sem.ordem": dict(**{**J, "ripup": 40, "order_seeds": 0.5}),
    "W_J_sem_ripup": dict(**J),
    "X_J_sem_ripup+ordem": dict(**{**J, "order_k": 3, "order_budget": 8}),
    # fatorial 2^3 sobre K (R = RUDY, A = sementes analíticas, O = sementes com ordem heurística) + baseline
    "F_RA": dict(**{**J, "ripup": 40, "prescreen": "rudy", "analytic_frac": 0.4}),
    "F_RO": dict(**{**J, "ripup": 40, "prescreen": "rudy", "order_seeds": 0.5}),
    "F_AO": dict(**{**J, "ripup": 40, "analytic_frac": 0.4, "order_seeds": 0.5}),
    "F_RAO": dict(**{**J, "ripup": 40, "prescreen": "rudy", "analytic_frac": 0.4, "order_seeds": 0.5}),
    "BASE_busca_aleatoria+compact": dict(mode="penalized", seed_mode="mixed", ripup=40, random_search=True),
    "L_J+ripup+polish": dict(**{**J, "ripup": 40, "polish": 1}),
    "G_D+nichos": dict(mode="penalized", islands=3, stagnation=4, adaptive_sigma=True, qd_frac=0.3),
    "H_D+sementes+nichos": dict(mode="penalized", islands=3, stagnation=4, adaptive_sigma=True, seed_mode="mixed", qd_frac=0.3),
}
BOARDS = {"halfbridge": lambda: make_halfbridge(), "inverter": lambda: make_inverter(), "chain8": lambda: make_chain(8)}


def one(args):
    board_name, variant, seed, evals, pop = args
    board, pl = BOARDS[board_name]()
    cfg = GAConfig(pop=pop, max_evals=evals, seed=seed, max_seconds=MAXSEC, **VARIANTS[variant])
    key = expcache.run_key(board_name, cfg)
    hit = expcache.load(key)
    if hit is not None and not FORCE:
        hit = dict(hit, variant=variant, _reuso=True)
        return hit
    ref = reference_point(board)
    t = time.time()
    first = {"e": None}

    def cb(row):
        if first["e"] is None and row["best_area"] == row["best_area"]:
            first["e"] = row["evals"]
    P, H = run(board, cfg, pl, ref, cb)
    last = H.rows[-1]
    sol = best_solution(P, H)
    out = dict(board=board_name, variant=variant, seed=seed, hv=last["hv"], best_area=last["best_area"],
                diversity=last["diversity"], coverage=last["coverage"], feas_frac=last["feas_frac"], first_feasible_eval=first["e"],
                evals=last["evals"], rescues=last["rescues"], restarts=last["restarts"],
                drc_violations=None if sol is None else len(sol[3]), floor=P.floor,
                curve=[(r["evals"], r["hv"], r["best_area"], r["diversity"], r.get("t")) for r in H.rows],
                stopped=H.stopped,
                secs=round(time.time() - t, 1))
    if not H.stopped:                  # execução interrompida por tempo não é comparável: fora do cache
        expcache.store(key, out)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--board", default="halfbridge")
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--evals", type=int, default=400)
    ap.add_argument("--pop", type=int, default=24)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--variants", default=",".join(VARIANTS))
    ap.add_argument("--force", action="store_true", help="ignora o cache")
    ap.add_argument("--seed0", type=int, default=0)
    ap.add_argument("--max-seconds", type=float, default=3600.0, help="parada forçada por execução")
    ap.add_argument("--out", default="experiments/ablation.json")
    a = ap.parse_args()
    FORCE = a.force
    MAXSEC = a.max_seconds
    jobs = [(a.board, v, s, a.evals, a.pop) for s in range(a.seed0, a.seed0 + a.seeds) for v in a.variants.split(",")]
    with Pool(a.workers) as p:
        res = p.map(one, jobs, chunksize=1)
    Path(a.out).write_text(json.dumps(res))
    reuse = sum(1 for r in res if r.get("_reuso"))
    expcache.registrar(dict(tipo="ablation", board=a.board, variantes=a.variants.split(","), seeds=[a.seed0, a.seed0 + a.seeds - 1],
                            evals=a.evals, pop=a.pop, reutilizados=reuse, total=len(res), saida=a.out))
    print(f"ok {len(res)} execuções ({reuse} reutilizadas do cache)")
