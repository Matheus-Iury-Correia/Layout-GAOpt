"""BOM em XLSX por gathering (T-069). Fixtures inventadas, geradas por write_xlsx; sem dado real de cliente."""
from __future__ import annotations

import io
import json
import threading
import urllib.request
import zipfile

import pytest

from app import bom
from app import boards as B
from app.controller import Run
from app.server import make_server
from engine.ga import GAConfig

CAB = ["Designator", "Gathering", "Valor", "MPN", "Footprint"]


def _rows(itens, cab=CAB):
    return [cab] + [list(i) for i in itens]


def _mapa(cab=CAB):
    return bom.suggest_mapping(cab)


def shunt_bom(gath="Shunt", base=500, fp_extra=None):
    """9 itens do shunt_diferencial com designators da 'empresa' (RSH=IC...: apenas inventados)."""
    b, _ = B.load("shunt_diferencial")
    itens, refmap = [], {}
    pref = {"RSH": "R", "U1": "IC"}
    for k, c in enumerate(sorted(b.components, key=lambda c: c.ref)):
        d = f"{pref.get(c.ref, c.ref[0])}{base + k}"
        fp = {"RSH": "2512", "U1": "SOT23-5"}.get(c.ref, "0603")
        itens.append((d, gath, f"v{k}", f"MPN-{k}", (fp_extra or {}).get(c.ref, fp)))
        refmap[c.ref] = d
    return b, itens, refmap


def test_a_xlsx_ida_e_volta():
    rows = [["Designator", "Descrição", "Obs"], ["R1", "Resistência 1 kΩ", ""], ["", "só aqui", "x"], ["C2", 3, 4.5]]
    got = bom.read_xlsx(bom.write_xlsx("BOM", rows))
    assert list(got) == ["BOM"]
    assert got["BOM"] == [["Designator", "Descrição", "Obs"], ["R1", "Resistência 1 kΩ", ""], ["", "só aqui", "x"], ["C2", "3", "4.5"]]


def test_b_recusa_entradas_perigosas():
    with pytest.raises(ValueError, match="zip"):
        bom.read_xlsx(b"isto nao e um xlsx")
    ok = bom.write_xlsx("BOM", [["a"]])
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(ok)) as z, zipfile.ZipFile(buf, "w") as o:
        for n in z.namelist():
            raw = z.read(n)
            if n == "xl/worksheets/sheet1.xml":
                raw = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]>' + raw.split(b"?>", 1)[1]
            o.writestr(n, raw)
    with pytest.raises(ValueError, match="DOCTYPE"):
        bom.read_xlsx(buf.getvalue())
    big = io.BytesIO()
    with zipfile.ZipFile(big, "w", zipfile.ZIP_DEFLATED) as o:
        o.writestr("xl/x.bin", b"0" * (21 * 1024 * 1024))
    with pytest.raises(ValueError, match="20 MB"):
        bom.read_xlsx(big.getvalue())
    with pytest.raises(ValueError, match="linhas"):
        bom.read_xlsx(bom.write_xlsx("BOM", [["a"]] * 6), max_rows=3)


def test_c_parse_cabecalho_lista_intervalo_duplicado():
    cab = ["  designator ", "GATHERING", "Valor", "MPN", "Encapsulamento"]
    rows = _rows([("R512, R513", "MCU", "10k", "", "0603"), ("R514-R516", "MCU", "", "", "0603"), ("IC500", "MCU", "", "", ""),
                  ("", "MCU", "", "", ""), ("C500", "", "", "", "")], cab)
    r = bom.parse_bom(rows, bom.suggest_mapping(cab))
    assert [i["designator"] for i in r["items"]] == ["R512", "R513", "IC500"]
    assert any("intervalo" in w for w in r["warnings"]) and any("designator vazio" in w for w in r["warnings"])
    assert any("sem gathering" in w for w in r["warnings"])
    dup = bom.parse_bom(_rows([("R1", "A", "", "", ""), ("R1", "B", "", "", "")]), _mapa())
    assert any("duplicado" in e for e in dup["errors"])
    assert bom.parse_bom(_rows([("R1", "A", "", "", "")], ["X", "Y"]), {})["errors"]


