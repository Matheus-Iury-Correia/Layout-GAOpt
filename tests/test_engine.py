from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from engine.drc import check
from engine.fenolite_io import load_kicad_board, parse_sexp, write_kicad_pcb
from engine.ga import GAConfig, Problem, best_solution, efficiency, hv2d, reference_point, run, select, spread
from engine.model import (Board, Component, Footprint, Layout, Net, Pad, Placement, Rect, mm, netlist_hash,
                          pad_rect, validate_board)
from engine.router import route
from engine.rules import ClassRule, Rules
from engine.synth import R0603, make_chain, make_halfbridge, make_inverter

DATA = Path(__file__).parent / "data" / "fenolite_routed"
HB_XS = [(-9, 6), (-9, -6), (0, 0), (8, 8), (8, -8), (-3, 12), (-3, -12), (10, 0), (14, 4), (14, -4)]


def hb_layout():
    b, _ = make_halfbridge()
    return b, {c.ref: Placement(mm(HB_XS[k][0]), mm(HB_XS[k][1]), 0) for k, c in enumerate(b.components)}


# ---------------- regras
def test_rules_defaults_user_decisions():
    r = Rules()
    assert r.rule("power").width == mm(1.0) and r.rule("signal").width == mm(0.3)
    assert r.grid == 250_000                      # grade NÃO muda
    assert r.cells(mm(1.0)) == 4 and r.cells(mm(0.3)) == 2
    assert r.net_width("power", plane=True) == mm(0.3)   # stub de GND usa a largura padrão
    assert r.net_width("power", plane=False) == mm(1.0)


def test_pair_clearance_high_voltage():
    r = Rules(pair_clearance=(("power", "signal", mm(1.5)),))
    assert r.clearance("power", "signal") == mm(1.5)
    assert r.clearance("signal", "signal") == mm(0.2)


# ---------------- modelo
def test_validate_and_rotation():
    b, _ = hb_layout()
    assert validate_board(b) == []
    pd = Pad("1", (mm(1), 0), (mm(2), mm(1)))
    assert pad_rect(pd, Placement(0, 0, 90)) == Rect(-mm(0.5), mm(0), mm(0.5), mm(2))


# ---------------- roteador + DRC independente
def test_router_complete_and_drc_clean():
    b, pl = hb_layout()
    r = route(b, pl)
    assert r.complete
    v = check(b, Layout(pl, r.tracks, r.vias))
    assert v == []
    widths = {t.net: t.width for t in r.tracks}
    assert widths["VIN"] == mm(1.0) and widths["SW"] == mm(1.0) and widths["GH"] == mm(0.3)
    assert all(v.dia == mm(0.6) and v.drill == mm(0.3) for v in r.vias)


def test_router_deterministic():
    b, pl = hb_layout()
    a, c = route(b, pl), route(b, pl)
    assert a.tracks == c.tracks and a.vias == c.vias


def test_router_respects_clearance_exactly():
    # duas redes lado a lado: a folga entre as trilhas é >= 0,2 mm
    fp = Footprint("P", (Pad("1", (0, 0), (mm(0.8), mm(0.8))),))
    comps = tuple(Component(f"P{i}", fp) for i in range(4))
    nets = (Net("A", "signal", (("P0", "1"), ("P2", "1"))), Net("B", "signal", (("P1", "1"), ("P3", "1"))))
    b = Board("x", comps, nets, Rules(), Rect(-mm(20), -mm(20), mm(20), mm(20)))
    pl = {"P0": Placement(-mm(6), 0), "P1": Placement(-mm(6), mm(2)), "P2": Placement(mm(6), 0), "P3": Placement(mm(6), mm(2))}
    r = route(b, pl)
    assert r.complete and check(b, Layout(pl, r.tracks, r.vias)) == []


def test_keepout_blocks_routing():
    b, pl = hb_layout()
    k = Rect(-mm(30), -mm(30), mm(30), mm(30))
    b2 = replace(b, blocked=(k,))
    assert not route(b2, pl).complete or any(v.kind == "keepout" for v in check(b2, Layout(pl)))


