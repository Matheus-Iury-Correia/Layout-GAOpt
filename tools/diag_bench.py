"""Custo e ganho do roteamento a 45°: mesmos layouts e mesma ordem, ortogonal × diagonal (pareado).
uso: python tools/diag_bench.py --board inverter --n 16 --ripup 40 --out experiments/diag_bench_inverter.json"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine.drc import check  # noqa: E402
from engine.ga import Problem  # noqa: E402
from engine.model import Layout  # noqa: E402
from engine.router import route  # noqa: E402
from engine.synth import make_chain, make_halfbridge, make_inverter  # noqa: E402

BOARDS = {"halfbridge": make_halfbridge, "inverter": make_inverter, "chain20": lambda: make_chain(20)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--board", default="halfbridge")
    ap.add_argument("--n", type=int, default=16)
    ap.add_argument("--ripup", type=int, default=40)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    b, init = BOARDS[a.board]()
    P = Problem(b)
    rng = np.random.default_rng(a.seed)
    rows = []
    for k in range(a.n):
        ind = P.seed_ind(rng, init)
        if P.conflicts(ind):
            continue
        pl = P.placements(ind)
        order = [n.name for n in b.nets]
        row = {"k": k}
        for dg in (False, True):
            t = time.time()
            r = route(b, pl, order, ripup=a.ripup, diag=dg)
            dt = time.time() - t
            v = check(b, Layout(pl, list(r.tracks), list(r.vias)))
            nd = sum(1 for x in r.tracks if x.a[0] != x.b[0] and x.a[1] != x.b[1])
            row["diag" if dg else "orto"] = dict(t=round(dt, 3), open=r.open_pins, complete=r.complete, length=r.length / 1e6,
                                                  vias=len(r.vias), exp=r.expansions, tracks=len(r.tracks), diag_tracks=nd,
                                                  violations=len([x for x in v if x.kind != "open"]))
        rows.append(row)
    def agg(key, f):
        o = [f(r["orto"]) for r in rows]
        d = [f(r["diag"]) for r in rows]
        return float(np.mean(o)), float(np.mean(d))
    both = [r for r in rows if r["orto"]["complete"] and r["diag"]["complete"]]
    out = dict(board=a.board, n=len(rows), ripup=a.ripup, n_both_complete=len(both),
               complete=(sum(r["orto"]["complete"] for r in rows), sum(r["diag"]["complete"] for r in rows)),
               time_mean=agg("t", lambda x: x["t"]), expansions_mean=agg("e", lambda x: x["exp"]),
               violations_total=(sum(r["orto"]["violations"] for r in rows), sum(r["diag"]["violations"] for r in rows)),
               rows=rows)
    if both:
        out["length_ratio"] = float(np.mean([r["diag"]["length"] / r["orto"]["length"] for r in both]))
        out["vias_ratio"] = float(np.mean([r["diag"]["vias"] / max(r["orto"]["vias"], 1) for r in both]))
        out["tracks_ratio"] = float(np.mean([r["diag"]["tracks"] / r["orto"]["tracks"] for r in both]))
        out["diag_share"] = float(np.mean([r["diag"]["diag_tracks"] / r["diag"]["tracks"] for r in both]))
    out["time_ratio"] = out["time_mean"][1] / out["time_mean"][0]
    s = {k: v for k, v in out.items() if k != "rows"}
    print(json.dumps(s, indent=1))
    if a.out:
        Path(a.out).write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
