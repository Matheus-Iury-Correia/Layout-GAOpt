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
    r = post(base, "/api/runs", {"board": "halfbridge", "params": {"max_evals": 40, "pop": 8, "max_seconds": 60}})
    for _ in range(90):
        d = get(base, f"/api/runs/{r['id']}")
        if d["status"] in ("done", "failed", "stopped", "timeout"):
            break
        time.sleep(1)
    assert d["status"] == "done", d
    sols = get(base, f"/api/runs/{r['id']}/solutions")
    assert sols and all(s["drc"] == 0 for s in sols)
    full = get(base, f"/api/runs/{r['id']}/solutions/0")
    assert full["tracks"] and full["n_vias"] == len(full["vias"])
    # parada pelo usuário
    r2 = post(base, "/api/runs", {"board": "halfbridge", "params": {"max_evals": 20000, "max_seconds": 600}})
    time.sleep(4)
    assert post(base, f"/api/runs/{r2['id']}/stop")["ok"]
    for _ in range(40):
        d2 = get(base, f"/api/runs/{r2['id']}")
        if d2["status"] in ("done", "failed", "stopped", "timeout"):
            break
        time.sleep(1)
    assert d2["status"] == "stopped"
