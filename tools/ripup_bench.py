"""Compara o roteador guloso com rip-up/negociação e polimento nos MESMOS layouts.

Layouts: sementes do GA (`seed_ind`) com compactação opcional, só os legais. Mede pinos abertos,
comprimento, vias, tempo. Uso: python tools/ripup_bench.py halfbridge|inverter N [compacta_passos]
"""
import json, sys, time
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine.drc import check  # noqa: E402
from engine.ga import Problem  # noqa: E402
from engine.model import Layout  # noqa: E402
from engine.router import route  # noqa: E402
from engine.synth import make_halfbridge, make_inverter  # noqa: E402

which, n = sys.argv[1], int(sys.argv[2])
seed0 = int(sys.argv[3]) if len(sys.argv) > 3 else 0
squeeze = int(sys.argv[4]) if len(sys.argv) > 4 else 0   # passadas de compactação (layout mais apertado)
b, pl0 = make_halfbridge() if which == "halfbridge" else make_inverter()
P = Problem(b)
rows = []
cfgs = {"guloso": {}, "retries2": {"retries": 2}, "ripup40": {"ripup": 40}, "ripup40+pol2": {"ripup": 40, "polish": 2},
        "pol2": {"polish": 2}}
rng = np.random.default_rng(seed0)
tot = {k: dict(open=0, complete=0, length=0, vias=0, secs=0.0, drc=0, n=0) for k in cfgs}
t0 = time.time()
used = 0
while used < n:
    ind = P.seed_ind(rng, pl0)
    for _ in range(squeeze):
        ind = P.compact(ind, rng, 1.0, 60)
    if P.conflicts(ind):
        continue
    used += 1
    pl, order = P.placements(ind), [P.netnames[i] for i in np.argsort(ind.key)]
    for k, kw in cfgs.items():
        t = time.time()
        r = route(b, pl, order, **kw)
        d = tot[k]
        d["secs"] += time.time() - t
        d["open"] += r.open_pins
        d["complete"] += r.complete
        d["n"] += 1
        if r.complete:
            d["length"] += r.length / 1e6
            d["vias"] += len(r.vias)
            d["drc"] += len(check(b, Layout(pl, r.tracks, r.vias)))
print(json.dumps({k: {a: (round(v, 1) if isinstance(v, float) else v) for a, v in d.items()} for k, d in tot.items()}, indent=1))
print("total s", round(time.time() - t0))