def test_drc_catches_component_gap_and_class_width():
    b, pl = hb_layout()
    bad = dict(pl)
    bad["RG1"] = Placement(bad["RP"].x + mm(1.9), bad["RP"].y, 0)   # courtyard encostado em RP
    kinds = {v.kind for v in check(b, Layout(bad))}
    assert kinds & {"component_gap", "courtyard_overlap"}
    r = route(b, pl)
    from engine.router import Track
    t = r.tracks[0]
    wrong = [Track(t.net, t.layer, t.a, t.b, t.width + 100_000)] + r.tracks[1:]
    assert any(v.kind == "class_width" for v in check(b, Layout(pl, wrong, r.vias)))


# ---------------- Fenolite (arquivos KiCad)
def test_sexp_parser():
    t = parse_sexp('(a "x y" (b 1 2) c)')
    assert t[0][0] == "a" and t[0][2][0] == "b"


def test_import_fenolite_board_and_rules():
    imp = load_kicad_board(DATA / "routed.kicad_pcb")
    b = imp.board
    assert validate_board(b) == []
    assert imp.report.movable == ["R1"]
    reasons = dict(imp.report.fixed)
    assert reasons["D1"] == "não está no TOP" and reasons["U1"] == "travado no projeto"
    cls = {n.name: n.cls for n in b.nets}
    assert cls["GND"] == "PWR" and cls["VIN"] == "PWR" and cls["LED_A"] == "Default"
    assert [n.plane for n in b.nets if n.name == "GND"] == [True]
    assert b.rules.rule("PWR").width == mm(1.0) and b.rules.rule("Default").width == mm(0.3)
    assert b.rules.edge_clearance == mm(0.5) and b.rules.rule("Default").clearance == mm(0.2)
    assert any("excede o máximo" in w for w in imp.report.warnings)   # 1,0 mm > 0,5 mm do .kicad_dru


def test_ga_runs_on_fenolite_board_and_writes_back(tmp_path):
    imp = load_kicad_board(DATA / "routed.kicad_pcb", margin_mm=5)
    h0 = netlist_hash(imp.board)
    P = Problem(imp.board)
    ev = P.evaluate(P.from_placements(imp.initial, np.random.default_rng(0)), GAConfig())
    assert ev.feasible
    lay = Layout(ev.placements, ev.route.tracks, ev.route.vias)
    assert check(imp.board, lay) == []
    out = write_kicad_pcb(imp, ev.placements, ev.route.tracks, ev.route.vias, Rect(0, 0, mm(50), mm(30)), tmp_path / "o.kicad_pcb")
    txt = out.read_text()
    assert txt.count("(segment") == len(ev.route.tracks) and txt.count("\t(via\n") == len(ev.route.vias)
    again = load_kicad_board(out)
    assert netlist_hash(again.board) == h0
    assert again.initial["R1"].x == ev.placements["R1"].x


# ---------------- GA
def test_legalize_removes_overlap_and_gap_violations():
    b, pl = make_halfbridge()
    P = Problem(b)
    rng = np.random.default_rng(3)
    for _ in range(5):
        ind = P.random_ind(rng)
        kinds = {v.kind for v in check(b, Layout(P.placements(ind)))}
        assert not kinds & {"courtyard_overlap", "component_gap", "outside_region", "keepout"}


def test_nsga_select_prefers_feasible():
    F = np.array([[1.0, 1.0], [0.5, 0.5], [2.0, 2.0]])
    V = np.array([0.0, 3.0, 0.0])
    assert select(F, V, 1) == [0]


def test_hv2d():
    assert hv2d([(1, 1)], (3, 3)) == 4.0
    assert hv2d([(1, 2), (2, 1)], (3, 3)) == 3.0


def test_penalized_mode_scores_partial_routes():
    b, _ = make_chain(5)
    P = Problem(b)
    rng = np.random.default_rng(1)
    pl = {f"R{k}": Placement(0, 0) for k in range(5)}
    ind = P.random_ind(rng)
    # força roteamento incompleto com orçamento de expansão minúsculo
    pen = P.evaluate(ind, GAConfig(mode="penalized", max_expand=3))
    raw = P.evaluate(P.random_ind(np.random.default_rng(1)), GAConfig(mode="deb", max_expand=3))
    assert pen.open_pins > 0
    assert pen.f[0] > pen.area and pen.f[1] >= pen.length          # penalizado > bruto
    assert raw.f[0] == raw.area


def test_efficiency_metric_orders_candidates():
    class E:  # mínimo
        def __init__(self, o, t, a): self.open_pins, self.total_pins, self.area = o, t, a
    assert efficiency(E(1, 10, 100), 50) > efficiency(E(5, 10, 100), 50)     # mais completo
    assert efficiency(E(1, 10, 100), 50) > efficiency(E(1, 10, 200), 50)     # mais compacto


