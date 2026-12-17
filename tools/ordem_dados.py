"""Coleta: em layouts fixos apertados (guloso com ordem natural falha, rip-up resolve), roteia muitas ordens
(heurísticas e aleatórias) e grava pinos abertos e redes que falharam. Uso: ordem_dados.py inverter|halfbridge N seed0 [squeeze]"""
import json, sys, time
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine.ga import Problem  # noqa: E402
from engine.ordering import FEATURES, heuristic_order, net_features  # noqa: E402
from engine.router import route  # noqa: E402
from engine.synth import make_halfbridge, make_inverter  # noqa: E402

which, N, seed0 = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
sq = int(sys.argv[4]) if len(sys.argv) > 4 else 2
NR = 40
b, pl0 = make_halfbridge() if which == "halfbridge" else make_inverter()
P = Problem(b)
rng = np.random.default_rng(seed0)
out = []
t0 = time.time()
tries = 0
while len(out) < N and tries < 400:
    tries += 1
    ind = P.seed_ind(rng, pl0)
    for _ in range(sq):
        ind = P.compact(ind, rng, 1.0, 60)
    if P.conflicts(ind):
        continue
    pl = P.placements(ind)
    nat = [n.name for n in b.nets]
    g = route(b, pl, nat)
    if g.complete or not route(b, pl, nat, ripup=40).complete:      # só layouts difíceis porém solúveis
        continue
    feats = net_features(b, pl)
    rec = dict(natural_open=g.open_pins, natural_failed=g.open_nets, feats=feats, heur={}, rand=[])
    kinds = ["natural", "score"] + [f"{f}{d}" for f in FEATURES for d in "+-"]
    for k in kinds:
        o = heuristic_order(b, feats, k)
        r = route(b, pl, o)
        rec["heur"][k] = dict(open=r.open_pins, failed=r.open_nets, length=r.length / 1e6, vias=len(r.vias))
    for _ in range(NR):
        o = list(rng.permutation(nat))
        r = route(b, pl, o)
        rec["rand"].append(dict(order=o, open=r.open_pins, failed=r.open_nets))
    out.append(rec)
    print(f"layout {len(out)}/{N} natural abertos {g.open_pins}  t={time.time()-t0:.0f}s", flush=True)
Path(f"experiments/ordem_{which}_{seed0}.json").write_text(json.dumps(out))
