"""Esquemático Altium no navegador (T-064): renderização, seleção de rede, gêmeos, sugestões tracejadas, edição, ligação e exportação.
Usa Playwright (instalado no ambiente de desenvolvimento); sem ele, os testes são pulados."""
from __future__ import annotations

import json
import threading
import urllib.request as U
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

pw = pytest.importorskip("playwright.sync_api")
from app.server import make_server  # noqa: E402

REF = Path(__file__).resolve().parent.parent / "docs" / "referencias"


@pytest.fixture(scope="module")
def page():
    srv = make_server(0, persist=False)
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with pw.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception as e:  # navegador ausente: não é falha do projeto
            pytest.skip(f"chromium indisponível: {e}")
        pg = b.new_page(viewport={"width": 1500, "height": 950}, accept_downloads=True)
        pg.errors = []
        pg.on("console", lambda m: m.type == "error" and pg.errors.append(m.text))
        pg.on("pageerror", lambda e: pg.errors.append(str(e)))
        pg.add_init_script("localStorage.setItem('pcbc.tour.done','1')")
        pg.goto(base)
        pg.wait_for_selector("#layoutPreset")
        pg.select_option("#layoutPreset", label="Netlist e esquemático")
        pg.get_by_role("tab", name="Esquemático").first.click()
        pg.wait_for_selector("svg[data-sch] g.sch-sym")
        pg.base = base
        yield pg
        b.close()
    srv.shutdown()


def api_geo(base, board, scenario=None):
    r = U.Request(base + "/api/netlist/schematic", json.dumps({"board": board, "scenario": scenario}).encode(), {"Content-Type": "application/json"})
    return json.load(U.urlopen(r))


def desfazer_tudo(pg):
    pg.get_by_role("button", name="Desfazer tudo").click()
    pg.wait_for_function("document.body.innerText.includes('0 edição')")
    pg.wait_for_timeout(600)                                                   # prévia e redesenho debounced


def counts(pg):
    return pg.evaluate("""() => { const s = document.querySelector('svg[data-sch]');
      return {sym: s.querySelectorAll('g.sch-sym').length, wires: s.querySelectorAll('polyline.sch-wire').length,
              junc: s.querySelectorAll('.sch-junc').length, labels: s.querySelectorAll('g.sch-label').length}; }""")


def test_contagens_iguais_a_geometria(page):
    g = api_geo(page.base, "halfbridge")
    c = counts(page)
    assert c == {"sym": len(g["symbols"]), "wires": len(g["wires"]), "junc": len(g["junctions"]), "labels": len(g["labels"])}
    assert page.locator("svg[data-sch] .sch-ref", has_text="RG1").count() == 1       # designador visível
    assert page.locator("svg[data-sch] .sch-pin").count() > 0                          # números de pino dos CIs
    page.screenshot(path=str(REF / "T-064_meiaponte.png"))


def test_destaque_de_rede_e_selecao_cruzada(page):
    assert page.locator("svg[data-sch] polyline.hot").count() == 0
    page.locator("svg[data-sch] .sch-hit polyline[data-net='SW']").first.click(force=True)
    page.wait_for_function("document.querySelectorAll('svg[data-sch] polyline.hot').length > 0")
    hot = page.evaluate("[...document.querySelectorAll('svg[data-sch] polyline.hot')].map(e => e.dataset.net)")
    assert hot and set(hot) == {"SW"}
    page.locator("svg[data-sch] g.sch-sym[data-ref='Q1'] .sch-ref").click()
    page.wait_for_function("document.querySelector(\"svg[data-sch] g.sch-sym[data-ref='Q1'] rect[stroke-dasharray]\")")
    page.mouse.click(5, 5)                                                              # clique fora não deve quebrar
    page.evaluate("document.querySelector('svg[data-sch] .sch-bg').dispatchEvent(new MouseEvent('click', {bubbles: true}))")
    page.wait_for_function("document.querySelectorAll('svg[data-sch] polyline.hot').length === 0")


