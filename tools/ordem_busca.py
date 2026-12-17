"""Compara estratégias de busca de ordem (orçamento de roteamentos) em layouts fixos difíceis porém solúveis.
Uso: ordem_busca.py inverter N seed0 orcamento metodos(,) ; métodos: natural, heur, random, guided, guided_heur, ripup, guided_ripup"""
import json, sys, time
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine.ga import Problem  # noqa: E402
from engine.ordering import heuristic_order, net_features, search_order  # noqa: E402
from engine.router import route  # noqa: E402
from engine.synth import make_halfbridge, make_inverter  # noqa: E402

which, N, seed0, B = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
methods = sys.argv[5].split(",")
b, pl0 = make_halfbridge() if which == "halfbridge" else make_inverter()
P = Problem(b)
rng = np.random.default_rng(seed0)
lays = []
while len(lays) < N:
    ind = P.seed_ind(rng, pl0)
    for _ in range(int(__import__("os").environ.get("SQ", 2 if which == "inverter" else 4))):
        ind = P.compact(ind, rng, 1.0, 60)
    if P.conflicts(ind):
        continue
    pl = P.placements(ind)
    nat = [n.name for n in b.nets]
    if route(b, pl, nat).complete:
        continue
    lays.append(pl)
res = {m: dict(complete=0, opens=0, used=0, secs=0.0) for m in methods}
for li, pl in enumerate(lays):
    nat = [n.name for n in b.nets]
    feats = net_features(b, pl)
    hz = heuristic_order(b, feats, "min_gap+")
    for m in methods:
        r_ = np.random.default_rng(1000 + li)
        t = time.time()
        if m == "natural":
            r, used = route(b, pl, nat), 1
        elif m == "heur":
            r, used = route(b, pl, hz), 1
        elif m == "ripup":
            r, used = route(b, pl, nat, ripup=40), 1
        elif m == "random":
            _, r, used = search_order(b, pl, nat, B, r_, method="random")
        elif m == "guided":
            _, r, used = search_order(b, pl, nat, B, r_)
        elif m == "guided_heur":
            _, r, used = search_order(b, pl, hz, B, r_)
        elif m == "guided_ripup":
            _, r, used = search_order(b, pl, hz, B, r_, ripup=40)
        d = res[m]
        d["complete"] += r.complete; d["opens"] += r.open_pins; d["used"] += used; d["secs"] += time.time() - t
    print(f"layout {li+1}/{N}", flush=True)
print(json.dumps({m: dict(completos=f"{d['complete']}/{N}", abertos_medios=round(d["opens"] / N, 2), roteamentos_medios=round(d["used"] / N, 1),
                          seg_medios=round(d["secs"] / N, 1)) for m, d in res.items()}, indent=1))
