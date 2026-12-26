"""Banco de símbolos em data/symbols/*.json (T-062): validação, mapeamento de pads, geometria genérica e edições de apresentação."""
from __future__ import annotations

import json

import pytest

from app import symbols as S
from app.netlist import apply_netlist, is_empty, netlist_json
from engine import library

OBRIGATORIOS = {"resistor", "capacitor", "capacitor_pol", "inductor", "diode", "zener", "led", "nmos", "pmos", "npn", "pnp",
                "opamp", "ic", "connector", "vsource", "power_vcc", "power_gnd", "netlabel"}


def test_todos_os_simbolos_exigidos_existem_e_validam():
    assert OBRIGATORIOS <= set(S.SYMBOLS)
    for f in S.DATA.glob("*.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        assert S.validate(d) == [], f.name
        assert d["kind"] == f.stem


def test_validacao_detecta_defeitos():
    d = json.loads((S.DATA / "resistor.json").read_text(encoding="utf-8"))
    ruim = {**d, "pins": [d["pins"][0], {**d["pins"][1], "role": "1"}]}
    assert any("repetidos" in e for e in S.validate(ruim))
    fora = {**d, "pins": [{**d["pins"][0], "x": -5}, d["pins"][1]]}
    assert any("fora da caixa" in e for e in S.validate(fora))
    sem_grade = {**d, "pins": [{**d["pins"][0], "y": 11}, d["pins"][1]]}
    assert any("grade" in e for e in S.validate(sem_grade))
    assert any("desconhecida" in e for e in S.validate({**d, "prims": {"ansi": [{"t": "xx", "p": []}]}}))


@pytest.mark.parametrize("kind", sorted(OBRIGATORIOS - {"ic", "connector"}))
def test_pin_map_por_ordem_e_por_nome(kind):
    d = S.get(kind)
    pads = [str(i + 1) for i in range(len(d["roles"]))]
    m = S.pin_map(kind, pads)
    assert m is not None and sorted(m) == sorted(d["roles"]) and sorted(m.values()) == sorted(pads)
    assert S.pin_map(kind, list(d["roles"])) == {r: r for r in d["roles"]}   # por nome
    if len(pads) > 1:
        assert S.pin_map(kind, pads[:-1]) is None                            # faltam pads


def test_convencoes_de_pino():
    assert S.pin_map("diode", ["1", "2"]) == {"K": "1", "A": "2"}
    assert S.pin_map("nmos", ["1", "2", "3"]) == {"G": "1", "S": "2", "D": "3"}
    assert S.pin_map("npn", ["1", "2", "3"]) == {"B": "1", "E": "2", "C": "3"}


def test_geometria_de_ic_cresce_com_pinos():
    g8, g16 = S.geometry("ic", [str(i) for i in range(1, 9)]), S.geometry("ic", [str(i) for i in range(1, 17)])
    assert g16["h"] > g8["h"] and len(g16["pins"]) == 16
    assert {p["pad"] for p in g8["pins"]} == {str(i) for i in range(1, 9)}
    for g in (g8, g16, S.geometry("connector", ["1", "2", "3"])):
        assert S.validate({**g, "roles": [p["role"] for p in g["pins"]], "canon": [p["role"] for p in g["pins"]]}) == []
    assert S.geometry("ic", []) is None


def test_geometria_liga_cada_pino_a_um_pad():
    g = S.geometry("nmos", ["1", "2", "3"])
    assert {p["role"]: p["pad"] for p in g["pins"]} == {"G": "1", "S": "2", "D": "3"}


@pytest.mark.parametrize("e", library.entries(), ids=lambda e: e.name)
def test_toda_entrada_da_biblioteca_tem_simbolo_desenhavel(e):
    pads = [p.name for p in e.fp.pads]
    kind = S.default_symbol("X1", e.name, pads)
    assert kind in S.SYMBOLS
    g = S.geometry(kind, pads)
    assert g is not None, (e.name, kind)                       # nunca cai sem desenho: no pior caso é caixa de CI
    assert {p["pad"] for p in g["pins"]} <= set(pads)


def test_simbolo_padrao_por_prefixo():
    assert S.default_symbol("J1", "x", ["1", "2", "3"]) == "connector"
    assert S.default_symbol("R1", "x", ["1", "2"]) == "resistor"
    assert S.default_symbol("U1", "x", ["IN+", "IN-", "OUT", "V+", "V-"]) == "opamp"
    assert S.default_symbol("R1", "x", ["1", "2", "3"]) == "ic"


def _board():
    from app import boards as B
    return B.load("halfbridge")


def test_values_e_mpn_sao_so_apresentacao():
    board, initial = _board()
    edit = {"values": {"Q1": "IRF540"}, "mpn": {"Q1": "IRF540NPBF"}, "symbols": {"Q1": "nmos"}}
    assert is_empty(edit)                                              # fora de is_empty
    out_board = apply_netlist(board, initial, edit)[0]
    assert out_board is board or out_board == board                    # netlist intacta (hash igual)
    from engine.model import netlist_hash
    assert netlist_hash(out_board) == netlist_hash(board)
    ref = board.components[0].ref
    j = netlist_json(board, None, None, {ref: "x" * 99}, {ref: "m" * 99})
    c = next(c for c in j["components"] if c["ref"] == ref)
    assert len(c["value"]) == 60 and len(c["mpn"]) == 60
    assert all(c["geom"] is not None for c in j["components"])          # todo componente tem desenho
    outro = next(c for c in j["components"] if c["ref"] != ref)
    assert outro["value"] == "" and outro["mpn"] == ""