def test_zoom_e_ajustar(page):
    vb0 = page.evaluate("document.querySelector('svg[data-sch]').getAttribute('viewBox')")
    box = page.locator("svg[data-sch]").bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.wheel(0, -300)
    vb1 = page.evaluate("document.querySelector('svg[data-sch]').getAttribute('viewBox')")
    assert vb1 != vb0 and float(vb1.split()[2]) < float(vb0.split()[2])
    page.get_by_role("button", name="Ajustar vista").click()
    assert page.evaluate("document.querySelector('svg[data-sch]').getAttribute('viewBox')") == vb0


def test_gemeos_tem_cor_e_letra(page):
    page.get_by_role("button", name="Gêmeos A/B").click()
    page.wait_for_function("document.querySelectorAll('svg[data-sch] g.sch-sym text').length > 0")
    letras = page.evaluate("[...document.querySelectorAll('svg[data-sch] g.sch-sym > text')].map(t => t.textContent).filter(t => t === 'A' || t === 'B')")
    assert "A" in letras and "B" in letras
    page.get_by_role("button", name="Gêmeos A/B").click()


def esperar_quieto(pg):
    """Espera o painel de netlist assentar (prévia e sugestões sem pedido pendente): evita clicar em elemento prestes a ser recriado."""
    pg.wait_for_selector("[data-busy='0']")
    pg.wait_for_timeout(250)
    pg.wait_for_selector("[data-busy='0']")


def adicionar_rgs1(pg):
    pg.get_by_role("tab", name="Tabela").first.click()
    pg.get_by_placeholder("Ref (ex.: C9)").fill("RGS1")
    pg.get_by_label("Footprint").select_option("R0603")
    pg.locator("input[data-pad='1']").fill("GHQ")
    pg.locator("input[data-pad='2']").fill("SW")
    pg.get_by_role("button", name="Adicionar", exact=True).click()
    pg.wait_for_function("document.body.innerText.includes('1 edição')")
    esperar_quieto(pg)


def abrir_sugestao(pg):
    pg.get_by_role("button", name="Completar simetria").click()
    try:
        pg.wait_for_selector("text=Simetrias que parecem faltar", timeout=3000)
    except Exception:                      # o botão alterna: um teste anterior pode ter deixado o painel de sugestões aberto
        pg.get_by_role("button", name="Completar simetria").click()
        pg.wait_for_selector("text=Simetrias que parecem faltar")
    pg.get_by_role("tab", name="Esquemático").first.click()
    chk = pg.locator(".hint-box input[type=checkbox]").first
    chk.wait_for()
    if not chk.is_checked():               # a recusa é lembrada pelo painel entre testes
        chk.evaluate("e => e.click()")
    pg.wait_for_selector("svg[data-sch] g.sch-sym.ghost")
    esperar_quieto(pg)


def test_sugestao_aparece_tracejada_e_some_ao_recusar(page):
    adicionar_rgs1(page)
    abrir_sugestao(page)
    assert page.locator("svg[data-sch] g.sch-sym.ghost").count() == 1
    assert page.locator("svg[data-sch] polyline[stroke-dasharray]").count() >= 1       # fios propostos tracejados
    page.locator(".hint-box input[type=checkbox]").first.evaluate("e => e.click()")                     # recusar
    page.wait_for_function("document.querySelectorAll('svg[data-sch] g.sch-sym.ghost').length === 0", timeout=5000)
    desfazer_tudo(page)


def test_sugestao_recusar_e_aceitar_repetidas_vezes(page):
    adicionar_rgs1(page)
    abrir_sugestao(page)
    chk = page.locator(".hint-box input[type=checkbox]").first
    for _ in range(5):
        chk.evaluate("e => e.click()")
        page.wait_for_function("document.querySelectorAll('svg[data-sch] g.sch-sym.ghost').length === 0", timeout=5000)
        page.locator(".hint-box input[type=checkbox]").first.evaluate("e => e.click()")
        page.wait_for_function("document.querySelectorAll('svg[data-sch] g.sch-sym.ghost').length === 1", timeout=5000)
        chk = page.locator(".hint-box input[type=checkbox]").first
        esperar_quieto(page)
    desfazer_tudo(page)
    esperar_quieto(page)