def test_spread_grows_layout_and_stays_legal():
    b, _ = make_halfbridge()
    P = Problem(b)
    rng = np.random.default_rng(5)
    ind = P.random_ind(rng)
    s = spread(P, ind, 1.4, rng)
    assert np.ptp(s.pos[:, 0]) >= np.ptp(ind.pos[:, 0])
    assert not {v.kind for v in check(b, Layout(P.placements(s)))} & {"courtyard_overlap", "component_gap"}


@pytest.mark.parametrize("kw", [dict(mode="deb"), dict(mode="penalized", rescue_k=1, islands=2, stagnation=2, adaptive_sigma=True)])
def test_ga_end_to_end_invariants(kw):
    b, pl = make_halfbridge()
    h0 = netlist_hash(b)
    ref = reference_point(b)
    cfg = GAConfig(pop=12, max_evals=90, seed=3, **kw)
    P, H = run(b, cfg, pl, ref)
    assert netlist_hash(b) == h0                                    # I-4: netlist intacta
    sol = best_solution(P, H)
    assert sol is not None
    assert sol[3] == []                                             # melhor solução passa no DRC independente
    P2, H2 = run(b, cfg, pl, ref)
    assert [r["best_area"] for r in H.rows] == [r["best_area"] for r in H2.rows]   # determinismo por semente
    assert len(H.snapshots) >= 1


def test_every_archived_feasible_solution_passes_drc():
    """Regressão: layout ilegal (legalize sem espaço) nunca pode entrar como factível."""
    b, pl = make_halfbridge()
    ref = reference_point(b)
    cfg = GAConfig(pop=16, max_evals=160, seed=2, mode="penalized", rescue_k=2)
    P, H = run(b, cfg, pl, ref)
    assert H.archive
    for a in H.archive:
        ev = a[3].ev
        assert ev.conflicts == 0 and check(b, Layout(ev.placements, ev.route.tracks, ev.route.vias)) == []


def test_seed_strategies_are_legal_and_diverse():
    from engine.synth import make_inverter
    b, pl = make_halfbridge()
    P = Problem(b)
    rng = np.random.default_rng(0)
    seeds = [P.seed_ind(rng, pl) for _ in range(12)]
    assert all(P.conflicts(s) == 0 for s in seeds)
    assert len({P.descriptor(s) for s in seeds}) >= 2
    assert all(0 <= P.descriptor(s)[0] <= 5 and 0 <= P.descriptor(s)[1] <= 2 for s in seeds)
    ib, _ = make_inverter()
    assert len(ib.components) == 35 and validate_board(ib) == []


def test_mixed_seeds_and_niche_archive_run():
    b, pl = make_halfbridge()
    cfg = GAConfig(pop=12, max_evals=60, seed=1, mode="penalized", islands=2, seed_mode="mixed", qd_frac=0.3)
    P, H = run(b, cfg, pl, reference_point(b))
    assert H.rows[-1]["qd_cells"] >= 1 and H.rows[-1]["coverage"] >= 1


def _legalize_ref(P, ind, rng):
    """Implementação lenta original (referência congelada para o teste de equivalência)."""
    from engine.model import courtyard as cyf
    b, gap = P.b, P.b.rules.component_gap
    placed = list(P.fixed_cy)
    for k in list(rng.permutation(P.n)):
        x, y = int(ind.pos[k, 0]) // 125_000 * 125_000, int(ind.pos[k, 1]) // 125_000 * 125_000
        rot = int(ind.rot[k])

        def ok(px, py):
            r = cyf(b, b.comp(P.mov[k]), Placement(px, py, rot * 90))
            if not b.region.contains(r):
                return False
            rg = r.inflate(gap)
            return not any(rg.intersects(o) for o in placed) and not any(r.intersects(z) for z in b.blocked)
        if not ok(x, y):
            for dx, dy in P.offsets:
                if ok(x + int(dx), y + int(dy)):
                    x, y = x + int(dx), y + int(dy)
                    break
        ind.pos[k] = (x, y)
        placed.append(cyf(b, b.comp(P.mov[k]), Placement(x, y, rot * 90)))
    return ind


