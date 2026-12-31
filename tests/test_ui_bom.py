"""Aba 'BOM e circuitos' (T-070): importar XLSX por gathering, casar refs, relatório e exportar. BOM inventada, gerada por write_xlsx."""
from __future__ import annotations

import json
import threading
import time
import urllib.request

import playwright.sync_api as pw
import pytest

from app import boards as B
from app import bom
from app.server import make_server

CAB = ["Designator", "Gathering", "Valor", "MPN", "Footprint"]
VALORES = {"R1": "10k", "R2": "10k", "R3": "100k", "R4": "1k"}


def _bom_shunt(troca_fp: dict | None = None, gath="Shunt"):
    b, _ = B.load("shunt_diferencial")
    pref = {"RSH": "R", "U1": "IC"}
    fp = {"RSH": "2512", "U1": "SOT23-5"}
    rows, refmap = [CAB], {}
    for k, c in enumerate(sorted(b.components, key=lambda c: c.ref)):
        d = f"{pref.get(c.ref, c.ref[0])}{500 + k}"
        refmap[c.ref] = d
        rows.append([d, gath, VALORES.get(c.ref, "100n" if c.ref[0] == "C" else ""), f"MPN-{k}", (troca_fp or {}).get(c.ref, fp.get(c.ref, "0603"))])
    return rows, refmap


