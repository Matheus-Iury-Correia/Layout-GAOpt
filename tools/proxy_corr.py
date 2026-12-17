"""Quanto cada estimativa barata prevê do resultado do roteamento? Correlação de Spearman em layouts apertados.
Uso: python tools/proxy_corr.py inverter|halfbridge N [squeeze]"""
import json, sys, time
from pathlib import Path
import numpy as np
from scipy.stats import spearmanr
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine.ga import Problem  # noqa: E402
from engine.router import route  # noqa: E402
from engine.synth import make_halfbridge, make_inverter  # noqa: E402

which, n = sys.argv[1], int(sys.argv[2])
sq = int(sys.argv[3]) if len(sys.argv) > 3 else 2
b, pl0 = make_halfbridge() if which == "halfbridge" else make_inverter()
P = Problem(b)
rng = np.random.default_rng(11)
rows = []
while len(rows) < n:
    ind = P.seed_ind(rng, pl0)
    for _ in range(int(rng.integers(0, sq + 1))):
        ind = P.compact(ind, rng, float(rng.uniform(0.3, 1.0)), 60)
    if P.conflicts(ind):
        continue
    area, hp, cg = P.proxy(ind, cong=True)
    pl, order = P.placements(ind), [P.netnames[i] for i in np.argsort(ind.key)]
    g = route(b, pl, order)
    r = route(b, pl, order, ripup=40)
    rows.append((area, hp, cg, area * hp, g.open_pins, r.open_pins, r.length / 1e6 if r.complete else np.nan, r.ripups))
A = np.array(rows, float)
names = ["area", "hpwl", "rudy", "area*hpwl"]
targets = {"abertos_guloso": 4, "abertos_ripup": 5, "tentativas_ripup": 7}
print(f"{n} layouts; guloso incompleto em {int((A[:,4]>0).sum())}, ripup incompleto em {int((A[:,5]>0).sum())}")
for tn, ti in targets.items():
    print(tn, {nm: round(float(spearmanr(A[:, k], A[:, ti]).statistic), 2) for k, nm in enumerate(names)})
# parcial: o RUDY explica o que área×HPWL não explica? (resíduo por postos)
from scipy.stats import rankdata
def resid(y, x):
    ry, rx = rankdata(y), rankdata(x)
    c = np.polyfit(rx, ry, 1)
    return ry - np.polyval(c, rx)
for tn, ti in targets.items():
    print("parcial RUDY | area*hpwl,", tn, round(float(spearmanr(resid(A[:, 2], A[:, 3]), resid(A[:, ti], A[:, 3])).statistic), 2))