def test_legalize_vectorized_is_bit_identical_to_reference():
    b, _ = make_halfbridge()
    P = Problem(b)
    for seed in range(6):
        rng = np.random.default_rng(seed)
        base = P.random_ind(rng)
        base.pos = base.pos + rng.normal(0, 4e6, base.pos.shape).astype(np.int64)   # bagunça
        from engine.ga import Ind
        a = Ind(base.pos.copy(), base.rot.copy(), base.key.copy())
        c = Ind(base.pos.copy(), base.rot.copy(), base.key.copy())
        P.legalize(a, np.random.default_rng(100 + seed))
        _legalize_ref(P, c, np.random.default_rng(100 + seed))
        assert (a.pos == c.pos).all()


def test_parallel_evaluation_is_identical_to_sequential():
    b, pl = make_halfbridge()
    ref = reference_point(b)
    kw = dict(pop=12, max_evals=72, seed=4, mode="penalized", islands=2, seed_mode="mixed", rescue_k=1)
    _, H1 = run(b, GAConfig(eval_workers=1, **kw), pl, ref)
    _, H2 = run(b, GAConfig(eval_workers=2, **kw), pl, ref)
    assert [(r["evals"], r["best_area"], r["hv"]) for r in H1.rows] == [(r["evals"], r["best_area"], r["hv"]) for r in H2.rows]


def test_compact_shrinks_bbox_and_stays_legal():
    b, _ = make_halfbridge()
    P = Problem(b)
    rng = np.random.default_rng(2)
    ind = P.random_ind(rng)
    ind.pos = (ind.pos.mean(0) + 2.0 * (ind.pos - ind.pos.mean(0))).astype(np.int64)
    P.legalize(ind, rng)
    before = np.ptp(ind.pos, axis=0).prod()
    c = P.compact(ind, rng)
    assert P.conflicts(c) == 0
    assert np.ptp(c.pos, axis=0).prod() < before


def test_experiment_cache_key_semantics():
    from tools.expcache import run_key
    a = GAConfig(seed=1, mode="penalized")
    assert run_key("halfbridge", a) == run_key("halfbridge", GAConfig(seed=1, mode="penalized", eval_workers=4))
    assert run_key("halfbridge", a) != run_key("halfbridge", GAConfig(seed=2, mode="penalized"))
    assert run_key("halfbridge", a) != run_key("chain8", a)
    assert run_key("halfbridge", a) != run_key("halfbridge", GAConfig(seed=1, mode="penalized", compact_frac=0.7))


def test_reproducible_across_processes():
    """Regressão L-07: a mesma semente deve dar o mesmo resultado em processos com PYTHONHASHSEED diferentes."""
    import subprocess, sys
    code = ("from engine.synth import make_halfbridge\nfrom engine.ga import *\n"
            "b,pl=make_halfbridge(); ref=(720.0,220.0)\n"
            "P,H=run(b,GAConfig(pop=8,max_evals=40,seed=1,seed_mode='mixed',mode='penalized'),pl,ref)\n"
            "print([r['best_area'] for r in H.rows])")
    outs = {subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                           env={"PYTHONHASHSEED": str(h), "PATH": "/usr/bin:/bin", "PYTHONPATH": "."}).stdout for h in (1, 2)}
    assert len(outs) == 1 and "[" in outs.pop()


def test_layer_stacks_route_and_pass_drc():
    from dataclasses import replace as rp
    b, pl = hb_layout()
    for kw in (dict(layers=(0, 3), ground_plane=False), dict(layers=(0, 3), ground_plane=True)):
        b2 = rp(b, rules=rp(b.rules, **kw))
        r = route(b2, pl)
        assert {t.layer for t in r.tracks} <= set(kw["layers"])
        assert check(b2, Layout(pl, r.tracks, r.vias)) == [] or not r.complete


def _tight_layouts(n, squeeze=3, seed=0):
    from engine.ga import Problem
    b, pl0 = make_halfbridge()
    P = Problem(b)
    rng = np.random.default_rng(seed)
    out = []
    while len(out) < n:
        ind = P.seed_ind(rng, pl0)
        for _ in range(squeeze):
            ind = P.compact(ind, rng, 1.0, 60)
        if not P.conflicts(ind):
            out.append((P.placements(ind), [P.netnames[i] for i in np.argsort(ind.key)]))
    return b, out


