"""Corte (slot) como parte do footprint (T-066): modelo, GA, roteador, DRC, serialização e exportação Edge.Cuts."""
from __future__ import annotations

import re
from pathlib import Path


from engine.drc import check
from engine.fenolite_io import load_kicad_board, write_kicad_pcb
from engine.ga import GAConfig, Problem, run
from engine.model import (Board, Component, Footprint, Layout, Net, Pad, Placement, Rect, mm, slot_rects, validate_board)
from engine.router import Track, route
from engine.rules import Rules
from engine.synth import R0603, make_halfbridge
from app.serializers import layout_json

DATA = Path(__file__).parent / "data" / "fenolite_routed"


def opto(slots: bool = True) -> Footprint:
    """Optoacoplador de teste: fileiras em x = ±3,4 mm, corte de 1,0 x 5,74 mm entre elas (paralelo às fileiras)."""
    pads = (Pad("1", (-mm(3.4), mm(1.27)), (mm(1.6), mm(1.2))), Pad("2", (-mm(3.4), -mm(1.27)), (mm(1.6), mm(1.2))),
            Pad("3", (mm(3.4), -mm(1.27)), (mm(1.6), mm(1.2))), Pad("4", (mm(3.4), mm(1.27)), (mm(1.6), mm(1.2))))
    return Footprint("SOP4T", pads, (Rect(-mm(0.5), -mm(2.87), mm(0.5), mm(2.87)),) if slots else ())


def small_board(region: float = 14.0) -> Board:
    comps = [Component("OK", opto()), Component("R1", R0603), Component("R2", R0603)]
    nets = [Net("N1", "signal", (("OK", "1"), ("R1", "1"))), Net("N2", "signal", (("OK", "2"), ("R2", "1"))),
            Net("N3", "signal", (("OK", "3"), ("R1", "2"))), Net("N4", "signal", (("OK", "4"), ("R2", "2")))]
    h = mm(region)
    return Board("cut3", tuple(comps), tuple(nets), Rules(), Rect(-h, -h, h, h))


def test_a_slot_rects_quatro_rotacoes():
    c = Component("OK", opto())
    base = (-mm(0.5), -mm(2.87), mm(0.5), mm(2.87))
    got = {r: slot_rects(c, Placement(mm(10), mm(20), r))[0] for r in (0, 90, 180, 270)}
    assert got[0] == Rect(mm(10) + base[0], mm(20) + base[1], mm(10) + base[2], mm(20) + base[3])
    assert got[90] == Rect(mm(10) - mm(2.87), mm(20) - mm(0.5), mm(10) + mm(2.87), mm(20) + mm(0.5))
    assert got[180] == got[0] and got[270] == got[90]
    assert slot_rects(c, Placement(0, 0, 0, layer=3)) == []          # só TOP
    assert slot_rects(Component("R", R0603), Placement(0, 0, 0)) == []


def test_b_validate_recusa_corte_sobre_pad_proprio():
    bad = Footprint("X", opto().pads, (Rect(-mm(4), mm(1.0), -mm(2.8), mm(1.5)),))
    b = Board("x", (Component("OK", bad),), (), Rules(), Rect(-mm(9), -mm(9), mm(9), mm(9)))
    assert any("corte" in e for e in validate_board(b))
    assert validate_board(small_board()) == []


def test_c_equivalencia_sem_corte():
    b, _ = make_halfbridge()
    P = Problem(b)
    assert not P.has_slots and P.fixed_sl == [] and all(q == [] for row in P.slo for q in row)
    cfg = GAConfig.recommended(pop=8, max_evals=24, seed=3)
    runs = []
    for _ in range(2):
        _, H = run(b, cfg)
        runs.append([(a[0], a[1], a[2], tuple(map(tuple, a[3].pos.tolist())), tuple(a[3].rot.tolist())) for a in H.archive])
    assert runs[0] == runs[1] and runs[0]


