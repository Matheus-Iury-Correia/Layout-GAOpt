"""Testes do backend da interface (controlador + API HTTP), sem navegador."""
import json
import threading
import time
import urllib.error
import urllib.request as U

import pytest

from app.schema import build_config
from app.server import make_server


@pytest.fixture(scope="module")
def srv():
    s = make_server(0, persist=False)
    port = s.server_address[1]
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{port}", s
    s.shutdown()


def get(base, p):
    return json.load(U.urlopen(base + p))


def post(base, p, d=None, headers=None):
    r = U.Request(base + p, json.dumps(d or {}).encode(), {"Content-Type": "application/json", **(headers or {})})
    return json.load(U.urlopen(r))


def test_config_validation_and_hard_stop_cap():
    assert build_config({"max_seconds": 3600}).max_seconds == 3600
    with pytest.raises(ValueError):
        build_config({"max_seconds": 99999})
    with pytest.raises(ValueError):
        build_config({"inexistente": 1})
    with pytest.raises(ValueError):
        build_config({"mode": "xyz"})


def test_static_and_api(srv):
    base, _ = srv
    assert b"Compactador" in U.urlopen(base + "/").read()
    assert any(b["id"] == "halfbridge" for b in get(base, "/api/boards"))
    assert get(base, "/api/schema")["default_preset"] == "recomendado"
    with pytest.raises(urllib.error.HTTPError) as e:
        U.urlopen(base + "/../app/server.py")
    assert e.value.code in (400, 404)


def test_rejects_foreign_origin(srv):
    base, _ = srv
    with pytest.raises(urllib.error.HTTPError) as e:
        post(base, "/api/runs", {}, headers={"Origin": "http://evil.example"})
    assert e.value.code == 403


def test_run_lifecycle_and_stop(srv):
    base, _ = srv
    r = post(base, "/api/runs", {"board": "halfbridge", "params": {"max_evals": 20, "pop": 6, "max_seconds": 60}})
    for _ in range(900):
        d = get(base, f"/api/runs/{r['id']}")
        if d["status"] in ("done", "failed", "stopped", "timeout"):
            break
        time.sleep(0.1)
    assert d["status"] == "done", d
    sols = get(base, f"/api/runs/{r['id']}/solutions")
    assert sols and all(s["drc"] == 0 for s in sols)
    full = get(base, f"/api/runs/{r['id']}/solutions/0")
    assert full["tracks"] and full["n_vias"] == len(full["vias"])
    # parada pelo usuário
    r2 = post(base, "/api/runs", {"board": "halfbridge", "params": {"max_evals": 20000, "max_seconds": 600}})
    for _ in range(200):                      # a parada só precisa de progresso, não de tempo fixo
        if get(base, f"/api/runs/{r2['id']}")["evals"] > 0:
            break
        time.sleep(0.1)
    assert post(base, f"/api/runs/{r2['id']}/stop")["ok"]
    for _ in range(400):
        d2 = get(base, f"/api/runs/{r2['id']}")
        if d2["status"] in ("done", "failed", "stopped", "timeout"):
            break
        time.sleep(0.1)
    assert d2["status"] == "stopped"


def test_setup_preview_and_run_with_scenario(srv):
    base, _ = srv
    d = get(base, "/api/boards/halfbridge/setup")
    assert d["matrix"]["classes"] == ["signal", "power"] and d["rules"]["locked"]["grid"] == 0.25
    sc = {"rules": {**d["rules"], "ipc_category": "B4",
                    "classes": [{**c, "voltage": 150.0 if c["name"] == "power" else 0.0} for c in d["rules"]["classes"]]}}
    pv = post(base, "/api/setup/preview", {"board": "halfbridge", "scenario": sc})
    cell = pv["matrix"]["cells"][0][1]
    assert cell["mm"] == 0.8 and cell["src"] == "IPC-2221"
    assert pv["netlist_hash"] == d["netlist_hash"]          # regras nunca mudam a netlist
    r = post(base, "/api/runs", {"board": "halfbridge", "scenario": sc,
                                 "params": {"max_evals": 20, "pop": 6, "max_seconds": 60, "diag": True}})
    for _ in range(1200):
        s = get(base, f"/api/runs/{r['id']}")
        if s["status"] in ("done", "failed", "stopped", "timeout"):
            break
        time.sleep(0.1)
    assert s["status"] == "done", s
    assert s["scenario"]["rules"]["ipc_category"] == "B4" and s["cfg"]["diag"] is True
    sols = get(base, f"/api/runs/{r['id']}/solutions")
    assert sols and all(x["drc"] == 0 for x in sols)


