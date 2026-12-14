"""Resumo estatístico do ablation: mediana, Mann-Whitney contra A_base_deb com Bonferroni."""
import json
import sys
from collections import defaultdict

import numpy as np
from scipy.stats import mannwhitneyu

res = json.load(open(sys.argv[1]))
by = defaultdict(list)
for r in res:
    by[r["variant"]].append(r)
base = "A_base_deb"
names = sorted(by)
m = len(names) - 1
print(f"{'variante':16}{'HV med':>8}{'área*':>9}{'diver.':>8}{'factível%':>10}{'1ª fact.':>9}{'resg ok/tent':>14}{'DRC':>5}{'p(HV)':>9}")
for v in names:
    rs = by[v]
    hv = [r["hv"] for r in rs]
    ar = [r["best_area"] for r in rs if r["best_area"] == r["best_area"]]
    p = ""
    if v != base:
        p = f"{min(1.0, mannwhitneyu(hv, [r['hv'] for r in by[base]], alternative='greater').pvalue * m):.3f}"
    ok = sum(r["rescues"]["ok"] for r in rs)
    tr = sum(r["rescues"]["tried"] for r in rs)
    ff = [r["first_feasible_eval"] for r in rs if r["first_feasible_eval"]]
    print(f"{v:16}{np.median(hv):8.3f}{np.median(ar):9.1f}{np.median([r['diversity'] for r in rs]):8.2f}"
          f"{100*np.median([r['feas_frac'] for r in rs]):10.0f}{(np.median(ff) if ff else float('nan')):9.0f}"
          f"{f'{ok}/{tr}':>14}{sum((r['drc_violations'] or 0) for r in rs):5d}{p:>9}")
print("área* = mediana da melhor área factível (mm²); piso =", round(res[0]["floor"], 1), "mm²")
