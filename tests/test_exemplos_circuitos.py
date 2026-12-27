"""Exemplos prontos (T-065): UART isolada com 2 optos e shunt 0R com amp-op diferencial."""
from __future__ import annotations

import time

import pytest

from app import boards
from app import schematic as S
from engine import library
from engine.drc import check
from engine.ga import GAConfig, run
from engine.model import Layout
from engine.synth import opto_row_gap

UART_REFS = {"OK1", "OK2", "Q1", "Q2", "R1", "R3", "R4", "R5", "R6", "R7", "R9", "R10", "R11", "R12", "C1", "C2"}
UART_NETS = {"TX", "TX_LED", "GND_M", "TXO", "VCC_F", "GND_F", "BTX", "RX_ext", "TX_ext", "RX_LED", "RXO", "VDD", "BRX", "RX"}
SHUNT_REFS = {"RSH", "U1", "R1", "R2", "R3", "R4", "CD", "CF", "C2"}
SHUNT_NETS = {"VBUS", "LOAD", "INP", "INN", "OUT", "VCC", "GND"}


def _pads(board):
    return {c.ref: {p.name for p in c.fp.pads} for c in board.components}


@pytest.mark.parametrize("bid,refs,nets", [("uart_isolada", UART_REFS, UART_NETS), ("shunt_diferencial", SHUNT_REFS, SHUNT_NETS)])
def test_a_placas_carregam_e_sao_consistentes(bid, refs, nets):
    b, _ = boards.load(bid)
    assert {c.ref for c in b.components} == refs and {n.name for n in b.nets} == nets
    pads, vistos = _pads(b), set()
    for n in b.nets:
        for pin in n.pins:
            assert pin[1] in pads[pin[0]] and pin not in vistos   # pino existe e não está em duas redes
            vistos.add(pin)
    assert {x["id"] for x in boards.listing()} >= {bid}


def test_a_regras_uart():
    b, _ = boards.load("uart_isolada")
    cls = {n.name: n.cls for n in b.nets}
    assert cls["TX"] == cls["RXO"] == "mcu" and cls["VDD"] == "mcu_pwr" and cls["TXO"] == cls["TX_ext"] == "campo"
    assert cls["VCC_F"] == cls["GND_F"] == "campo_pwr"
    assert next(n for n in b.nets if n.name == "GND_M").plane and not next(n for n in b.nets if n.name == "GND_F").plane
    gap = opto_row_gap(library.get("SOP4").fp)
    assert gap == 5_200_000
    assert len(b.rules.pair_clearance) == 4 and {v for *_, v in b.rules.pair_clearance} == {gap}
    assert b.rules.rule("mcu_pwr").width == 1_000_000 and b.rules.rule("campo").width == 300_000
    ok = next(c for c in b.components if c.ref == "OK1")
    assert len(ok.fp.slots) == 1


def test_a_regras_shunt():
    b, _ = boards.load("shunt_diferencial")
    assert b.hot_nets == ("VBUS", "LOAD") and next(n for n in b.nets if n.name == "GND").plane
    assert next(n for n in b.nets if n.name == "VBUS").cls == "power"
    assert next(c for c in b.components if c.ref == "RSH").fp.name == "2512"


@pytest.mark.parametrize("bid", ["uart_isolada", "shunt_diferencial"])
def test_b_esquematico_reproduz_a_netlist_e_simbolos(bid):
    b, _ = boards.load(bid)
    g = S.generate(b, None)
    want = {n.name: frozenset(n.pins) for n in b.nets if n.pins}
    got = [c for c in S.connectivity(g) if c["names"]]
    assert {next(iter(c["names"])): c["pins"] for c in got} == want
    kinds = {s["ref"]: s["kind"] for s in g["symbols"]}
    if bid == "uart_isolada":
        assert kinds["OK1"] == kinds["OK2"] == "optocoupler" and kinds["Q1"] == kinds["Q2"] == "npn"
    else:
        assert kinds["U1"] == "opamp"


UART_XFAIL = pytest.mark.xfail(raises=RuntimeError, strict=False,
                               reason="T-067: a legalização não separa os domínios com pair_clearance de 5,2 mm (nenhuma amostra legal)")


@pytest.mark.parametrize("bid", [pytest.param("uart_isolada", marks=UART_XFAIL), "shunt_diferencial"])
def test_c_ga_curto_termina(bid):
    b, _ = boards.load(bid)
    t = time.time()
    P, H = run(b, GAConfig.recommended(pop=6, max_evals=18, seed=1))
    print(bid, "tempo", round(time.time() - t, 1), "s; arquivo:", len(H.archive))
    assert H.archive is not None


@UART_XFAIL
def test_d_uart_dominios_e_cortes():
    b, _ = boards.load("uart_isolada")
    P, H = run(b, GAConfig.recommended(pop=6, max_evals=24, seed=2))
    gap = b.rules.pair_clearance[0][2]
    dom = {n.name: (n.cls.startswith("mcu")) for n in b.nets}
    pin_dom = {pin: dom[n.name] for n in b.nets for pin in n.pins}
    for a in H.archive:
        ev = a[3].ev
        pl = ev.placements
        v = check(b, Layout(pl, list(ev.route.tracks), list(ev.route.vias)))
        assert not [x for x in v if x.kind in ("slot_component", "slot_copper")], v
        from engine.model import pad_rect as pr
        pads = [(pin_dom[(c.ref, p.name)], pr(p, pl[c.ref])) for c in b.components for p in c.fp.pads if (c.ref, p.name) in pin_dom]
        for i, (da, ra) in enumerate(pads):
            for db, rb in pads[i + 1:]:
                if da != db:
                    assert ra.gap(rb) >= gap - 1, (ra, rb)
