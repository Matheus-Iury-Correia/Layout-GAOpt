"""Experimento: congelar componentes ajuda ou atrapalha a convergência do GA? (T-044)

  python tools/congelar_exp.py run --seeds 6 --evals 600 [--board halfbridge] [--so livre,F1c]
  python tools/congelar_exp.py report

Cenários (aplicados pelas edições de cenário de app/netlist.py, como a interface faz):
  livre   nada travado
  F1c     Q1 travado no centro
  F1e     Q1 travado perto de um canto (caso adverso)
  F2c     Q1 e Q2 lado a lado, mesma rotação, folga de courtyard de 1,5 mm, no centro
  F2e     o mesmo par perto de um canto
O ponto de referência do hipervolume é o da placa livre (comparável entre cenários). Resultados em
experiments/congelar_<placa>.json (por cenário e semente; retomável).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import boards as B  # noqa: E402
from app import netlist as NL  # noqa: E402
from engine.ga import GAConfig, reference_point, run  # noqa: E402
from engine.model import Placement, courtyard  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
GAP_MM = 1.5
PLACA = "halfbridge"
# par de chaves por placa: (Q alto, Q baixo)
CHAVES = {"halfbridge": ("Q1", "Q2"), "inverter": ("QHA", "QLA")}


def edicao(board, nome: str, rot: int = 0) -> dict:
    """Monta a edição de cenário (place + lock + notes) do cenário `nome`."""
    if nome == "livre":
        return {}
    q1, q2 = CHAVES[PLACA]
    reg = board.region
    c1 = next(c for c in board.components if c.ref == q1)
    r1 = courtyard(board, c1, Placement(0, 0, rot, 0))
    w = r1.x1 - r1.x0
    cx, cy = (0, 0) if nome.endswith("c") else (reg.x0 + (reg.x1 - reg.x0) // 6, reg.y0 + (reg.y1 - reg.y0) // 6)
    mm = lambda v: v / 1e6  # noqa: E731
    if nome.startswith("F1"):
        return {"place": [{"ref": q1, "x": mm(cx), "y": mm(cy), "rot": rot}], "lock": [q1],
                "notes": {q1: "experimento: chave travada"}}
    passo = w + int(GAP_MM * 1e6)                      # courtyards separados por GAP_MM
    return {"place": [{"ref": q1, "x": mm(cx), "y": mm(cy), "rot": rot}, {"ref": q2, "x": mm(cx + passo), "y": mm(cy), "rot": rot}],
            "lock": [q1, q2], "notes": {q1: "experimento: par travado", q2: "experimento: par travado"}}


def uma(args):
    global PLACA
    placa, nome, seed, evals, pop = args
    PLACA = placa
    board, initial = B.load(placa)
    ref = reference_point(board)                       # da placa livre
    b2, init2, rep = NL.apply_netlist(board, initial, edicao(board, nome))
    cfg = GAConfig.recommended(pop=pop, max_evals=evals, seed=seed, max_seconds=900)
    t = time.time()
    first = {"e": None}

    def cb(row):
        if first["e"] is None and row["best_area"] == row["best_area"]:
            first["e"] = row["evals"]
    P, H = run(b2, cfg, init2, ref, cb)
    last = H.rows[-1]
    best = min(H.archive, key=lambda a: (a[0], a[1])) if H.archive else None
    return dict(cenario=nome, seed=seed, hv=last["hv"], best_area=last["best_area"], feas_frac=last["feas_frac"],
                first_feasible_eval=first["e"], n_front=len(H.archive), length=None if best is None else best[1],
                vias=None if best is None else best[2], evals=last["evals"], stopped=H.stopped, secs=round(time.time() - t, 1),
                curve=[(r["evals"], r["hv"]) for r in H.rows])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "report"])
    ap.add_argument("--board", default="halfbridge")
    ap.add_argument("--seeds", type=int, default=6)
    ap.add_argument("--evals", type=int, default=600)
    ap.add_argument("--pop", type=int, default=24)
    ap.add_argument("--so", default="livre,F1c,F1e,F2c,F2e")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--seg", type=float, default=520, help="orçamento de relógio por chamada (retomável)")
    a = ap.parse_args()
    out = ROOT / "experiments" / f"congelar_{a.board}.json"
    out.parent.mkdir(exist_ok=True)
    done = json.loads(out.read_text()) if out.exists() else []
    if a.cmd == "run":
        have = {(d["cenario"], d["seed"]) for d in done if d["evals"] >= a.evals - a.pop}
        jobs = [(a.board, n, s, a.evals, a.pop) for s in range(a.seeds) for n in a.so.split(",") if (n, s) not in have]
        t0 = time.time()
        with Pool(a.workers) as p:
            for r in p.imap_unordered(uma, jobs, chunksize=1):
                done = [d for d in done if (d["cenario"], d["seed"]) != (r["cenario"], r["seed"])] + [r]
                out.write_text(json.dumps(done))
                print(r["cenario"], r["seed"], round(r["hv"], 4), r["best_area"], r["secs"], flush=True)
                if time.time() - t0 > a.seg:
                    p.terminate()
                    print("orçamento de tempo esgotado: rode de novo para continuar")
                    break
    import statistics as st
    print("cenário | n | hv médio | área melhor (média) | viáveis % | 1ª viável (aval.) | vias | comp.")
    for n in a.so.split(","):
        rs = [d for d in done if d["cenario"] == n]
        if not rs:
            continue
        f = lambda k: [d[k] for d in rs if d[k] is not None]  # noqa: E731
        m = lambda k: round(st.mean(f(k)), 3) if f(k) else None  # noqa: E731
        print(n, len(rs), m("hv"), m("best_area"), round(100 * st.mean(f("feas_frac")), 1), m("first_feasible_eval"), m("vias"), m("length"))


if __name__ == "__main__":
    main()
