"""Biblioteca de footprints SMT, símbolos e edições `place`/`symbols` do cenário."""
import pytest

from app import netlist as NL
from app.symbols import SYMBOLS, default_symbol
from engine import library as LIB
from engine.model import Rect


def _overlap(a: Rect, b: Rect) -> bool:
    return a.x0 < b.x1 and b.x0 < a.x1 and a.y0 < b.y1 and b.y0 < a.y1


@pytest.mark.parametrize("e", LIB.entries(), ids=lambda e: e.name)
def test_footprint_valido(e):
    pads = e.fp.pads
    assert pads and len({p.name for p in pads}) == len(pads)
    assert not any(p.thru for p in pads)              # PTH adiado
    rects = [Rect(p.off[0] - p.size[0] // 2, p.off[1] - p.size[1] // 2, p.off[0] + p.size[0] // 2, p.off[1] + p.size[1] // 2) for p in pads]
    for i, a in enumerate(rects):
        for b in rects[i + 1:]:
            assert not _overlap(a, b)


def test_aliases_e_0805():
    assert LIB.get("R0805").name == LIB.get("0805").name
    assert {"DPAK", "D2PAK", "0402", "0603", "0805"} <= {e.name for e in LIB.entries()} | {a for e in LIB.entries() for a in e.aliases}


def test_simbolo_padrao():
    assert default_symbol("R1", "0603", ["1", "2"]) == "resistor"
    assert default_symbol("Q1", "DPAK", ["G", "S", "D"]) in SYMBOLS


def test_place_valido_e_invalido():
    from app import boards as B
    board, initial = B.load("halfbridge")
    ref = next(c.ref for c in board.components if c.fixed is None)
    out = NL.apply_netlist(board, initial, {"place": [{"ref": ref, "x": 5.0, "y": 5.0, "rot": 90}]})
    init2 = next(x for x in out if isinstance(x, dict) and ref in x)
    assert init2[ref].rot == 90
    with pytest.raises(ValueError):
        NL.apply_netlist(board, initial, {"place": [{"ref": ref, "x": 1, "y": 1, "rot": 45}]})