def test_editar_valor_pelo_desenho(page):
    page.locator("svg[data-sch] g.sch-sym[data-ref='RG1'] .sch-val").dblclick()
    inp = page.get_by_label("Valor de RG1")
    inp.fill("4R7")
    inp.press("Enter")
    page.wait_for_function("document.querySelector(\"svg[data-sch] g.sch-sym[data-ref='RG1'] .sch-val\")?.textContent === '4R7'")
    page.get_by_role("tab", name="Tabela").first.click()
    assert page.get_by_label("Valor de RG1").input_value() == "4R7"
    desfazer_tudo(page)
    page.get_by_role("tab", name="Esquemático").first.click()
    page.wait_for_selector("svg[data-sch] g.sch-sym")


def test_ligar_pino_a_pino(page):
    page.locator("svg[data-sch] circle.sch-pinhit[data-ref='RP'][data-pad='2']").scroll_into_view_if_needed()
    a = page.locator("svg[data-sch] circle.sch-pinhit[data-ref='RP'][data-pad='2']").bounding_box()
    b = page.locator("svg[data-sch] circle.sch-pinhit[data-ref='RG1'][data-pad='1']").bounding_box()
    page.mouse.move(a["x"] + a["width"] / 2, a["y"] + a["height"] / 2)
    page.mouse.down()
    page.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2, steps=8)
    page.mouse.up()
    page.wait_for_function("document.body.innerText.includes('edição')  && !document.body.innerText.includes('0 edição')")
    desfazer_tudo(page)
    page.wait_for_selector("svg[data-sch] g.sch-sym")


def test_exportar_svg(page):
    with page.expect_download() as d:
        page.get_by_role("button", name="Exportar SVG").click()
    txt = Path(d.value.path()).read_text(encoding="utf-8")
    root = ET.fromstring(txt)
    ns = "{http://www.w3.org/2000/svg}"
    assert root.tag == ns + "svg" and "--sch-body:#FFFFB0" in root.get("style")
    assert len([g for g in root.iter(ns + "g") if "sch-sym" in (g.get("class") or "").split()]) == counts(page)["sym"]
    assert not [g for g in root.iter(ns + "g") if "sch-hit" in (g.get("class") or "")]   # sem camada de interação


def test_tema_escuro_legivel(page):
    page.evaluate("document.documentElement.dataset.theme = 'dark'")
    assert page.evaluate("getComputedStyle(document.querySelector('svg[data-sch]')).getPropertyValue('--sch-bg').trim()") == "#12161d"
    page.evaluate("document.documentElement.dataset.theme = 'light'")
    assert page.evaluate("getComputedStyle(document.querySelector('svg[data-sch]')).getPropertyValue('--sch-bg').trim()") == "#fff"


def test_inversor_e_caixa_e_sem_erros_de_console(page):
    page.locator("select[aria-label='Placa']").select_option("inverter")
    page.wait_for_function("document.querySelectorAll('svg[data-sch] g.sch-sym').length === 35", timeout=20000)
    assert counts(page)["sym"] == 35
    page.evaluate("getSelection().removeAllRanges()")
    page.wait_for_timeout(3500)                                                        # deixa o aviso sumir da captura
    page.screenshot(path=str(REF / "T-064_inversor.png"))
    page.get_by_label("Estilo do esquemático").select_option("caixa")                  # estilo antigo continua disponível
    page.wait_for_function("!document.querySelector('svg[data-sch]')")
    assert page.locator("svg[aria-label='Esquemático da netlist']").count() == 1
    page.get_by_label("Estilo do esquemático").select_option("iec")
    page.wait_for_selector("svg[data-sch] g.sch-sym")
    assert page.errors == []
