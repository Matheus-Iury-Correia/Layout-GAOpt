"""Efeito da ordem inicial sobre o rip-up: completude, tentativas de rip-up e tempo, em layouts apertados."""
import sys, time, os
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine.ga import Problem  # noqa: E402
from engine.ordering import heuristic_order, net_features  # noqa: E402
from engine.router import route  # noqa: E402
from engine.synth import make_inverter  # noqa: E402

N, seed0, sq, budget = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
b, pl0 = make_inverter()
P = Problem(b)
rng = np.random.default_rng(seed0)
kinds = ["natural", "min_gap+", "pins-", "power-", "score", "mean_gap+", "hpwl+", "hpwl-"]
st = {k: dict(c=0, op=0, rip=0, t=0.0, vias=0, ln=0.0) for k in kinds}
st["aleatoria"] = dict(c=0, op=0, rip=0, t=0.0, vias=0, ln=0.0)
n = 0
while n < N:
    ind = P.seed_ind(rng, pl0)
    for _ in range(sq):
        ind = P.compact(ind, rng, 1.0, 60)
    if P.conflicts(ind):
        continue
    pl = P.placements(ind)
    nat = [x.name for x in b.nets]
    if route(b, pl, nat).complete:
        continue
    n += 1
    feats = net_features(b, pl)
    for k in kinds + ["aleatoria"]:
        o = list(rng.permutation(nat)) if k == "aleatoria" else heuristic_order(b, feats, k)
        t = time.time()
        r = route(b, pl, o, ripup=budget)
        d = st[k]
        d["t"] += time.time() - t; d["op"] += r.open_pins; d["rip"] += r.ripups; d["c"] += r.complete
        if r.complete:
            d["vias"] += len(r.vias); d["ln"] += r.length / 1e6
print(f"{N} layouts apertados (natural falha), rip-up={budget}")
print(f"{'ordem inicial':12}{'completos':>10}{'abertos':>9}{'tent.rip-up':>13}{'seg':>7}{'vias/compl':>12}{'comp/compl':>12}")
for k, d in sorted(st.items(), key=lambda kv: (-kv[1]["c"], kv[1]["rip"])):
    c = max(d["c"], 1)
    print(f"{k:12}{d['c']:>7}/{N}{d['op']:9d}{d['rip']/N:13.1f}{d['t']/N:7.1f}{d['vias']/c:12.0f}{d['ln']/c:12.0f}")