def test_invalid_rules_rejected(srv):
    base, _ = srv
    d = get(base, "/api/boards/halfbridge/setup")
    bad = {"rules": {**d["rules"], "classes": [{**d["rules"]["classes"][0], "via_drill": 0.55}, d["rules"]["classes"][1]]}}
    with pytest.raises(urllib.error.HTTPError) as e:
        post(base, "/api/runs", {"board": "halfbridge", "scenario": bad, "params": {"max_evals": 20}})
    assert e.value.code == 400


def test_infeasible_scenario_warns_and_json_stays_valid(srv):
    """400 V + IPC-2221 deixa os footprints sintéticos fora da regra: o aviso aparece e nenhuma resposta traz NaN."""
    base, _ = srv
    d = get(base, "/api/boards/halfbridge/setup")
    sc = {"rules": {**d["rules"], "ipc_category": "B4",
                    "classes": [{**c, "voltage": 400.0 if c["name"] == "power" else 0.0} for c in d["rules"]["classes"]]}}
    pv = post(base, "/api/setup/preview", {"board": "halfbridge", "scenario": sc})
    assert any("footprint" in w["msg"] for w in pv["warnings"])
    r = post(base, "/api/runs", {"board": "halfbridge", "scenario": sc, "params": {"max_evals": 20, "pop": 6, "max_seconds": 60}})
    for _ in range(900):
        raw = U.urlopen(base + f"/api/runs/{r['id']}").read().decode()
        assert "NaN" not in raw
        s = json.loads(raw)
        if s["status"] in ("done", "failed", "stopped", "timeout"):
            break
        time.sleep(0.1)
    assert s["status"] == "done"


def test_kicad_upload_run_and_export(srv, tmp_path):
    """Fluxo do colega: importa .kicad_pcb, otimiza e baixa a solução em JSON e em .kicad_pcb (que reabre no importador)."""
    from pathlib import Path
    from engine.fenolite_io import load_kicad_board
    base, _ = srv
    src = Path(__file__).parent / "data" / "fenolite_routed" / "routed.kicad_pcb"
    req = U.Request(base + "/api/boards/upload?name=teste_export.kicad_pcb", src.read_bytes(), {"Content-Type": "application/octet-stream"})
    up = json.load(U.urlopen(req))
    r = post(base, "/api/runs", {"board": up["id"], "params": {"max_evals": 20, "pop": 6, "max_seconds": 90}})
    for _ in range(1200):
        s = get(base, f"/api/runs/{r['id']}")
        if s["status"] in ("done", "failed", "stopped", "timeout"):
            break
        time.sleep(0.1)
    assert s["status"] == "done", s
    assert get(base, f"/api/runs/{r['id']}/solutions")
    j = json.load(U.urlopen(base + f"/api/runs/{r['id']}/solutions/0/export?format=json"))
    assert j["solution"]["components"] and j["run"]["id"] == r["id"]
    k = U.urlopen(base + f"/api/runs/{r['id']}/solutions/0/export?format=kicad").read().decode()
    out = tmp_path / "saida.kicad_pcb"
    out.write_text(k)
    imp = load_kicad_board(out, margin_mm=5)
    assert {c.ref for c in imp.board.components} == {c.ref for c in load_kicad_board(src, margin_mm=5).board.components}
    (Path(__file__).parent.parent / "runs" / "uploads" / "teste_export.kicad_pcb").unlink(missing_ok=True)


def test_export_kicad_refused_for_synthetic(srv):
    base, _ = srv
    r = post(base, "/api/runs", {"board": "halfbridge", "params": {"max_evals": 20, "pop": 6, "max_seconds": 30}})
    for _ in range(600):
        s = get(base, f"/api/runs/{r['id']}")
        if s["status"] in ("done", "failed"):
            break
        time.sleep(0.1)
    with pytest.raises(urllib.error.HTTPError) as e:
        U.urlopen(base + f"/api/runs/{r['id']}/solutions/0/export?format=kicad")
    assert e.value.code == 400


