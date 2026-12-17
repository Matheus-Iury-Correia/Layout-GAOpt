"""Mede o tempo de otimização na ponte completa (35 componentes) com a configuração escolhida."""
import json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from engine.ga import GAConfig, best_solution, reference_point, run  # noqa: E402
from engine.synth import make_inverter  # noqa: E402
from tools.ablation import VARIANTS  # noqa: E402

variant, evals = sys.argv[1], int(sys.argv[2])
b, pl = make_inverter()
t = time.time()
ref = reference_point(b, n=12)
t_ref = time.time() - t
t = time.time()
P, H = run(b, GAConfig(pop=24, max_evals=evals, seed=int(sys.argv[3]) if len(sys.argv) > 3 else 0, eval_workers=2, **VARIANTS[variant]), pl, ref)
dt = time.time() - t
sol = best_solution(P, H)
print(json.dumps(dict(variant=variant, evals=P.evals, secs=round(dt, 1), secs_per_eval=round(dt / P.evals, 2),
      ref_secs=round(t_ref, 1), ref=ref, gens=H.rows[-1]["gen"], feas_frac=H.rows[-1]["feas_frac"],
      best_area=H.rows[-1]["best_area"], floor=P.floor, hv=H.rows[-1]["hv"], coverage=H.rows[-1]["coverage"],
      drc=None if sol is None else len(sol[3]))))
