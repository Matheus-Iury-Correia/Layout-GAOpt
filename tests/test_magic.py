"""Botão mágico: completar simetrias da netlist editada."""
import pytest

from app import boards as B
from app import magic as M
from app.netlist import apply_netlist


def _sug(edit, bid="halfbridge"):
    b, i = B.load(bid)
    e, _, _ = apply_netlist(b, i, edit)
    return b, i, e, M.suggest(b, e)


def _apply(b, i, edit, sugs):
    e2 = dict(edit)
    e2["add"] = list(edit.get("add", [])) + [a for s in sugs for a in s["add"]]
    return apply_netlist(b, i, e2)[0]


def test_twins_halfbridge():
    b, _ = B.load("halfbridge")
    g = M.twin_groups(b)
    assert g["Q1"] == ["Q2"] and g["RG1"] == ["RG2"] and "RP" not in g and "CIN" not in g


def test_gate_source_resistor_mirrored():
    *_, s = _sug({"add": [{"ref": "RGS1", "footprint": "R0603", "pins": {"1": "GHQ", "2": "SW"}}]})
    assert len(s) == 1 and s[0]["add"][0]["ref"] == "RGS2" and s[0]["add"][0]["pins"] == {"1": "GLQ", "2": "GND"}


def test_turn_on_off_diode_mirrored_with_polarity():
    *_, s = _sug({"add": [{"ref": "DG1", "footprint": "SOD123", "pins": {"1": "GH", "2": "GHQ"}}]})
    assert s[0]["add"][0]["pins"] == {"1": "GL", "2": "GLQ"}


def test_group_with_internal_net_mirrored_and_idempotent():
    edit = {"add": [{"ref": "R9", "footprint": "R0603", "pins": {"1": "GHQ", "2": "NOVA"}},
                    {"ref": "C9", "footprint": "C0603", "pins": {"1": "NOVA", "2": "SW"}}]}
    b, i, e, s = _sug(edit)
    assert len(s) == 1 and len(s[0]["add"]) == 2
    nets = {a["pins"][k] for a in s[0]["add"] for k in a["pins"]}
    assert "NOVA_Q2" in nets and "GLQ" in nets and "GND" in nets
    e2 = _apply(b, i, edit, s)
    assert M.suggest(b, e2) == []                      # depois de aplicar, nada mais a sugerir


def test_already_mirrored_or_unmappable_gives_nothing():
    both = {"add": [{"ref": "RGS1", "footprint": "R0603", "pins": {"1": "GHQ", "2": "SW"}},
                    {"ref": "RGS2", "footprint": "R0603", "pins": {"1": "GLQ", "2": "GND"}}]}
    assert _sug(both)[3] == []
    assert _sug({"add": [{"ref": "C9", "footprint": "C0603", "pins": {"1": "BOOT", "2": "GND"}}]})[3] == []   # rede de sinal sem gêmea
    assert _sug({})[3] == []


def test_inverter_phase_and_half_targets():
    *_, s = _sug({"add": [{"ref": "RGSA", "footprint": "R0603", "pins": {"1": "GHQA", "2": "SWA"}}]}, "inverter")
    got = {tuple(x["add"][0]["pins"].values()) for x in s}
    assert ("GHQB", "SWB") in got and ("GHQC", "SWC") in got and ("GLQA", "GND") in got
    refs = [x["add"][0]["ref"] for x in s]
    assert len(set(refs)) == len(refs)


@pytest.mark.parametrize("bid", ["halfbridge", "inverter", "chain6", "chain20"])
def test_never_crashes_and_applies_cleanly(bid):
    import random
    from tools.cases import random_edit
    rng = random.Random(5)
    b, i = B.load(bid)
    for _ in range(40):
        edit = random_edit(rng, b, i)
        try:
            e, _, _ = apply_netlist(b, i, edit)
        except ValueError:
            continue
        s = M.suggest(b, e)
        e2 = _apply(b, i, edit, s)        # aplicar tudo nunca gera edição inválida
        assert e2 is not None
