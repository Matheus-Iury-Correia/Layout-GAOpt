"""Esquemático conectado (T-063): a conectividade reconstruída do DESENHO tem de ser igual à netlist de entrada."""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request as U
from pathlib import Path

import pytest

from app import boards as B
from app import schematic as S
from app.magic import twin_groups

CASES = json.loads((Path(__file__).parent / "cases" / "netlist_basico.json").read_text(encoding="utf-8"))
OK_CASES = [c for c in CASES if not c["id"].startswith("nl-err")]


def _check(board, edits=None):
    g = S.generate(board, edits)
    edited = S._prepare(board, edits)
    want = {n.name: frozenset(n.pins) for n in edited.nets if n.pins}
    got = [c for c in S.connectivity(g) if c["names"]]             # grupos sem nome = pinos sem rede
    assert {c["pins"] for c in got} == set(want.values())           # mesma partição de pinos: nada ligado a mais nem a menos
    assert all(len(c["names"]) == 1 for c in got)                   # cada grupo carrega um único nome de rede
    assert {next(iter(c["names"])): c["pins"] for c in got} == want
    sem_nome = [c for c in S.connectivity(g) if not c["names"]]
    assert all(len(c["pins"]) == 1 for c in sem_nome)               # pino sem rede nunca é ligado a outro
    return g


@pytest.mark.parametrize("name", ["halfbridge", "inverter", "chain6"])
def test_invariante_de_conectividade_nas_placas(name):
    board, _ = B.load(name)
    _check(board)


@pytest.mark.parametrize("case", OK_CASES, ids=lambda c: c["id"])
def test_invariante_com_edicoes(case):
    board, _ = B.load(case["board"])
    edits = (case.get("scenario") or {}).get("netlist")
    _check(board, edits)


def test_edicao_invalida_levanta_valueerror():
    board, _ = B.load("halfbridge")
    with pytest.raises(ValueError):
        S.generate(board, {"remove": ["ZZ"]})


def _rects(g):
    return {s["ref"]: (s["x"], s["y"], s["x"] + s["w"], s["y"] + s["h"]) for s in g["symbols"]}


@pytest.mark.parametrize("name", ["halfbridge", "inverter"])
def test_sem_sobreposicao_e_fios_fora_dos_corpos(name):
    board, _ = B.load(name)
    g = S.generate(board)
    R = _rects(g)
    refs = sorted(R)
    for i, a in enumerate(refs):
        for b in refs[i + 1:]:
            A, Bb = R[a], R[b]
            assert not (A[0] < Bb[2] and Bb[0] < A[2] and A[1] < Bb[3] and Bb[1] < A[3]), (a, b)
    for w in g["wires"]:
        for p, q in zip(w["pts"], w["pts"][1:]):
            assert p[0] == q[0] or p[1] == q[1], "fio não ortogonal"
            seg = S._norm(tuple(p), tuple(q))
            for ref, r in R.items():
                touching_own = any(s["ref"] == ref and any((pp["x"], pp["y"]) in (tuple(p), tuple(q)) for pp in s["pins"]) for s in g["symbols"])
                assert not S._seg_hits_rect(seg, r, closed=not touching_own), (w["net"], ref)


def test_coordenadas_inteiras_e_grade():
    g = S.generate(B.load("inverter")[0])
    for s in g["symbols"]:
        assert isinstance(s["x"], int) and s["x"] % 10 == 0 and s["y"] % 10 == 0
    for w in g["wires"]:
        assert all(isinstance(c, int) for p in w["pts"] for c in p)
    assert len(g["bounds"]) == 4 and g["bounds"][0] < g["bounds"][2]


def test_determinismo():
    board, _ = B.load("inverter")
    a, b = S.generate(board), S.generate(board)
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def test_tempo_do_inversor():
    board, _ = B.load("inverter")
    t = time.time()
    S.generate(board)
    assert time.time() - t < 2.0