def test_ripup_completes_more_and_passes_drc():
    b, lays = _tight_layouts(12)
    greedy = ripped = 0
    for pl, order in lays:
        g = route(b, pl, order)
        r = route(b, pl, order, ripup=40)
        greedy += g.open_pins
        ripped += r.open_pins
        assert r.open_pins <= g.open_pins
        if r.complete:
            assert check(b, Layout(pl, r.tracks, r.vias)) == []
    assert ripped < greedy


def test_default_router_is_deterministic_and_ripup_off_by_default():
    b, lays = _tight_layouts(2, seed=5)
    pl, order = lays[0]
    a, c = route(b, pl, order), route(b, pl, order)
    assert a.tracks == c.tracks and a.ripups == 0
    assert route(b, pl, order, ripup=0).tracks == a.tracks


def test_no_duplicate_or_close_same_net_vias():
    b, lays = _tight_layouts(10, seed=2)
    for pl, order in lays:
        r = route(b, pl, order, ripup=40)
        pts = [(v.net, v.at) for v in r.vias]
        assert len(pts) == len(set(pts))
        assert all(x.kind != "hole_gap" for x in check(b, Layout(pl, r.tracks, r.vias)))


def test_analytic_seeds_are_legal_and_tighter_than_random():
    from engine.ga import Problem
    b, pl0 = make_inverter()
    P = Problem(b)
    rng = np.random.default_rng(1)
    P.analytic_frac = 1.0
    inds = [P.seed_ind(rng, pl0) for _ in range(6)]
    assert all(not P.conflicts(i) for i in inds)
    rnd = [P.random_ind(rng) for _ in range(6)]
    assert np.median([P.proxy(i)[1] for i in inds]) < np.median([P.proxy(i)[1] for i in rnd])


def test_rudy_proxy_has_third_objective_and_is_finite():
    from engine.ga import Problem
    b, pl0 = make_halfbridge()
    P = Problem(b)
    ind = P.seed_ind(np.random.default_rng(0), pl0)
    a, h, c = P.proxy(ind, cong=True)
    assert a > 0 and h > 0 and c >= 0 and np.isfinite(c)
    assert len(P.proxy(ind)) == 2


def test_cleanup_and_pareto_polish_never_worsen_and_keep_drc():
    from engine.cleanup import cleanup, refine
    b, lays = _tight_layouts(6, seed=7)
    for pl, order in lays:
        r = route(b, pl, order, ripup=40)
        if not r.complete:
            continue
        tr, vi = cleanup(b, pl, r.tracks, r.vias)
        ln = lambda ts: sum(abs(t.a[0] - t.b[0]) + abs(t.a[1] - t.b[1]) for t in ts)  # noqa: E731
        assert ln(tr) <= ln(r.tracks) and len(vi) <= len(r.vias)
        assert check(b, Layout(pl, tr, vi)) == []
        out = refine(b, pl, order)
        assert out is not None
        r2, tr2, vi2 = out
        assert ln(tr2) <= ln(r.tracks) and len(vi2) <= len(r.vias)
        assert check(b, Layout(pl, tr2, vi2)) == []


def test_ordering_features_heuristics_and_search():
    from engine.ordering import FEATURES, heuristic_order, net_features, search_order
    b, lays = _tight_layouts(3, seed=11)
    pl, order = lays[0]
    f = net_features(b, pl)
    assert f and all(set(FEATURES) <= set(v) for v in f.values())
    names = sorted(n.name for n in b.nets)
    for kind in ("natural", "score", "min_gap+", "pins-", "hpwl+", "power-"):
        assert sorted(heuristic_order(b, f, kind)) == names
    start = [n.name for n in b.nets]
    base = route(b, pl, start)
    o, r, used = search_order(b, pl, start, 6, np.random.default_rng(0))
    assert sorted(o) == names and used <= 6
    assert r.open_pins <= base.open_pins
    if r.complete:
        assert check(b, Layout(pl, r.tracks, r.vias)) == []


def test_ga_with_order_rescue_and_order_seeds_runs_and_passes_drc():
    from engine.ga import GAConfig, best_solution, reference_point, run
    b, pl = make_halfbridge()
    ref = reference_point(b, n=4)
    cfg = GAConfig(pop=8, max_evals=50, seed=2, mode="penalized", seed_mode="mixed", order_k=2, order_budget=4,
                   order_seeds=0.5, compact_frac=0.5)
    P, H = run(b, cfg, pl, ref)
    assert "order_rescues" in H.rows[-1]
    sol = best_solution(P, H)
    assert sol is None or sol[3] == []
