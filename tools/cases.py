"""Bateria de CASOS (estados de instância): cada caso é um JSON com placa + cenário (regras/netlist) + parâmetros do GA.
`run_case` aplica o cenário, valida invariantes e, se pedido, roda um GA curto e checa as soluções. Qualquer falha grava o
ESTADO completo (caso, hash da netlist, exceção, violações) em tests/cases/falhas/ para reproduzir sem esforço.

Uso:  python tools/cases.py                 # roda tests/cases/*.json
      python tools/cases.py --fuzz 30 --seed 7   # gera edições aleatórias de netlist/regras; falhas viram casos
      python tools/cases.py --state out.json     # grava o estado resumido de cada caso (para comparar entre versões)
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import random
import sys
import time
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import boards as B  # noqa: E402
from app import scenario as SC  # noqa: E402
from app.netlist import netlist_json  # noqa: E402
from engine.drc import check  # noqa: E402
from engine.ga import GAConfig, run  # noqa: E402
from engine.model import Layout, netlist_hash, validate_board  # noqa: E402

CASES = os.path.join(ROOT, "tests", "cases")
FAILS = os.path.join(CASES, "falhas")


def load_cases(pattern: str = "*.json") -> list[dict]:
    out = []
    for f in sorted(glob.glob(os.path.join(CASES, pattern))):
        d = json.load(open(f, encoding="utf-8"))
        for c in d if isinstance(d, list) else [d]:
            c["_file"] = os.path.basename(f)
            out.append(c)
    return out


def _invariants(board, ini, rep, base=None) -> list[str]:
    bad = [f"validate_board: {e}" for e in validate_board(board)]
    refs = {c.ref for c in board.components}
    if set(ini) - refs:
        bad.append(f"posição inicial de componente inexistente: {sorted(set(ini) - refs)}")
    if refs - set(ini) - {c.ref for c in board.components if c.fixed is not None}:
        bad.append("componente móvel sem posição inicial")
    base_single = {n.name for n in base.nets if len(n.pins) < 2} if base else set()
    for n in board.nets:
        if len(n.pins) < 2 and not n.plane and n.name not in base_single:
            bad.append(f"rede {n.name} com {len(n.pins)} pino(s)")
    if rep and rep["hash_after"] != netlist_hash(board):
        bad.append("hash do relatório difere do hash da placa")
    for h in board.hot_nets:
        if h not in {n.name for n in board.nets}:
            bad.append(f"hot net {h} inexistente")
    return bad


def run_case(case: dict) -> dict:
    """Devolve o estado: {id, ok, problems, state{...}}. Nunca levanta (exceções viram problema)."""
    st = {"id": case["id"], "ok": False, "problems": [], "state": {}}
    t0 = time.time()
    try:
        board, ini = B.load(case.get("board", "halfbridge"))
        st["state"]["base_hash"] = netlist_hash(board)
        sc = case.get("scenario")
        try:
            nb, nini, rep = SC.apply_full(board, ini, sc)
        except ValueError as e:
            want = case.get("expect", {}).get("error")
            if want is None:
                st["problems"].append(f"edição recusada inesperadamente: {e}")
            elif want not in str(e):
                st["problems"].append(f"mensagem de erro '{e}' não contém '{want}'")
            st["state"]["error"] = str(e)
            st["ok"] = not st["problems"]
            return st
        if case.get("expect", {}).get("error"):
            st["problems"].append("esperava erro, mas a edição foi aceita")
        st["state"].update(hash=netlist_hash(nb), n_comp=len(nb.components), n_nets=len(nb.nets),
                           n_movable=len(nb.movable), report=rep, netlist=netlist_json(nb))
        st["problems"] += _invariants(nb, nini, rep, board)
        warn = [w for w in SC.validate(nb) if w["level"] == "erro"]
        if warn and not case.get("expect", {}).get("rules_error"):
            st["problems"].append(f"regras inválidas: {warn[0]['msg']}")
        if case.get("run", True) and not st["problems"]:
            p = dict(max_evals=60, pop=8, seed=1, eval_workers=1, max_seconds=60)
            p.update(case.get("params", {}))
            cfg = GAConfig.recommended(**p)
            P, H = run(nb, cfg, nini)
            sols = sorted(H.archive, key=lambda a: (a[0], a[1]))[:5]
            st["state"].update(evals=P.evals, n_solutions=len(sols))
            if case.get("expect", {}).get("feasible", True) and not sols:
                st["problems"].append("nenhuma solução factível")
            for a in sols:
                ev = a[3].ev
                lay = Layout(ev.placements, list(ev.route.tracks), list(ev.route.vias))
                viol = [v for v in check(P.b, lay) if v.kind != "footprint_clearance"]
                if viol:
                    st["problems"].append(f"DRC: {len(viol)} violações, ex.: {viol[0].kind} {viol[0].where if hasattr(viol[0], 'where') else viol[0]}")
                if set(ev.placements) - {c.ref for c in nb.components}:
                    st["problems"].append("solução com componente inexistente")
                if {c.ref for c in nb.components if c.fixed is None} - set(ev.placements):
                    st["problems"].append("solução sem posição de componente móvel")
            if sols:
                st["state"]["best_area"] = round(min(a[0] for a in sols), 3)
    except Exception:  # noqa: BLE001
        st["problems"].append("exceção:\n" + traceback.format_exc()[-1500:])
    st["state"]["seconds"] = round(time.time() - t0, 2)
    st["ok"] = not st["problems"]
    return st


def save_failure(case: dict, st: dict) -> str:
    os.makedirs(FAILS, exist_ok=True)
    f = os.path.join(FAILS, f"{case['id']}-{int(time.time())}.json")
    c = {k: v for k, v in case.items() if k != "_file"}
    json.dump({**c, "_estado": {"problems": st["problems"], "state": {k: v for k, v in st["state"].items() if k != "netlist"}}},
              open(f, "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    return f


# ---------------------------------------------------------------- fuzz
def random_edit(rng: random.Random, board, ini) -> dict:
    nj = netlist_json(board)
    refs = [c["ref"] for c in nj["components"]]
    nets = [n["name"] for n in nj["nets"]]
    fps = [f["name"] for f in nj["footprints"] if not f["thru"]]
    e: dict = {}
    if rng.random() < 0.6:
        e["remove"] = rng.sample(refs, rng.randint(1, min(3, max(1, len(refs) // 3))))
    rem = set(e.get("remove", []))
    if rng.random() < 0.6 and fps:
        add = []
        for k in range(rng.randint(1, 3)):
            fp = rng.choice(fps)
            pads = next(f["pads"] for f in nj["footprints"] if f["name"] == fp)
            add.append({"ref": f"X{k + 1}", "footprint": fp,
                        "pins": {p: rng.choice(nets + ["NOVA", ""]) for p in pads}})
        e["add"] = add
    if rng.random() < 0.5:
        live = [c for c in nj["components"] if c["ref"] not in rem]
        cn = []
        for _ in range(rng.randint(1, 3)):
            c = rng.choice(live)
            cn.append({"ref": c["ref"], "pad": rng.choice(c["pins"])["pad"], "net": rng.choice(nets + ["NOVA", "NOVA2", ""])})
        e["connect"] = cn
    if rng.random() < 0.3:
        e["lock"] = [rng.choice([r for r in refs if r not in rem] or refs)]
    return e


def fuzz(n: int, seed: int, run_ga: bool) -> list[dict]:
    rng = random.Random(seed)
    res = []
    for k in range(n):
        bid = rng.choice(["halfbridge", "chain6", "chain20", "inverter"])
        board, ini = B.load(bid)
        sc = {"netlist": random_edit(rng, board, ini)}
        if rng.random() < 0.4:
            sc["rules"] = {**SC.rules_to_json(board.rules), "via_in_pad": rng.random() < 0.3}
        case = {"id": f"fuzz-{seed}-{k}", "board": bid, "scenario": sc, "run": run_ga and rng.random() < 0.5,
                "params": {"max_evals": 40, "pop": 6, "seed": rng.randint(1, 99), "diag": rng.random() < 0.5},
                "expect": {"feasible": False}}
        st = run_case(case)
        # recusas esperadas (edição inválida/sem móvel) não são bugs: só exceções e invariantes
        st["problems"] = [p for p in st["problems"] if not p.startswith("edição recusada")]
        st["ok"] = not st["problems"]
        res.append((case, st))
        print(f"  [{k + 1}/{n}] {case['id']} {case['board']} ga={case['run']} {'ok' if st['ok'] else 'FALHA'} {st['state'].get('seconds', '')}s", flush=True)
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pattern", default="*.json")
    ap.add_argument("--fuzz", type=int, default=0)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--no-ga", action="store_true", help="fuzz sem rodar o GA (só edição + invariantes)")
    ap.add_argument("--state", help="grava o estado resumido de todos os casos")
    a = ap.parse_args()
    results = []
    if a.fuzz:
        results = fuzz(a.fuzz, a.seed, not a.no_ga)
    else:
        for c in load_cases(a.pattern):
            results.append((c, run_case(c)))
    bad = 0
    for c, st in results:
        tag = "OK " if st["ok"] else "FALHA"
        print(f"{tag} {c['id']}  {st['state'].get('seconds', '')}s  {'' if st['ok'] else st['problems'][0][:160]}")
        if not st["ok"]:
            bad += 1
            print("   estado salvo em", save_failure(c, st))
    if a.state:
        json.dump({c["id"]: {k: v for k, v in st["state"].items() if k != "netlist"} | {"ok": st["ok"]} for c, st in results},
                  open(a.state, "w", encoding="utf-8"), indent=1, default=str)
    print(f"{len(results) - bad}/{len(results)} ok")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