def test_netlist_edit_preview_and_run(srv):
    base, _ = srv
    d = get(base, "/api/boards/halfbridge/setup")
    edit = {"remove": ["RP"], "add": [{"ref": "C9", "footprint": "C0603", "pins": {"1": "VCC", "2": "GND"}}],
            "connect": [{"ref": "RG1", "pad": "2", "net": "GL"}], "lock": ["U1"]}
    sc = {"rules": d["rules"], "netlist": edit}
    pv = post(base, "/api/setup/preview", {"board": "halfbridge", "scenario": sc})
    refs = [c["ref"] for c in pv["netlist"]["components"]]
    assert "RP" not in refs and "C9" in refs
    assert pv["netlist_report"]["hash_before"] == d["netlist_hash"] != pv["netlist_report"]["hash_after"]
    assert pv["base_netlist_hash"] == d["netlist_hash"]
    assert {c["ref"] for c in pv["initial"]["components"]} == set(refs)
    assert next(c for c in pv["netlist"]["components"] if c["ref"] == "U1")["fixed"]
    with pytest.raises(urllib.error.HTTPError) as e:     # edição inválida: 400 com mensagem, não 500
        post(base, "/api/setup/preview", {"board": "halfbridge", "scenario": {"netlist": {"remove": ["ZZ"]}}})
    assert e.value.code == 400
    with pytest.raises(urllib.error.HTTPError) as e:
        post(base, "/api/runs", {"board": "halfbridge", "scenario": {"netlist": {"remove": ["ZZ"]}}, "params": {"max_evals": 20}})
    assert e.value.code == 400
    r = post(base, "/api/runs", {"board": "halfbridge", "scenario": sc, "params": {"max_evals": 20, "pop": 6, "max_seconds": 60}})
    for _ in range(1200):
        s = get(base, f"/api/runs/{r['id']}")
        if s["status"] in ("done", "failed", "stopped", "timeout"):
            break
        time.sleep(0.1)
    assert s["status"] == "done", s
    sols = get(base, f"/api/runs/{r['id']}/solutions")
    assert sols and all(x["drc"] == 0 for x in sols)
    sol0 = get(base, f"/api/runs/{r['id']}/solutions/0")
    assert {c["ref"] for c in sol0["components"]} == set(refs)
    assert s["scenario"]["netlist"]["remove"] == ["RP"]


def test_netlist_suggest_endpoint(srv):
    base, _ = srv
    sc = {"netlist": {"add": [{"ref": "RGS1", "footprint": "R0603", "pins": {"1": "GHQ", "2": "SW"}}]}}
    s = post(base, "/api/netlist/suggest", {"board": "halfbridge", "scenario": sc})["suggestions"]
    assert len(s) == 1 and s[0]["add"][0]["pins"] == {"1": "GLQ", "2": "GND"}
    # aplicar a sugestão e pedir de novo: nada a sugerir; e a edição completa roda no preview
    sc["netlist"]["add"] += s[0]["add"]
    assert post(base, "/api/netlist/suggest", {"board": "halfbridge", "scenario": sc})["suggestions"] == []
    assert post(base, "/api/setup/preview", {"board": "halfbridge", "scenario": sc})["netlist"]["components"]
    with pytest.raises(urllib.error.HTTPError) as e:
        post(base, "/api/netlist/suggest", {"board": "halfbridge", "scenario": {"netlist": {"remove": ["ZZ"]}}})
    assert e.value.code == 400


def test_quadros_ao_vivo_e_solucao_parcial():
    """Quadros antigos perdem trilhas (memória) e o quadro final vira solução parcial não verificada."""
    from app.controller import LIVE_KEEP_FULL, RunManager
    m = RunManager.__new__(RunManager)

    class R:
        frames: list = []

        def push(self, *_a):
            pass
    r = R()
    r.frames = []
    for g in range(LIVE_KEEP_FULL + 2):
        m._add_frame(r, {"gen": g, "tracks": [1], "vias": [2], "area": 1.0, "length": 2.0, "n_vias": 0, "hv": 0.1, "t": g, "evals": g})
    assert all(not f["tracks"] for f in r.frames[:-LIVE_KEEP_FULL])
    assert all(f["tracks"] for f in r.frames[-LIVE_KEEP_FULL:])
    s = m._frame_solution(r.frames[-1])
    assert s["drc"] == -1 and s["partial"] and "gen" not in s