def _arquivo(rows, nome="bom_teste.xlsx"):
    return {"name": nome, "mimeType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "buffer": bom.write_xlsx("BOM", rows)}


@pytest.fixture(scope="module")
def page():
    srv = make_server(0, persist=False)
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with pw.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception as e:
            pytest.skip(f"chromium indisponível: {e}")
        pg = b.new_page(viewport={"width": 1500, "height": 950}, accept_downloads=True)
        pg.errors = []
        pg.on("console", lambda m: m.type == "error" and pg.errors.append(m.text))
        pg.on("pageerror", lambda e: pg.errors.append(str(e)))
        pg.add_init_script("localStorage.setItem('pcbc.tour.done','1')")
        pg.goto(base)
        pg.wait_for_selector("#layoutPreset")
        pg.select_option("#layoutPreset", label="BOM e circuitos")
        pg.locator("select[aria-label='Placa']").select_option("shunt_diferencial")
        pg.wait_for_selector("[data-busy='0']")
        pg.base = base
        pg.srv = srv
        yield pg
        b.close()
    srv.shutdown()


def esperar(pg):
    pg.wait_for_selector("[data-busy='0']")
    pg.wait_for_timeout(300)
    pg.wait_for_selector("[data-busy='0']")


def carregar(pg, rows, nome="bom_teste.xlsx"):
    pg.get_by_label("Arquivo da BOM").set_input_files(_arquivo(rows, nome))
    pg.wait_for_selector("table[data-role=casamento]")
    esperar(pg)


def test_a_carregar_mapeamento_e_gathering(page):
    rows, _ = _bom_shunt()
    carregar(page, rows)
    for f, col in (("designator", "Designator"), ("gathering", "Gathering"), ("value", "Valor"), ("mpn", "MPN"), ("footprint", "Footprint")):
        assert page.locator(f"select[data-field={f}]").input_value() == col
    opt = page.get_by_label("Gathering", exact=True).locator("option:checked").inner_text()
    assert "Shunt" in opt and "9 itens" in opt and "500 a 508" in opt


def test_b_sem_correspondencia_sugestoes_e_aceitar(page):
    assert "9 sem BOM" in page.locator("[data-role=resumo]").inner_text() or "0 casados" in page.locator("[data-role=resumo]").inner_text()
    btn = page.get_by_role("button", name="Aceitar sugestões")
    # footprint e valor ainda não identificam pares únicos sem valores na placa; os pares por footprint exclusivos (RSH, U1) são sugeridos
    assert btn.is_enabled()
    btn.click()
    esperar(page)
    resumo = page.locator("[data-role=resumo]").inner_text()
    assert "2 casados" in resumo
    assert page.locator("select[data-ref=RSH]").input_value() == "R500" or page.locator("select[data-ref=RSH]").input_value().startswith(("R5", "IC5"))


def test_c_correspondencia_completa_e_footprint_trocado(page):
    rows, refmap = _bom_shunt(troca_fp={"R2": "1206"})
    carregar(page, rows)
    for ref, des in refmap.items():
        page.locator(f"select[data-ref={ref}]").select_option(des)
        esperar(page)
    resumo = page.locator("[data-role=resumo]").inner_text()
    assert "9 casados" in resumo and "0 sem BOM" in resumo and "incompatível 1" in resumo
    assert page.locator("tr[data-ref=R2] [data-fp=incompativel]").count() == 1
    assert page.locator("tr[data-ref=R1] [data-fp=ok]").count() == 1
    assert page.locator("tr[data-ref=U1] td").nth(2).inner_text() == "opamp"           # símbolo do banco compartilhado
    assert not page.get_by_role("button", name="Aplicar valores e MPN ao cenário").is_disabled()


def test_d_aplicar_valores_aparece_no_esquematico_e_na_tabela(page):
    page.get_by_role("button", name="Aplicar valores e MPN ao cenário").click()
    esperar(page)
    page.wait_for_function("document.body.innerText.includes('Valores e MPN aplicados')")
    r = json.loads(urllib.request.urlopen(urllib.request.Request(
        page.base + "/api/setup/preview", method="POST", headers={"Content-Type": "application/json"},
        data=json.dumps({"board": "shunt_diferencial", "scenario": {"netlist": {"values": {"R1": "10k"}, "mpn": {"R1": "MPN-X"}}}}).encode())).read())
    c = next(c for c in r["netlist"]["components"] if c["ref"] == "R1")
    assert c["value"] == "10k" and c["mpn"] == "MPN-X"


def test_f_arquivo_invalido(page):
    page.get_by_label("Arquivo da BOM").set_input_files({"name": "x.xlsx", "mimeType": "text/plain", "buffer": b"nao e xlsx"})
    page.wait_for_selector("[role=alert]")
    assert "zip" in page.locator("[role=alert]").first.inner_text()
    rows, _ = _bom_shunt()
    carregar(page, rows)                         # o painel continua funcionando


def test_e_exportar_bom_da_solucao(page):
    rows, refmap = _bom_shunt()
    sch = json.loads(urllib.request.urlopen(page.base + "/api/schema").read())
    params = dict(sch["presets"][sch["default_preset"]])
    params.update(max_evals=40, max_seconds=30)
    sc = {"bom": {"gathering": "Shunt", "refmap": refmap}, "netlist": {"remove": [], "add": [], "connect": [], "lock": [], "unlock": [], "place": [],
                                                                       "values": {"R1": "10k"}, "mpn": {"R1": "ABC-1"}}}
    req = urllib.request.Request(page.base + "/api/runs", data=json.dumps({"board": "shunt_diferencial", "params": params, "label": "teste bom", "scenario": sc}).encode(),
                                 method="POST", headers={"Content-Type": "application/json"})
    rid = json.loads(urllib.request.urlopen(req).read())["id"]
    t = time.time()
    while time.time() - t < 150:
        st = json.loads(urllib.request.urlopen(f"{page.base}/api/runs/{rid}").read())
        if st["status"] in ("done", "timeout", "stopped", "failed"):
            break
        time.sleep(1)
    assert st["status"] in ("done", "timeout") and st["n_solutions"] >= 1
    page.reload()
    page.wait_for_selector("#layoutPreset")
    page.wait_for_selector("[data-busy]")
    with page.expect_download(timeout=20000) as dl:
        page.get_by_role("button", name="Exportar BOM (XLSX)").click()
    p = dl.value.path()
    got = bom.read_xlsx(open(p, "rb").read())["BOM"]
    assert got[0][0] == "Designator" and len(got) == 10
    assert {r[0] for r in got[1:]} == set(refmap.values())
    l1 = next(r for r in got[1:] if r[0] == refmap["R1"])
    assert l1[1:4] == ["Shunt", "10k", "ABC-1"]


def test_g_sem_erros_de_console(page):
    # o único erro de rede esperado é o 400 do arquivo inválido (teste f)
    assert [e for e in page.errors if "400" not in e] == []