def test_d_bloco_numerico_do_gathering():
    ok = bom.parse_bom(_rows([("IC500", "MCU", "", "", ""), ("R501", "MCU", "", "", ""), ("C599", "MCU", "", "", "")]), _mapa())
    g = ok["gatherings"]["MCU"]
    assert not [w for w in ok["warnings"] if "espalhado" in w] and (g["bloco_min"], g["bloco_max"], g["n"]) == (500, 599, 3)
    mix = bom.parse_bom(_rows([("IC500", "MCU", "", "", ""), ("R501", "MCU", "", "", ""), ("R502", "MCU", "", "", ""), ("R601", "MCU", "", "", "")]), _mapa())
    assert mix["gatherings"]["MCU"]["fora"] == ["R601"] and any("R601" in w for w in mix["warnings"])
    assert [i["gathering"] for i in mix["items"]] == ["MCU"] * 4          # a coluna manda, não o número


@pytest.mark.parametrize("bid", ["halfbridge", "shunt_diferencial"])
def test_e_match_completo(bid):
    b, _ = B.load(bid)
    fpn = {c.ref: ("2512" if c.fp.name == "2512" else c.fp.name) for c in b.components}
    itens = [(f"X{500 + k}", "G", "", "", fpn[c.ref]) for k, c in enumerate(sorted(b.components, key=lambda c: c.ref))]
    refmap = {c.ref: f"X{500 + k}" for k, c in enumerate(sorted(b.components, key=lambda c: c.ref))}
    p = bom.parse_bom(_rows(itens), _mapa())
    r = bom.match_circuit(b, p["items"], "G", refmap)
    assert r["sem_bom"] == [] and r["sem_placa"] == [] and r["erros"] == []
    assert {m["fp_status"] for m in r["matched"]} == {"ok"} and r["resumo"]["casados"] == len(b.components)
    assert all(m["symbol"] for m in r["matched"])


def test_f_footprint_apelido_incompativel_desconhecido():
    b, itens, refmap = shunt_bom(fp_extra={"R1": "R0603", "R2": "1206", "R3": "texto livre", "R4": ""})
    p = bom.parse_bom(_rows(itens), _mapa())
    st = {m["ref"]: m["fp_status"] for m in bom.match_circuit(b, p["items"], "Shunt", refmap)["matched"]}
    assert st["R1"] == "ok" and st["R2"] == "incompativel" and st["R3"] == "desconhecido" and st["R4"] == "desconhecido"
    assert st["RSH"] == "ok" and st["U1"] == "ok"


def test_g_sugestao_so_com_um_candidato():
    b, _ = B.load("shunt_diferencial")           # R1..R4 são 0603 iguais; CD, CF e C2 também resolvem para 0603
    its = [("A1", "G", "1k", "", "0603"), ("A2", "G", "2k", "", "0603"), ("A3", "G", "3k", "", "0603"), ("A4", "G", "4k", "", "0603")]
    p = bom.parse_bom(_rows(its), _mapa())
    caps = {"CD": "100n", "CF": "100n", "C2": "100n"}
    assert bom.match_circuit(b, p["items"], "G", {}, values={})["sugestoes"] == []            # 7 candidatos por item: ambíguo
    com = bom.match_circuit(b, p["items"], "G", {}, values={"R1": "1k", "R2": "2k", "R3": "3k", "R4": "4k", **caps})
    assert {(s["ref"], s["designator"]) for s in com["sugestoes"]} == {("R1", "A1"), ("R2", "A2"), ("R3", "A3"), ("R4", "A4")}
    dup = bom.match_circuit(b, p["items"], "G", {}, values={"R1": "1k", "R2": "1k", "R3": "3k", "R4": "4k", **caps})
    assert {(s["ref"], s["designator"]) for s in dup["sugestoes"]} == {("R3", "A3"), ("R4", "A4")}   # A1 serve a R1 e R2: ambíguo