def test_d_ga_nunca_poe_courtyard_alheio_no_corte():
    b = small_board()
    achou = 0
    for seed in range(5):
        P, H = run(b, GAConfig.recommended(pop=8, max_evals=60, seed=seed))
        for a in H.archive:
            ev = a[3].ev
            v = check(b, Layout(ev.placements, list(ev.route.tracks), list(ev.route.vias)))
            achou += 1
            assert not [x for x in v if x.kind in ("slot_component", "slot_region")], v
    assert achou >= 1


def test_e_roteador_contorna_o_corte():
    # R1 e R2 fixos dos dois lados de um corte comprido; a rede liga os dois e precisa contornar
    cut = Footprint("CUT", (Pad("1", (0, mm(9)), (mm(1.0), mm(1.0))),), (Rect(-mm(0.5), -mm(4), mm(0.5), mm(4)),))
    comps = [Component("K", cut, Placement(0, 0)), Component("R1", R0603, Placement(-mm(5), 0)),
             Component("R2", R0603, Placement(mm(5), 0))]
    nets = [Net("S", "signal", (("R1", "2"), ("R2", "1")))]
    h = mm(14)
    b = Board("cutroute", tuple(comps), tuple(nets), Rules(), Rect(-h, -h, h, h))
    pl = {c.ref: c.fixed for c in b.components}
    res = route(b, pl)
    if res.open_pins == 0:
        v = check(b, Layout(pl, list(res.tracks), list(res.vias)))
        assert not [x for x in v if x.kind == "slot_copper"], v
        assert res.tracks
        assert any(max(abs(t.a[1]), abs(t.b[1])) > mm(4) for t in res.tracks)   # passou pelo lado de fora do corte
    else:
        assert "S" in res.open_nets


def test_f_drc_trilha_atravessando_o_corte():
    b = small_board()
    pl = {"OK": Placement(0, 0), "R1": Placement(-mm(8), mm(6)), "R2": Placement(mm(8), mm(6))}
    lay = Layout(pl, [Track("N1", 0, (-mm(3), 0), (mm(3), 0), mm(0.3))], [])
    v = check(b, lay)
    assert any(x.kind == "slot_copper" for x in v)
    # courtyard alheio dentro do corte e corte fora da região
    pl2 = dict(pl, R1=Placement(0, 0))
    assert any(x.kind == "slot_component" for x in check(b, Layout(pl2, [], [])))
    small = Board("s", b.components, b.nets, b.rules, Rect(-mm(1), -mm(1), mm(1), mm(1)))
    assert any(x.kind == "slot_region" for x in check(small, Layout(pl, [], [])))
    assert not any(x.kind.startswith("slot_") for x in check(b, Layout(pl, [], [])))


def test_g_layout_json_traz_slots():
    b = small_board()
    pl = {"OK": Placement(mm(2), mm(1), 90), "R1": Placement(-mm(8), mm(6)), "R2": Placement(mm(8), mm(6))}
    js = layout_json(b, pl)
    by = {c["ref"]: c for c in js["components"]}
    assert by["R1"]["slots"] == []
    assert by["OK"]["slots"] == [[round(2 - 2.87, 3), round(1 - 0.5, 3), round(2 + 2.87, 3), round(1 + 0.5, 3)]]


def test_h_exporta_corte_como_edge_cuts(tmp_path):
    imp = load_kicad_board(DATA / "routed.kicad_pcb", margin_mm=5)
    outline = Rect(0, 0, mm(50), mm(30))
    sl = [Rect(mm(10), mm(5), mm(12), mm(15)), Rect(mm(20), mm(5), mm(21), mm(8))]
    a = write_kicad_pcb(imp, {}, [], [], outline, tmp_path / "a.kicad_pcb").read_text()
    out = write_kicad_pcb(imp, {}, [], [], outline, tmp_path / "b.kicad_pcb", slots=sl).read_text()
    n = lambda t: len(re.findall(r'\(gr_line\b(?:(?!\n\t\)).)*?\(layer "Edge\.Cuts"\)', t, flags=re.S))
    assert n(out) == n(a) + 8
    # y invertido: o primeiro corte vai de y = -15 a y = -5
    assert "(start 10 -15)" in out and "(end 12 -15)" in out and "(start 10 -5)" in out
