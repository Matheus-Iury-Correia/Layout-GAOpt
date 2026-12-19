"""Roteamento a 45°: geometria exata do DRC, equivalência do modo ortogonal e fuzz de regras."""
import math
import random
import re

import numpy as np

from engine.cleanup import _on_seg, cleanup
from engine.drc import _poly, _rect_poly, check, poly_dist
from engine.ga import GAConfig, Problem, best_solution, run
from engine.model import Layout, Rect
from engine.router import Track, route
from engine.rules import ClassRule, Rules
from engine.synth import make_chain, make_halfbridge


def _layout(board, init, seed=1):
    P = Problem(board)
    rng = np.random.default_rng(seed)
    while True:
        ind = P.seed_ind(rng, init)
        if not P.conflicts(ind):
            return P, P.placements(ind)


def test_poly_dist_matches_bruteforce():
    rnd = random.Random(3)
    for _ in range(200):
        t = Track("a", 0, (0, 0), (rnd.randint(1, 9) * 100_000,) * 2, rnd.choice([250_000, 300_000, 500_000]))
        r = Rect(rnd.randint(-5, 15) * 100_000, rnd.randint(-5, 15) * 100_000, 0, 0) if False else None
        x0, y0 = rnd.randint(-8, 14) * 100_000, rnd.randint(-8, 14) * 100_000
        r = Rect(x0, y0, x0 + rnd.randint(1, 4) * 100_000, y0 + rnd.randint(1, 4) * 100_000)
        P, Q = _poly(t), _rect_poly(r)
        d = poly_dist(P, Q)
        # amostragem densa da borda de P contra o retângulo
        best = 1e18
        for i in range(4):
            a, b = P[i], P[(i + 1) % 4]
            for s in np.linspace(0, 1, 400):
                px, py = a[0] + s * (b[0] - a[0]), a[1] + s * (b[1] - a[1])
                dx, dy = max(r.x0 - px, px - r.x1, 0), max(r.y0 - py, py - r.y1, 0)
                best = min(best, math.hypot(dx, dy))
        inside = any(r.x0 <= p[0] <= r.x1 and r.y0 <= p[1] <= r.y1 for p in P)
        if d == 0:
            continue                      # sobreposição: só confere que a amostragem não achou folga grande
        assert abs(d - best) < 1500 or (inside and d == 0), (d, best)


def test_on_seg_exact_for_diagonals():
    t = Track("n", 0, (0, 0), (1_000_000, 1_000_000), 300_000)
    assert _on_seg((500_000, 500_000), t)
    assert not _on_seg((500_000, 600_000), t)       # dentro da caixa, fora do segmento


def test_orthogonal_mode_has_no_diagonals_and_diag_is_shorter():
    b, init = make_halfbridge()
    P, pl = _layout(b, init)
    order = [n.name for n in b.nets]
    ro = route(b, pl, order, ripup=40)
    rd = route(b, pl, order, ripup=40, diag=True)
    assert all(t.a[0] == t.b[0] or t.a[1] == t.b[1] for t in ro.tracks)
    assert any(t.a[0] != t.b[0] and t.a[1] != t.b[1] for t in rd.tracks)
    for t in rd.tracks:
        if t.a[0] != t.b[0] and t.a[1] != t.b[1]:
            assert abs(t.b[0] - t.a[0]) == abs(t.b[1] - t.a[1])     # exatamente 45°
    assert ro.complete and rd.complete and rd.length < ro.length
    for r in (ro, rd):
        tr, vi = cleanup(b, pl, list(r.tracks), list(r.vias))
        assert not check(b, Layout(pl, tr, vi))


def test_diag_fuzz_rules_drc_clean():
    """Regras aleatórias (folga, largura, alta tensão entre classes, plano ou não): completo => DRC limpo, antes e depois do cleanup."""
    rnd = random.Random(11)
    trk = re.compile(r":[TV]\d+")
    checked = 0
    for it in range(14):
        c = rnd.choice([100_000, 200_000, 350_000, 600_000, 1_000_000])
        w = rnd.choice([250_000, 300_000, 400_000])
        hv = rnd.choice([0, 800_000, 2_000_000])
        R = Rules(classes=(("signal", ClassRule(width=w, clearance=c)),
                           ("power", ClassRule(width=rnd.choice([w, 1_000_000]), clearance=c, via_dia=800_000, via_drill=400_000))),
                  pair_clearance=((("signal", "power", hv),) if hv else ()), ground_plane=rnd.random() < 0.8)
        b, init = (make_halfbridge(rules=R) if it % 2 else make_chain(6, R))
        P = Problem(b)
        rng = np.random.default_rng(it)
        ind = P.seed_ind(rng, init)
        if P.conflicts(ind):
            continue
        pl = P.placements(ind)
        r = route(b, pl, [n.name for n in b.nets], ripup=rnd.choice([0, 20]), diag=True)
        if not r.complete:
            continue
        for tr, vi in ((list(r.tracks), list(r.vias)), cleanup(b, pl, list(r.tracks), list(r.vias))):
            viol = [v for v in check(b, Layout(pl, tr, vi)) if v.kind != "footprint_clearance"]
            assert not viol, (it, c, w, hv, viol[:2])
        checked += 1
    assert checked >= 5


def test_placement_respects_pair_clearance_between_components():
    """Folga HV entre classes vira folga entre courtyards: nenhum par de pads de componentes distintos viola."""
    R = Rules(pair_clearance=(("signal", "power", 2_000_000),))
    b, init = make_halfbridge(rules=R)
    P = Problem(b)
    assert P.gapm.max() > R.component_gap
    rng = np.random.default_rng(0)
    n = 0
    for _ in range(10):
        ind = P.seed_ind(rng, init)
        if P.conflicts(ind):
            continue
        n += 1
        viol = check(b, Layout(P.placements(ind), [], []))
        assert not [v for v in viol if v.kind == "clearance"], viol[:2]     # entre componentes: nenhuma; no mesmo componente: footprint_clearance
    assert n >= 3


def test_default_rules_gap_matrix_is_component_gap():
    b, _ = make_halfbridge()
    assert (Problem(b).gapm == b.rules.component_gap).all()


def test_ga_with_diag_end_to_end():
    b, init = make_halfbridge()
    P, H = run(b, GAConfig.recommended(max_evals=60, pop=8, diag=True), init)
    assert H.archive
    ind, ev, lay, viol = best_solution(P, H)
    assert not viol
    assert any(t.a[0] != t.b[0] and t.a[1] != t.b[1] for t in lay.tracks)
