"""Analisa os dados de ordem: (1) desempenho das heurísticas; (2) correlação de features com dificuldade
da rede (taxa de falha entre ordens aleatórias) e com o efeito da posição na ordem."""
import json, sys, glob
import numpy as np
from scipy.stats import spearmanr
sys.path.insert(0, ".")
from engine.ordering import FEATURES

files = sys.argv[1:] or sorted(glob.glob("experiments/ordem_*.json"))
for group, pat in (("ponte completa", "inverter"), ("meia ponte", "halfbridge")):
    data = [r for f in files if pat in f for r in json.load(open(f))]
    if not data:
        continue
    print(f"\n=== {group}: {len(data)} layouts difíceis ===")
    rnd_mean = np.mean([np.mean([x["open"] for x in r["rand"]]) for r in data])
    rnd_comp = np.mean([np.mean([x["open"] == 0 for x in r["rand"]]) for r in data])
    nat = np.mean([r["natural_open"] for r in data])
    print(f"abertos médios: ordem natural {nat:.1f} | aleatória {rnd_mean:.1f} (completa em {100*rnd_comp:.0f}% das ordens)")
    kinds = list(data[0]["heur"])
    rows = []
    for k in kinds:
        op = np.mean([r["heur"][k]["open"] for r in data]); cp = np.mean([r["heur"][k]["open"] == 0 for r in data])
        vs = np.mean([r["heur"][k]["vias"] for r in data if r["heur"][k]["open"] == 0] or [np.nan])
        rows.append((op, k, cp, vs))
    print("melhores heurísticas (abertos médios, % layouts completos, vias nos completos):")
    for op, k, cp, vs in sorted(rows)[:6]:
        print(f"  {k:14} {op:5.1f}  {100*cp:3.0f}%  {vs:6.0f}")
    print("piores:", ", ".join(f"{k} {op:.1f}" for op, k, _, _ in sorted(rows)[-3:]))
    # features
    X = {f: [] for f in FEATURES}
    fail, eff = [], []
    for r in data:
        names = list(r["feats"])
        orders = [x["order"] for x in r["rand"]]
        tot = np.array([x["open"] for x in r["rand"]], float)
        for n in names:
            for f in FEATURES:
                X[f].append(r["feats"][n][f])
            fail.append(np.mean([n in x["failed"] for x in r["rand"]]))
            pos = np.array([o.index(n) / (len(o) - 1) for o in orders])
            eff.append(spearmanr(pos, tot).statistic if tot.std() > 0 else 0.0)
    fail, eff = np.array(fail), np.nan_to_num(np.array(eff))
    print(f"redes analisadas: {len(fail)}; taxa de falha média por rede {fail.mean():.3f}")
    print(f"{'feature':14}{'~dificuldade':>14}{'~efeito posição':>17}   (Spearman; efeito>0: quanto mais tarde, pior => rede deve ir CEDO)")
    for f in FEATURES:
        x = np.array(X[f], float)
        a = spearmanr(x, fail).statistic; c = spearmanr(x, eff).statistic
        mark = " *" if abs(c) > 0.2 or abs(a) > 0.2 else ""
        print(f"{f:14}{a:14.2f}{c:17.2f}{mark}")
    print(f"dificuldade x efeito posição: {spearmanr(fail, eff).statistic:.2f}")
