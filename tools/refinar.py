"""Mede o refino R4 nas soluções do arquivo de Pareto de uma execução do GA.
Uso: python tools/refinar.py halfbridge|inverter evals seed"""
import sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine.cleanup import refine  # noqa: E402
from engine.drc import check  # noqa: E402
from engine.ga import GAConfig, reference_point, run  # noqa: E402
from engine.model import Layout  # noqa: E402
from engine.synth import make_halfbridge, make_inverter  # noqa: E402
from tools.ablation import VARIANTS  # noqa: E402

which, evals, seed = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
b, pl0 = make_halfbridge() if which == "halfbridge" else make_inverter()
ref = reference_point(b, n=12)
P, H = run(b, GAConfig(pop=24, max_evals=evals, seed=seed, eval_workers=2, **VARIANTS["K_J+ripup"]), pl0, ref)
arch = H.archive
print(f"arquivo: {len(arch)} soluções")
dl = dv = n = bad = 0
tl = tv = 0
for _a, _l, _v, ind in arch:
    ev = ind.ev
    pl = P.placements(ind)
    order = [P.netnames[i] for i in np.argsort(ind.key)]
    out = refine(b, pl, order)
    L0, V0 = ev.length, ev.vias
    if out is None:
        continue
    r, tr, vi = out
    L1 = sum(abs(t.a[0] - t.b[0]) + abs(t.a[1] - t.b[1]) for t in tr) / 1e6
    V1 = len(vi)
    bad += len(check(b, Layout(pl, tr, vi)))
    n += 1
    tl += L0; tv += V0
    dl += L0 - L1; dv += V0 - V1
print(f"refinadas {n}/{len(arch)}: comprimento {tl:.0f} -> {tl-dl:.0f} mm ({100*dl/max(tl,1):.1f}%), vias {tv} -> {tv-dv} ({100*dv/max(tv,1):.1f}%), DRC {bad}")