def test_gemeos_alinhados_e_com_mesma_orientacao():
    for name in ("halfbridge", "inverter"):
        board, _ = B.load(name)
        g = S.generate(board)
        by = {s["ref"]: s for s in g["symbols"]}
        for ref, tw in twin_groups(board).items():
            for t in tw:
                assert (by[ref]["kind"], by[ref]["rot"], by[ref]["mirror"]) == (by[t]["kind"], by[t]["rot"], by[t]["mirror"])
        # fases do inversor: blocos idênticos deslocados só em y (conferência visual da simetria)
    board, _ = B.load("inverter")
    by = {s["ref"]: s for s in S.generate(board)["symbols"]}
    FASE_A = ["QHA", "QLA", "RGHA", "RGLA", "UA", "DBA", "CBA", "RPA"]     # peças do bloco de sinal da fase
    offs = set()
    for ph in "BC":                                   # fases: blocos idênticos, só deslocados rigidamente
        d = {(by[r[:-1] + ph]["x"] - by[r]["x"], by[r[:-1] + ph]["y"] - by[r]["y"]) for r in FASE_A}
        assert len(d) == 1, (ph, d)
        offs.add(next(iter(d)))
    assert all(by[r[:-1] + "B"]["kind"] == by[r]["kind"] for r in FASE_A)


def test_portas_de_alimentacao_em_vez_de_fios_longos():
    g = S.generate(B.load("halfbridge")[0])
    nomes = {lb["net"] for lb in g["labels"] if lb["kind"] == "power"}
    assert {"GND", "VIN", "VCC"} <= nomes
    for w in g["wires"]:
        if w["net"] in ("GND", "VIN", "VCC"):
            assert max(abs(w["pts"][0][0] - w["pts"][-1][0]), abs(w["pts"][0][1] - w["pts"][-1][1])) <= 2 * S.STUB


def test_juncao_so_onde_a_rede_se_divide():
    g = S.generate(B.load("halfbridge")[0])
    assert g["junctions"]
    for j in g["junctions"]:
        bracos = 0                                   # segmento que passa pelo ponto conta 2 braços; que termina nele, 1
        for w in g["wires"]:
            if w["net"] != j["net"]:
                continue
            for p, q in zip(w["pts"], w["pts"][1:]):
                x0, y0, x1, y1 = S._norm(tuple(p), tuple(q))
                if x0 <= j["x"] <= x1 and y0 <= j["y"] <= y1:
                    fim = (j["x"], j["y"]) in (tuple(p), tuple(q))
                    bracos += 1 if fim else 2
        assert bracos >= 3, j


def test_conflito_so_permite_cruzamento_perpendicular_interno():
    assert not S._conflict((0, 5, 10, 5), (5, 0, 5, 10))      # cruza no interior: ok
    assert S._conflict((0, 5, 10, 5), (10, 0, 10, 10))        # toca a ponta: proibido
    assert S._conflict((0, 5, 10, 5), (5, 5, 5, 10))          # T sem junção: proibido
    assert S._conflict((0, 5, 10, 5), (8, 5, 20, 5))          # sobreposição colinear: proibido
    assert not S._conflict((0, 5, 10, 5), (11, 5, 20, 5))


def test_endpoint_http():
    from app.server import make_server
    s = make_server(0, persist=False)
    port = s.server_address[1]
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        def post(d):
            r = U.Request(f"http://127.0.0.1:{port}/api/netlist/schematic", json.dumps(d).encode(), {"Content-Type": "application/json"})
            return json.load(U.urlopen(r))
        g = post({"board": "halfbridge", "scenario": {"netlist": {"add": [{"ref": "C9", "footprint": "C0603", "pins": {"1": "VCC", "2": "GND"}}]}}})
        assert "C9" in {x["ref"] for x in g["symbols"]} and g["unit"] == "10mil"
        with pytest.raises(urllib.error.HTTPError) as e:
            post({"board": "halfbridge", "scenario": {"netlist": {"remove": ["ZZ"]}}})
        assert e.value.code == 400
    finally:
        s.shutdown()


def test_simbolos_trazem_desenho_ancoras_e_gemeos():
    """O renderizador do navegador só precisa desta geometria (inclusive de peças sugeridas que ainda não existem na prévia)."""
    board, _ = B.load("halfbridge")
    g = S.generate(board)
    assert g["stub"] == S.STUB
    for s in g["symbols"]:
        assert s["prims"]["ansi"] and len(s["ref_anchor"]) == 2 and len(s["val_anchor"]) == 2 and s["fp"]
    assert all(r in {s["ref"] for s in g["symbols"]} for r in g["twins"])
    gi = S.generate(B.load("inverter")[0])
    assert "QHB" in gi["twins"]["QHA"] and "QHC" in gi["twins"]["QHA"]     # fases do inversor são gêmeas
