"""BOM em XLSX (T-069): leitura/escrita só com a biblioteca padrão, gathering por coluna, conferência contra um circuito
existente (designators e footprints, pelo mesmo banco da tabela e do esquemático) e exportação da solução.

Não cria circuito (a BOM não traz conectividade) e não bloqueia a otimização: só relata diferenças."""
from __future__ import annotations

import io
import re
import unicodedata
import zipfile
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

from app import symbols
from app.netlist import footprints
from engine import library
from engine.model import Board

MAX_UNZIPPED = 20 * 1024 * 1024
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
      "p": "http://schemas.openxmlformats.org/package/2006/relationships"}
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


# ---------------------------------------------------------------- XLSX
def _col_index(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Za-z]+", ref).group(0).upper():
        n = n * 26 + ord(ch) - 64
    return n - 1


def _xml(z: zipfile.ZipFile, name: str, required: bool = True):
    try:
        raw = z.read(name)
    except KeyError:
        if required:
            raise ValueError(f"XLSX inválido: falta {name}") from None
        return None
    head = raw[:4096].upper()
    if b"<!DOCTYPE" in head or b"<!ENTITY" in raw.upper():
        raise ValueError("XLSX recusado: o XML contém DOCTYPE/ENTITY")
    try:
        return ET.fromstring(raw)
    except ET.ParseError as e:
        raise ValueError(f"XLSX inválido: {name} ilegível ({e})") from None


def _num(txt: str) -> str:
    try:
        f = float(txt)
    except ValueError:
        return txt
    return str(int(f)) if f == int(f) and abs(f) < 1e15 else txt


