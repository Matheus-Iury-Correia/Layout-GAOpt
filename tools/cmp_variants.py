"""Compara variantes contra uma base (Mann-Whitney unilateral em HV e área). Uso: cmp_variants.py arquivo.json base"""
import json, sys
from collections import defaultdict
import numpy as np
from scipy.stats import mannwhitneyu
res = json.load(open(sys.argv[1])); base = sys.argv[2]; by = defaultdict(list)
for r in res: by[r["variant"]].append(r)
for v, rs in sorted(by.items()):
    hv = [r["hv"] for r in rs]; ar = [r["best_area"] for r in rs]
    ph = mannwhitneyu(hv, [r["hv"] for r in by[base]], alternative="greater").pvalue if v != base else float("nan")
    pa = mannwhitneyu(ar, [r["best_area"] for r in by[base]], alternative="less").pvalue if v != base else float("nan")
    print(f"{v:18} HV {np.median(hv):.3f} (p {ph:.3f})  área {np.median(ar):6.1f} (p {pa:.3f})  div {np.median([r['diversity'] for r in rs]):.2f}  "
          f"factível {100*np.median([r['feas_frac'] for r in rs]):.0f}%  DRC {sum((r['drc_violations'] or 0) for r in rs)}")