def test_h_refmap_invalido_vira_erro():
    b, itens, refmap = shunt_bom()
    p = bom.parse_bom(_rows(itens), _mapa())
    mapa = {k: v for k, v in refmap.items() if k not in ("R1", "R2")}
    mapa.update({"ZZ9": "R500", "R1": "NAO1", "R2": refmap["R3"]})      # R2 repete o designator de R3 (que entra antes na ordem do dicionário)
    r = bom.match_circuit(b, p["items"], "Shunt", mapa)
    assert len(r["erros"]) == 3 and "R2" not in {m["ref"] for m in r["matched"]} and "R3" in {m["ref"] for m in r["matched"]}


def test_j_designators_identicos_sem_refmap():
    b, _ = B.load("shunt_diferencial")
    its = [(c.ref, "G", "", "", c.fp.name) for c in b.components]
    p = bom.parse_bom(_rows(its), _mapa())
    r = bom.match_circuit(b, p["items"], "G", {})
    assert r["resumo"]["casados"] == len(b.components) and r["sem_bom"] == []


def _post(base, path, body, ctype="application/json"):
    req = urllib.request.Request(base + path, data=body, method="POST", headers={"Content-Type": ctype})
    with urllib.request.urlopen(req) as f:
        return json.loads(f.read())


def test_i_endpoints_e_exportacao():
    srv = make_server(0, persist=False)
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        b, itens, refmap = shunt_bom()
        rows = _rows(itens)
        x = bom.write_xlsx("BOM", rows)
        pr = _post(base, "/api/bom/parse", x, "application/octet-stream")
        assert pr["sheets"] == ["BOM"] and pr["header"] == CAB and pr["suggested_mapping"]["designator"] == "Designator"
        m = _post(base, "/api/bom/match", json.dumps({"board": "shunt_diferencial", "rows": pr["rows"], "mapping": pr["suggested_mapping"],
                                                      "gathering": "Shunt", "refmap": refmap}).encode())
        assert m["match"]["resumo"]["casados"] == 9 and m["match"]["sem_bom"] == [] and m["apply"]["values"]["R1"]
        assert m["parse"]["gatherings"]["Shunt"]["bloco_min"] == 500
        # exportação: execução fabricada com uma solução
        board, ini = B.load("shunt_diferencial")
        refs = sorted(c.ref for c in board.components)
        sol = {"components": [{"ref": r, "x": 1.5 + i, "y": 2.0, "rot": 90, "layer": 0} for i, r in enumerate(refs)], "tracks": [], "vias": []}
        run = Run("rbom", "shunt_diferencial", GAConfig.recommended(pop=4, max_evals=4, seed=1), "teste bom", {
            "bom": {"gathering": "Shunt", "refmap": {**refmap, "R4": "R9"}}, "netlist": {"values": {"R1": "10k"}, "mpn": {"R1": "ABC"}}})
        run.solutions = [sol]
        srv.manager.runs["rbom"] = run
        with urllib.request.urlopen(base + "/api/runs/rbom/solutions/0/export?format=bom") as f:
            data = f.read()
        got = bom.read_xlsx(data)["BOM"]
        assert got[0][:3] == ["Designator", "Gathering", "Valor"]
        des = [r[0] for r in got[1:]]
        assert des == sorted(des, key=bom.natural_key) and "R9" in des and "IC508" in des
        l1 = next(r for r in got[1:] if r[0] == refmap["R1"])
        assert l1[1:5] == ["Shunt", "10k", "ABC", "R0603"] and l1[8] == "TOP" and l1[7] == "90"
    finally:
        srv.shutdown()