def read_xlsx(data: bytes, max_rows: int = 20000) -> dict[str, list[list[str]]]:
    """planilha -> linhas de texto (células vazias entre colunas viram '')."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ValueError("o arquivo não é um .xlsx (não é um pacote zip)") from None
    if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
        raise ValueError("XLSX recusado: conteúdo descompactado acima de 20 MB")
    wb = _xml(z, "xl/workbook.xml")
    rels = _xml(z, "xl/_rels/workbook.xml.rels")
    target = {r.get("Id"): r.get("Target") for r in rels.findall("p:Relationship", NS)}
    shared: list[str] = []
    sst = _xml(z, "xl/sharedStrings.xml", required=False)
    if sst is not None:
        for si in sst.findall("m:si", NS):
            shared.append("".join(t.text or "" for t in si.iter("{%s}t" % NS["m"])))
    out: dict[str, list[list[str]]] = {}
    for sh in wb.findall("m:sheets/m:sheet", NS):
        path = target.get(sh.get(_REL), "")
        path = path.lstrip("/") if path.startswith("/") else "xl/" + path
        root = _xml(z, path)
        rows: list[list[str]] = []
        for row in root.findall("m:sheetData/m:row", NS):
            vals: list[str] = []
            for c in row.findall("m:c", NS):
                i = _col_index(c.get("r") or "A1")
                while len(vals) < i:
                    vals.append("")
                t = c.get("t")
                if t == "inlineStr":
                    txt = "".join(x.text or "" for x in c.iter("{%s}t" % NS["m"]))
                else:
                    v = c.find("m:v", NS)
                    txt = (v.text or "") if v is not None else ""
                    if t == "s" and txt != "":
                        txt = shared[int(txt)]
                    elif t not in ("str", "b", "e"):
                        txt = _num(txt)
                vals.append(txt)
            rows.append(vals)
            if len(rows) > max_rows:
                raise ValueError(f"XLSX recusado: mais de {max_rows} linhas")
        out[sh.get("name") or f"Planilha{len(out) + 1}"] = rows
    return out


def _cell(ref: str, v) -> str:
    if isinstance(v, bool) or v is None:
        return f'<c r="{ref}" t="inlineStr"><is><t></t></is></c>'
    if isinstance(v, (int, float)):
        return f'<c r="{ref}"><v>{v}</v></c>'
    return f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{escape(str(v))}</t></is></c>'


def _letters(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def write_xlsx(sheet: str, rows: list[list]) -> bytes:
    sheet = re.sub(r"[\[\]:*?/\\]", "_", sheet)[:31] or "Planilha1"
    body = "".join(f'<row r="{n}">' + "".join(_cell(f"{_letters(j)}{n}", v) for j, v in enumerate(r)) + "</row>"
                   for n, r in enumerate(rows, 1))
    files = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        f'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="{escape(sheet)}" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
        "xl/worksheets/sheet1.xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<sheetData>{body}</sheetData></worksheet>",
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items():
            z.writestr(k, v)
    return buf.getvalue()


# ---------------------------------------------------------------- BOM
def _norm(s) -> str:
    t = unicodedata.normalize("NFD", str(s)).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", t).strip().lower()


FIELDS = ("designator", "gathering", "value", "mpn", "footprint")
SYNONYMS = {"designator": ("designator", "ref", "reference", "refdes", "referencia"),
            "gathering": ("gathering", "circuito", "grupo", "circuit"),
            "value": ("valor", "value", "comment"),
            "mpn": ("mpn", "part number", "partnumber", "manufacturer part number"),
            "footprint": ("footprint", "encapsulamento", "package", "pattern")}


def suggest_mapping(header: list[str]) -> dict[str, str]:
    """campo -> texto do cabeçalho, pelos nomes comuns."""
    hn = {_norm(h): h for h in header if str(h).strip()}
    out = {}
    for f, names in SYNONYMS.items():
        for n in names:
            if n in hn:
                out[f] = hn[n]
                break
    return out


def natural_key(s: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def _col(header: list[str], key) -> int | None:
    if key is None or key == "":
        return None
    if isinstance(key, int):
        return key if 0 <= key < len(header) else None
    k = _norm(key)
    for i, h in enumerate(header):
        if _norm(h) == k:
            return i
    return None


_DES = re.compile(r"^([A-Za-z]+)(\d+)$")


def parse_bom(rows: list[list[str]], mapping: dict) -> dict:
    """Linha 0 = cabeçalho. Devolve {'items', 'gatherings', 'errors', 'warnings'}."""
    errors, warnings, items = [], [], []
    if not rows:
        return {"items": [], "gatherings": {}, "errors": ["BOM vazia"], "warnings": []}
    header = [str(c) for c in rows[0]]
    idx = {f: _col(header, mapping.get(f)) for f in FIELDS}
    for f in ("designator", "gathering"):
        if idx[f] is None:
            errors.append(f"coluna obrigatória não encontrada: {f}")
    if errors:
        return {"items": [], "gatherings": {}, "errors": errors, "warnings": warnings}

    def get(r, f):
        i = idx[f]
        return str(r[i]).strip() if i is not None and i < len(r) else ""

    seen: dict[str, int] = {}
    for n, r in enumerate(rows[1:], 2):
        des_cell, g = get(r, "designator"), get(r, "gathering")
        if not des_cell and not any(str(c).strip() for c in r):
            continue
        if not des_cell:
            warnings.append(f"linha {n}: designator vazio, ignorada")
            continue
        if not g:
            warnings.append(f"linha {n}: sem gathering, ignorada")
            continue
        for d in [x for x in re.split(r"[,;\s]+", des_cell) if x]:
            if re.fullmatch(r"[A-Za-z]+\d+\s*[-–~]\s*[A-Za-z]*\d+", d) or re.search(r"[-–~]", d):
                warnings.append(f"linha {n}: intervalo não expandido ({d}), ignorada")
                continue
            if d in seen:
                errors.append(f"designator duplicado: {d} (linhas {seen[d]} e {n})")
                continue
            seen[d] = n
            items.append({"designator": d, "gathering": g, "value": get(r, "value"), "mpn": get(r, "mpn"),
                          "footprint": get(r, "footprint"), "row": n})
    gath: dict[str, dict] = {}
    for it in items:
        m = _DES.match(it["designator"])
        if not m:
            warnings.append(f"designator fora do padrão: {it['designator']}")
        g = gath.setdefault(it["gathering"], {"n": 0, "blocos": {}, "fora": [], "bloco_min": None, "bloco_max": None})
        g["n"] += 1
        if m:
            num = int(m.group(2))
            g["bloco_min"] = num if g["bloco_min"] is None else min(g["bloco_min"], num)
            g["bloco_max"] = num if g["bloco_max"] is None else max(g["bloco_max"], num)
            g["blocos"][num // 100] = g["blocos"].get(num // 100, 0) + 1
    for name, g in gath.items():
        if len(g["blocos"]) > 1:
            dom = max(g["blocos"], key=lambda c: g["blocos"][c])
            g["fora"] = sorted((i["designator"] for i in items if i["gathering"] == name and _DES.match(i["designator"])
                                and int(_DES.match(i["designator"]).group(2)) // 100 != dom), key=natural_key)
            warnings.append(f"gathering '{name}' espalhado em mais de um bloco: fora da centena dominante {dom * 100}: {', '.join(g['fora'])}")
        g["blocos"] = {str(k * 100): v for k, v in sorted(g["blocos"].items())}
    return {"items": items, "gatherings": gath, "errors": errors, "warnings": warnings}


# ---------------------------------------------------------------- conferência
def _canon(fp_name: str, board_fps: dict) -> str | None:
    """Nome canônico do footprint (biblioteca + placa); None se desconhecido."""
    if not fp_name:
        return None
    e = library.get(fp_name)
    if e is not None:
        return e.name
    if fp_name in board_fps:
        return board_fps[fp_name].name
    return None


def match_circuit(board: Board, items: list[dict], gathering: str, refmap: dict[str, str] | None = None,
                  values: dict | None = None) -> dict:
    refmap, values = refmap or {}, values or {}
    its = {i["designator"]: i for i in items if i["gathering"] == gathering}
    comps = {c.ref: c for c in board.components}
    fps = footprints(board)
    erros: list[str] = []
    pairs: dict[str, str] = {}
    usados: dict[str, str] = {}
    for ref, des in refmap.items():
        if ref not in comps:
            erros.append(f"correspondência: ref {ref} não existe na placa")
        elif des not in its:
            erros.append(f"correspondência: designator {des} não existe no gathering {gathering}")
        elif des in usados:
            erros.append(f"correspondência: designator {des} usado por {usados[des]} e {ref}")
        else:
            pairs[ref] = des
            usados[des] = ref
    for ref in comps:                                    # designators idênticos casam sem tabela
        if ref not in pairs and ref in its and ref not in usados:
            pairs[ref] = ref
            usados[ref] = ref
    matched = []
    for ref, des in pairs.items():
        c, it = comps[ref], its[des]
        cb, cc = _canon(it["footprint"], fps), _canon(c.fp.name, fps) or c.fp.name
        st = "desconhecido" if cb is None else ("ok" if cb == cc else "incompativel")
        sym = symbols.default_symbol(ref, c.fp.name, [p.name for p in c.fp.pads])
        matched.append({"ref": ref, "designator": des, "footprint_bom": it["footprint"], "footprint_board": c.fp.name,
                        "canonico": cc, "fp_status": st, "value": it["value"], "mpn": it["mpn"], "symbol": sym})
    matched.sort(key=lambda m: natural_key(m["designator"]))
    sem_bom = sorted((r for r in comps if r not in pairs), key=natural_key)
    sem_placa = sorted((d for d in its if d not in usados), key=natural_key)
    cand: dict[str, list[str]] = {r: [] for r in sem_bom}
    back: dict[str, list[str]] = {d: [] for d in sem_placa}
    for r in sem_bom:
        cr = _canon(comps[r].fp.name, fps) or comps[r].fp.name
        for d in sem_placa:
            if _canon(its[d]["footprint"], fps) != cr:
                continue
            vr, vd = str(values.get(r, "")).strip(), its[d]["value"].strip()
            if vr and vd and _norm(vr) != _norm(vd):
                continue
            cand[r].append(d)
            back[d].append(r)
    sug = [{"ref": r, "designator": ds[0], "motivo": "footprint e valor identificam um só candidato"}
           for r, ds in cand.items() if len(ds) == 1 and len(back[ds[0]]) == 1]
    cnt = {"ok": 0, "incompativel": 0, "desconhecido": 0}
    for m in matched:
        cnt[m["fp_status"]] += 1
    return {"matched": matched, "sem_bom": sem_bom, "sem_placa": sem_placa, "sugestoes": sug, "erros": erros,
            "resumo": {"casados": len(matched), "sem_bom": len(sem_bom), "sem_placa": len(sem_placa), **{f"fp_{k}": v for k, v in cnt.items()}}}


def apply_values(report: dict) -> dict:
    """Valor e MPN do relatório, com chave = ref da placa (a interface copia para scenario.netlist.values/mpn)."""
    return {"values": {m["ref"]: m["value"] for m in report["matched"] if m["value"]},
            "mpn": {m["ref"]: m["mpn"] for m in report["matched"] if m["mpn"]}}


# ---------------------------------------------------------------- exportação
HEADER = ["Designator", "Gathering", "Valor", "MPN", "Footprint", "X (mm)", "Y (mm)", "Rotacao", "Camada"]


def export_rows(board: Board, solution: dict, scenario: dict | None) -> list[list]:
    sc = scenario or {}
    bom = sc.get("bom") or {}
    refmap, gath = bom.get("refmap") or {}, bom.get("gathering") or ""
    nl = sc.get("netlist") or {}
    values, mpn = nl.get("values") or {}, nl.get("mpn") or {}
    fp = {c.ref: c.fp.name for c in board.components}
    rows = []
    for c in solution["components"]:
        ref = c["ref"]
        des = refmap.get(ref, ref)
        rows.append([des, gath if ref in refmap else "", values.get(ref, ""), mpn.get(ref, ""), fp.get(ref, ""),
                     round(float(c["x"]), 3), round(float(c["y"]), 3), int(c["rot"]), "BOTTOM" if int(c["layer"]) == 3 else "TOP"])
    rows.sort(key=lambda r: natural_key(r[0]))
    return [HEADER] + rows
