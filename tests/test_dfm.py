"""DFM M-01/M-04: via sobre ou junto de pad."""
import dataclasses

import pytest

from engine.drc import check
from engine.model import Layout
from engine.router import Via, route
from engine.synth import make_halfbridge
from tests.test_diag import _layout


def _vip(board, lay):
    return [v for v in check(board, lay) if v.kind == "via_in_pad"]


@pytest.mark.parametrize("diag", [False, True])
def test_router_never_puts_via_near_pad(diag):
    board, init = make_halfbridge()
    for seed in (1, 2, 3):
        P, pl = _layout(board, init, seed)
        r = route(board, pl, diag=diag)
        lay = Layout(pl, list(r.tracks), list(r.vias))
        assert r.vias, "teste vazio: nenhuma via"
        assert _vip(board, lay) == []


def test_drc_flags_via_on_pad_and_permissive_flag():
    board, init = make_halfbridge()
    P, pl = _layout(board, init, 1)
    r = route(board, pl)
    c = board.components[0]
    from engine.model import pad_rect
    from engine.model import all_placements
    full = all_placements(board, pl)
    rect = pad_rect(c.fp.pads[0], full[c.ref])
    v = Via("X", ((rect.x0 + rect.x1) // 2, (rect.y0 + rect.y1) // 2), 600_000, 300_000)
    lay = Layout(pl, list(r.tracks), list(r.vias) + [v])
    assert _vip(board, lay)
    ok = dataclasses.replace(board, rules=dataclasses.replace(board.rules, via_in_pad=True))
    assert _vip(ok, lay) == []


def test_permissive_mode_allows_via_in_pad_in_router():
    board, init = make_halfbridge()
    ok = dataclasses.replace(board, rules=dataclasses.replace(board.rules, via_in_pad=True))
    P, pl = _layout(ok, init, 1)
    r = route(ok, pl)
    lay = Layout(pl, list(r.tracks), list(r.vias))
    assert r.vias and not [v for v in check(ok, lay) if v.kind == "via_in_pad"]
