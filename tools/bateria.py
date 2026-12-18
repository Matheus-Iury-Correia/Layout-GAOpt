"""Bateria completa de experimentos: retomável, com parada forçada e relatório.

  python tools/bateria.py run    --nome completa --seg 540     # roda o que falta por até 540 s e para (repetir até acabar)
  python tools/bateria.py status --nome completa
  python tools/bateria.py report --nome completa               # experiments/bateria_<nome>.md e .json

Garantias de parada: (1) cada execução do GA tem `max_seconds` (padrão 3600 s, relógio); (2) cada chamada de `run`
só lança novas execuções enquanto houver orçamento `--seg`; (3) o tempo acumulado da bateria é limitado por
`--teto-total` (padrão 4 h): depois disso `run` se recusa a continuar. Resultados vêm do cache de execuções
(`tools/expcache.py`), então interrupções não perdem trabalho.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict
from multiprocessing import Pool
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tools import ablation, expcache  # noqa: E402
from engine.ga import GAConfig  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
BASE = "K_J+ripup"
FATORIAL = {"K_J+ripup": (0, 0, 0), "M_K+rudy": (1, 0, 0), "P_K+analitica40": (0, 1, 0), "V_K+sem.ordem": (0, 0, 1),
            "F_RA": (1, 1, 0), "F_RO": (1, 0, 1), "F_AO": (0, 1, 1), "F_RAO": (1, 1, 1)}
PLANOS = {
    "completa": [
        # (placa, variantes, nº de sementes, avaliações, população)
        ("inverter", list(FATORIAL) + ["W_J_sem_ripup", "BASE_busca_aleatoria+compact"], 5, 450, 24),
        ("halfbridge", list(FATORIAL) + ["W_J_sem_ripup", "BASE_busca_aleatoria+compact"], 8, 800, 24),
    ],
    "rapida": [("halfbridge", ["K_J+ripup", "M_K+rudy", "BASE_busca_aleatoria+compact"], 2, 120, 12)],
}


def jobs(nome):
    return [(b, v, s, e, p) for (b, vs, ns, e, p) in PLANOS[nome] for s in range(ns) for v in vs]


def key_of(job):
    b, v, s, e, p = job
    cfg = GAConfig(pop=p, max_evals=e, seed=s, **ablation.VARIANTS[v])
    return expcache.run_key(b, cfg)


def estado_path(nome):
    return ROOT / "experiments" / f"bateria_{nome}_estado.json"


def ler_estado(nome):
    f = estado_path(nome)
    return json.loads(f.read_text()) if f.exists() else {"segundos": 0.0, "invocacoes": 0}


def cmd_status(nome):
    js = jobs(nome)
    feitos = [j for j in js if expcache.load(key_of(j)) is not None]
    est = ler_estado(nome)
    print(f"bateria '{nome}': {len(feitos)}/{len(js)} execuções prontas; tempo acumulado {est['segundos']/60:.0f} min em {est['invocacoes']} chamadas")
    for (b, vs, ns, e, p) in PLANOS[nome]:
        for v in vs:
            n = sum(1 for s in range(ns) if expcache.load(key_of((b, v, s, e, p))) is not None)
            print(f"  {b:11} {v:30} {n}/{ns}")


def estimativa(j):
    """Segundos esperados (2 execuções simultâneas em 2 núcleos): medidos na bateria rápida e nos primeiros blocos."""
    b, v, s, e, p = j
    por_aval = 0.40 if b == "inverter" else 0.11
    return por_aval * e * (2.9 if "BASE" in v else 1.15)


def cmd_run(nome, seg, teto_total_h, workers, max_seconds):
    est = ler_estado(nome)
    if est["segundos"] > teto_total_h * 3600:
        sys.exit(f"PARADA: tempo acumulado {est['segundos']/3600:.1f} h excede o teto {teto_total_h} h; aumente --teto-total se quiser continuar")
    ablation.MAXSEC = max_seconds
    pend = [j for j in jobs(nome) if expcache.load(key_of(j)) is None]
    if not pend:
        print("nada pendente")
        return
    pend.sort(key=lambda j: ("BASE" in j[1], j[0] != "inverter", j[2]))     # baselines por último e em pares
    t0 = time.time()
    feitos = 0
    with Pool(workers) as pool:
        i = 0
        while i < len(pend):
            lote = pend[i:i + workers]
            if time.time() - t0 + max(estimativa(j) for j in lote) > seg:
                break                                    # o lote não cabe no orçamento deste bloco
            i += workers
            for r in pool.map(ablation.one, lote, chunksize=1):
                feitos += 1
                print(f"  {r['board']:10} {r['variant']:28} semente {r['seed']}: HV {r['hv']:.3f} área {r['best_area']:.0f} "
                      f"({r['secs']:.0f}s){' PARADA FORÇADA' if r.get('stopped') else ''}", flush=True)
    dt = time.time() - t0
    est["segundos"] += dt
    est["invocacoes"] += 1
    estado_path(nome).write_text(json.dumps(est))
    print(f"{feitos} execuções nesta chamada ({dt:.0f}s); faltam {len(pend) - feitos}")


# ---------------- relatório ----------------
def holm(ps):
    idx = np.argsort(ps)
    out = np.empty(len(ps))
    run = 0.0
    for rank, i in enumerate(idx):
        run = max(run, (len(ps) - rank) * ps[i])
        out[i] = min(1.0, run)
    return out


def hv_at(curve, frac, total):
    pts = [c for c in curve if c[0] <= frac * total] or curve[:1]
    return pts[-1][1]


def cmd_report(nome):
    from scipy.stats import wilcoxon
    meta = dict(commit=expcache.commit(), engine=expcache.engine_hash(), data=time.strftime("%Y-%m-%d %H:%M"))
    L = [f"# Relatório da bateria `{nome}`", "", f"Gerado em {meta['data']} · commit {meta['commit']} · engine {meta['engine']}", ""]
    raw = []
    for (b, vs, ns, e, p) in PLANOS[nome]:
        R = {v: [] for v in vs}
        for v in vs:
            for s in range(ns):
                r = expcache.load(key_of((b, v, s, e, p)))
                if r is not None:
                    R[v].append(dict(r, variant=v, seed=s))
        raw += [r for v in R for r in R[v]]
        L += [f"## {b}: {e} avaliações, {ns} sementes planejadas", ""]
        L += ["| variante | n | HV médio ± dp | HV mediana | área média (mm²) | área mín | diversidade | factíveis | tempo médio (s) | DRC | paradas |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
        for v in vs:
            rs = R[v]
            if not rs:
                L.append(f"| {v} | 0 | — | — | — | — | — | — | — | — | — |")
                continue
            hv = np.array([r["hv"] for r in rs]); ar = np.array([r["best_area"] for r in rs])
            L.append(f"| {v} | {len(rs)} | {hv.mean():.3f} ± {hv.std():.3f} | {np.median(hv):.3f} | {ar.mean():.0f} | {ar.min():.0f} | "
                     f"{np.mean([r['diversity'] for r in rs]):.2f} | {100*np.mean([r['feas_frac'] for r in rs]):.0f}% | "
                     f"{np.mean([r['secs'] for r in rs]):.0f} | {sum((r['drc_violations'] or 0) for r in rs)} | {sum(1 for r in rs if r.get('stopped'))} |")
        base = {r["seed"]: r for r in R.get(BASE, [])}
        rows = []
        for v in vs:
            if v == BASE:
                continue
            pares = [(base[r["seed"]], r) for r in R[v] if r["seed"] in base]
            if len(pares) < 3:
                continue
            d_hv = np.array([x["hv"] - y["hv"] for y, x in pares]); d_ar = np.array([x["best_area"] - y["best_area"] for y, x in pares])

            def pv(d, alt):
                try:
                    return float(wilcoxon(d, alternative=alt).pvalue) if np.any(d != 0) else 1.0
                except ValueError:
                    return 1.0
            rows.append((v, len(pares), d_hv.mean(), int((d_hv > 0).sum()), pv(d_hv, "two-sided"), d_ar.mean(), int((d_ar < 0).sum()), pv(d_ar, "two-sided")))
        if rows:
            ph, pa = holm([r[4] for r in rows]), holm([r[7] for r in rows])
            L += ["", f"### Comparação pareada contra `{BASE}` (mesmas sementes; Wilcoxon bilateral; p ajustado por Holm)", "",
                  "| variante | pares | ΔHV médio | sementes melhores (HV) | p HV (Holm) | Δárea média (mm²) | sementes melhores (área) | p área (Holm) |", "|---|---|---|---|---|---|---|---|"]
            for k, r in enumerate(rows):
                L.append(f"| {r[0]} | {r[1]} | {r[2]:+.3f} | {r[3]}/{r[1]} | {ph[k]:.3f} | {r[5]:+.0f} | {r[6]}/{r[1]} | {pa[k]:.3f} |")
        # fatorial: efeitos principais com bloco por semente
        pts = [(FATORIAL[v], r) for v in FATORIAL if v in R for r in R[v]]
        seeds = sorted({r["seed"] for _, r in pts})
        full = [s for s in seeds if all(v in R and any(r["seed"] == s for r in R[v]) for v in FATORIAL)]
        if len(full) >= 3:
            for met, nm in (("hv", "HV"), ("best_area", "área")):
                X, y = [], []
                for s in full:
                    vals = [(f, next(r for r in R[v] if r["seed"] == s)[met]) for v, f in FATORIAL.items()]
                    m = np.mean([x[1] for x in vals])
                    for f, val in vals:
                        X.append([1, *f]); y.append(val - m)
                X, y = np.array(X, float), np.array(y)
                beta, *_ = np.linalg.lstsq(X, y, rcond=None)
                res = y - X @ beta; dof = max(len(y) - len(full) - 3, 1)
                se = np.sqrt(np.diag(np.linalg.pinv(X.T @ X)) * (res @ res) / dof)
                L += ["", f"**Efeitos principais no {nm}** (fatorial 2³ com bloco por semente, {len(full)} sementes completas): " +
                      "; ".join(f"{n} = {beta[1+i]:+.3f} (t = {beta[1+i]/se[1+i]:+.1f})" if met == "hv" else f"{n} = {beta[1+i]:+.0f} mm² (t = {beta[1+i]/se[1+i]:+.1f})"
                                for i, n in enumerate(["RUDY", "sementes analíticas", "sementes com ordem"])) + ". |t| > 2 sugere efeito real."]
        # convergência
        L += ["", "### Convergência (HV médio em frações do orçamento)", "", "| variante | 25 % | 50 % | 75 % | 100 % |", "|---|---|---|---|---|"]
        for v in vs:
            if R[v]:
                L.append(f"| {v} | " + " | ".join(f"{np.mean([hv_at(r['curve'], f, e) for r in R[v]]):.3f}" for f in (0.25, 0.5, 0.75, 1.0)) + " |")
        L.append("")
    out_json = ROOT / "experiments" / f"bateria_{nome}.json"
    out_json.write_text(json.dumps(dict(meta=meta, resultados=raw)))
    (ROOT / "experiments" / f"bateria_{nome}.md").write_text("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "status", "report"])
    ap.add_argument("--nome", default="completa")
    ap.add_argument("--seg", type=float, default=540, help="orçamento de relógio desta chamada (s)")
    ap.add_argument("--teto-total", type=float, default=4.0, help="teto de horas acumuladas da bateria")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--max-seconds", type=float, default=3600.0, help="parada forçada por execução do GA (s)")
    a = ap.parse_args()
    {"run": lambda: cmd_run(a.nome, a.seg, a.teto_total, a.workers, a.max_seconds), "status": lambda: cmd_status(a.nome),
     "report": lambda: cmd_report(a.nome)}[a.cmd]()
