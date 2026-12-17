"""Layouts em que o rip-up (40, ordem natural) falha: quem resgata mais por tempo gasto?
Uso: ordem_resgate.py N seed0 squeeze"""
import sys, time
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine.ga import Problem  # noqa: E402
from engine.ordering import search_order  # noqa: E402
from engine.router import route  # noqa: E402
from engine.synth import make_inverter  # noqa: E402

N, seed0, sq = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
b, pl0 = make_inverter()
P = Problem(b)
rng = np.random.default_rng(seed0)
nat = [x.name for x in b.nets]
hard = []
while len(hard) < N:
    ind = P.seed_ind(rng, pl0)
    for _ in range(sq):
        ind = P.compact(ind, rng, 1.0, 60)
    if P.conflicts(ind):
        continue
    pl = P.placements(ind)
    r = route(b, pl, nat, ripup=40)
    if not r.complete:
        hard.append((pl, r.open_pins))
print(f"{N} layouts em que rip-up(40) falha; abertos iniciais médios {np.mean([h[1] for h in hard]):.1f}")
M = {"ripup200": dict(c=0, op=0, t=0.0), "ripup600": dict(c=0, op=0, t=0.0), "guiada+ripup40 (B=8)": dict(c=0, op=0, t=0.0),
     "aleatória+ripup40 (B=8)": dict(c=0, op=0, t=0.0)}
for li, (pl, _) in enumerate(hard):
    for m in M:
        t = time.time()
        if m == "ripup200":
            r = route(b, pl, nat, ripup=200)
        elif m == "ripup600":
            r = route(b, pl, nat, ripup=600)
        elif m.startswith("guiada"):
            _, r, _ = search_order(b, pl, nat, 8, np.random.default_rng(li), ripup=40)
        else:
            _, r, _ = search_order(b, pl, nat, 8, np.random.default_rng(li), ripup=40, method="random")
        M[m]["t"] += time.time() - t; M[m]["c"] += r.complete; M[m]["op"] += r.open_pins
    print("layout", li + 1, flush=True)
for m, d in M.items():
    print(f"{m:26} resgatados {d['c']}/{N}  abertos restantes {d['op']}  {d['t']/N:.1f} s/layout")
