"""Bateria de casos (tools/cases.py): cada JSON em tests/cases/ é um estado de instância reproduzível."""
import pytest

from tools import cases as C

ALL = C.load_cases()
FAST = [c for c in ALL if not c.get("slow")]


@pytest.mark.parametrize("case", FAST, ids=[c["id"] for c in FAST])
def test_case(case):
    st = C.run_case(case)
    if not st["ok"]:
        C.save_failure(case, st)
    assert st["ok"], st["problems"]


def test_fuzz_netlist_edits_without_ga():
    res = C.fuzz(120, seed=11, run_ga=False)
    bad = [(c["id"], st["problems"][0]) for c, st in res if not st["ok"]]
    for c, st in res:
        if not st["ok"]:
            C.save_failure(c, st)
    assert not bad, bad[:3]


def test_hard_stop_counts_initial_population():
    """BUG-005: max_seconds não contava a avaliação da população inicial (inversor: 60 s viravam 115 s). Placa pequena: a parada ocorre logo após max_seconds."""
    import time

    from app import boards as B
    from engine.ga import GAConfig, run
    board, ini = B.load("halfbridge")
    t0 = time.time()
    P, H = run(board, GAConfig.recommended(max_evals=10_000, pop=6, max_seconds=3, eval_workers=1), ini)
    assert H.stopped in ("tempo", "") and time.time() - t0 < 3 + 20
