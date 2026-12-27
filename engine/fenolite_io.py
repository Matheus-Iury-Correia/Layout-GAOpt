"""Entrada/saída por arquivos KiCad (o formato "aberto" que o Fenolite gera a partir do Altium).

Nenhum código do Fenolite é usado aqui: `convert_with_fenolite` só chama o executável dele como processo
externo; o resto lê `.kicad_pcb`, `.kicad_pro` e `.kicad_dru` com um leitor S-expression próprio e devolve
`Board` + `Rules`. Regras lidas: folga mínima e por classe, largura mínima, via (diâmetro/furo), borda,
furo-furo, classes de rede e seus padrões. Larguras de trabalho seguem a decisão do projeto
(potência 1,0 mm; demais 0,3 mm) e divergências com o `.kicad_dru` viram avisos no relatório.
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from engine.model import Board, Component, Footprint, Net, Pad, Placement, Rect, mm
from engine.rules import ClassRule, Rules, is_power_class

_TOK = re.compile(r'\s*(\(|\)|"(?:[^"\\]|\\.)*"|[^\s()]+)')


def parse_sexp(text: str) -> list:
    stack: list[list] = [[]]
    for m in _TOK.finditer(text):
        t = m.group(1)
        if t == "(":
            stack.append([])
        elif t == ")":
            done = stack.pop()
            stack[-1].append(done)
        elif t.startswith('"'):
            stack[-1].append(("s", t[1:-1].replace('\\"', '"')))
        else:
            stack[-1].append(t)
    return stack[0]


def _s(x):  # string (token ou literal)
    return x[1] if isinstance(x, tuple) else x


def _kids(node, key):
    return [c for c in node if isinstance(c, list) and c and c[0] == key]


def _kid(node, key):
    k = _kids(node, key)
    return k[0] if k else None


def _num(x) -> float:
    return float(_s(x))


@dataclass
class ImportReport:
    warnings: list = field(default_factory=list)
    fixed: list = field(default_factory=list)       # refs que não otimizamos e por quê
    movable: list = field(default_factory=list)
    rules_used: dict = field(default_factory=dict)


@dataclass
class Imported:
    board: Board
    initial: dict
    report: ImportReport
    kicad_pcb: Path
    src_text: str


def _rotate_kicad(x, y, rot):
    for _ in range(int(rot) // 90 % 4):
        x, y = -y, x
    return x, y


def load_rules(pro: Path | None, dru: Path | None, rep: ImportReport,
               width_power_mm: float = 1.0, width_other_mm: float = 0.3) -> tuple[Rules, list[tuple[str, str]], dict]:
    classes: dict[str, ClassRule] = {}
    patterns: list[tuple[str, str]] = []
    base = Rules()
    edge, hole, clr_default = base.edge_clearance, base.hole_gap, base.rule("signal").clearance
    dru_width_max: dict[str, int] = {}
    if pro and pro.exists():
        d = json.loads(pro.read_text())
        ds = d.get("board", {}).get("design_settings", {}).get("rules", {})
        if "min_copper_edge_clearance" in ds:
            edge = mm(ds["min_copper_edge_clearance"])
        if "min_hole_to_hole" in ds:
            hole = mm(ds["min_hole_to_hole"])
        if "min_clearance" in ds:
            clr_default = mm(ds["min_clearance"])
        ns = d.get("net_settings", {})
        for c in ns.get("classes", []):
            name = c["name"]
            w = width_power_mm if is_power_class(name) else width_other_mm
            classes[name] = ClassRule(width=mm(w), clearance=mm(c.get("clearance", 0.2)),
                                      via_dia=mm(c.get("via_diameter", 0.6)), via_drill=mm(c.get("via_drill", 0.3)))
        patterns = [(p["pattern"], p["netclass"]) for p in ns.get("netclass_patterns", [])]
    if dru and dru.exists():
        rules = parse_sexp(dru.read_text())
        for r in _kids(rules, "rule"):
            cond = _kid(r, "condition")
            cm = re.search(r"NetClass == '([^']+)'", _s(cond[1])) if cond else None
            cname = cm.group(1) if cm else None
            con = _kid(r, "constraint")
            if not con:
                continue
            kind = con[1]
            vals = {v[0]: _s(v[1]) for v in con[2:] if isinstance(v, list)}
            to_nm = lambda s: mm(float(s.replace("mm", "")))
            if kind == "clearance" and "min" in vals:
                if cname and cname in classes:
                    classes[cname] = ClassRule(classes[cname].width, max(classes[cname].clearance, to_nm(vals["min"])),
                                               classes[cname].via_dia, classes[cname].via_drill)
                elif not cname:
                    clr_default = max(clr_default, to_nm(vals["min"]))
            elif kind == "track_width" and "max" in vals:
                dru_width_max[cname or "*"] = to_nm(vals["max"])
    if not classes:
        classes = {"Default": ClassRule(width=mm(width_other_mm), clearance=clr_default)}
    if "Default" not in classes:
        classes["Default"] = ClassRule(width=mm(width_other_mm), clearance=clr_default)
    for name, cr in classes.items():
        mx = dru_width_max.get(name, dru_width_max.get("*") if not is_power_class(name) else None)
        if mx is not None and cr.width > mx:
            rep.warnings.append(f"largura de trabalho {cr.width/1e6:.2f} mm da classe {name} excede o máximo "
                                f"{mx/1e6:.2f} mm do .kicad_dru (decisão do projeto: potência 1,0 / demais 0,3)")
    rules = Rules(classes=tuple(classes.items()), default_class="Default", edge_clearance=edge, hole_gap=hole)
    rep.rules_used = {"classes": {k: (v.width / 1e6, v.clearance / 1e6, v.via_dia / 1e6, v.via_drill / 1e6) for k, v in classes.items()},
                      "edge_mm": edge / 1e6, "hole_gap_mm": hole / 1e6}
    return rules, patterns, classes


_GROUND = re.compile(r"^(gnd|agnd|pgnd|dgnd|vss|0v)", re.I)


def load_kicad_board(pcb: str | Path, *, width_power_mm: float = 1.0, width_other_mm: float = 0.3,
                     margin_mm: float = 10.0) -> Imported:
    pcb = Path(pcb)
    text = pcb.read_text()
    tree = parse_sexp(text)[0]
    rep = ImportReport()
    pro = pcb.with_suffix(".kicad_pro")
    dru = pcb.with_suffix(".kicad_dru")
    rules, patterns, classes = load_rules(pro, dru, rep, width_power_mm, width_other_mm)

    def netclass(name: str) -> str:
        for pat, cls in patterns:
            if fnmatch.fnmatch(name, pat):
                return cls if cls in classes else "Default"
        return "Default"

    comps: list[Component] = []
    pins: dict[str, list[tuple[str, str]]] = {}
    initial: dict[str, Placement] = {}
    for fp in _kids(tree, "footprint"):
        at = _kid(fp, "at")
        fx, fy = _num(at[1]), _num(at[2])
        frot = _num(at[3]) if len(at) > 3 else 0.0
        layer = _s(_kid(fp, "layer")[1])
        ref = next((_s(p[2]) for p in _kids(fp, "property") if _s(p[1]) == "Reference"), None) or _s(fp[1])
        attr = _kid(fp, "attr")
        smd = attr is not None and "smd" in [_s(a) for a in attr[1:]]
        locked = any(_s(x) == "yes" for k in _kids(fp, "locked") for x in k[1:]) or "locked" in [c for c in fp if isinstance(c, str)]
        pads = []
        for pd in _kids(fp, "pad"):
            pat = _kid(pd, "at")
            px, py = _num(pat[1]), _num(pat[2])
            prot = _num(pat[3]) if len(pat) > 3 else frot
            sz = _kid(pd, "size")
            w, h = _num(sz[1]), _num(sz[2])
            if int(round(prot - frot)) % 180 == 90:
                w, h = h, w
            kind = _s(pd[2])
            pads.append(Pad(_s(pd[1]), (mm(px), -mm(py)), (max(mm(w), 1000), max(mm(h), 1000)), thru=kind in ("thru_hole", "np_thru_hole")))
            nt = _kid(pd, "net")
            if nt and _s(nt[-1]):
                pins.setdefault(_s(nt[-1]), []).append((ref, _s(pd[1])))
        if not pads:
            continue
        rot_ok = abs(frot / 90 - round(frot / 90)) < 1e-6
        why = None
        if layer != "F.Cu":
            why = "não está no TOP"
        elif not smd:
            why = "não é SMD"
        elif locked:
            why = "travado no projeto"
        elif not rot_ok:
            why = f"rotação {frot}° não é múltipla de 90°"
        place = Placement(mm(fx), -mm(fy), int(round(frot)) % 360 if rot_ok else 0, 0 if layer == "F.Cu" else 3)
        if why:
            rep.fixed.append((ref, why))
            comps.append(Component(ref, Footprint(_s(fp[1]), tuple(pads)), place))
        else:
            rep.movable.append(ref)
            comps.append(Component(ref, Footprint(_s(fp[1]), tuple(pads)), None))
            initial[ref] = place
    # contorno: Edge.Cuts
    xs, ys = [], []
    for kind in ("gr_line", "gr_rect", "gr_arc", "gr_circle", "gr_poly"):
        for g in _kids(tree, kind):
            if _kid(g, "layer") and _s(_kid(g, "layer")[1]) == "Edge.Cuts":
                for key in ("start", "end", "mid", "center"):
                    k = _kid(g, key)
                    if k:
                        xs.append(_num(k[1]))
                        ys.append(-_num(k[2]))
    if xs:
        region = Rect(mm(min(xs)), mm(min(ys)), mm(max(xs)), mm(max(ys)))
        region = region.inflate(mm(margin_mm))   # o GA pode crescer/mover além do contorno original
    else:
        rep.warnings.append("sem Edge.Cuts: região = caixa das peças + margem")
        allp = [(c.fixed.x, c.fixed.y) for c in comps if c.fixed] + [(p.x, p.y) for p in initial.values()]
        region = Rect(min(a for a, _ in allp) - mm(30), min(b for _, b in allp) - mm(30),
                      max(a for a, _ in allp) + mm(30), max(b for _, b in allp) + mm(30))
    nets = []
    for name, pl in sorted(pins.items()):
        cls = netclass(name)
        nets.append(Net(name, cls, tuple(pl), plane=bool(_GROUND.match(name))))
    hot = tuple(n.name for n in nets if is_power_class(n.cls) and not n.plane)
    board = Board(pcb.stem, tuple(comps), tuple(nets), rules, region, hot_nets=hot)
    if not rep.movable:
        rep.warnings.append("nenhum componente otimizável (SMD no TOP, destravado)")
    return Imported(board, initial, rep, pcb, text)


def convert_with_fenolite(project: str | Path, outdir: str | Path, *, state_dir: str | Path | None = None,
                          allow_lossy: bool = False) -> Path:
    """Chama o Fenolite como PROCESSO EXTERNO (dry-run, depois confirmação). Localização: $PCBOPT_FENOLITE
    (executável) ou $PCBOPT_FENOLITE_SRC (pasta src de um clone). Retorna o .kicad_pcb gerado."""
    exe = os.environ.get("PCBOPT_FENOLITE")
    src = os.environ.get("PCBOPT_FENOLITE_SRC")
    if exe:
        base = [exe]
    elif src:
        base = [sys.executable, "-I", "-c",
                f"import sys;sys.path.insert(0,{src!r});from fenolite.cli.main import main;"
                "sys.argv=['fenolite']+sys.argv[1:];sys.exit(main())"]
    else:
        raise RuntimeError("defina PCBOPT_FENOLITE ou PCBOPT_FENOLITE_SRC")
    env = dict(os.environ)
    env["FENOLITE_STATE_DIR"] = str(state_dir or Path(outdir) / ".fenolite_state")
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    dry = subprocess.run(base + ["convert", str(project), "--to", "kicad", "--out", str(out), "--dry-run", "--json"] + (["--allow-lossy"] if allow_lossy else []),
                         capture_output=True, text=True, env=env)
    if dry.returncode != 0:
        raise RuntimeError(f"Fenolite dry-run falhou: {dry.stderr[-400:]}")
    plan = json.loads(dry.stdout)["result"]["plan_id"]
    run = subprocess.run(base + ["convert", str(project), "--to", "kicad", "--out", str(out), "--confirm", "--plan", plan] + (["--allow-lossy"] if allow_lossy else []),
                         capture_output=True, text=True, env=env)
    if run.returncode != 0:
        raise RuntimeError(f"Fenolite convert falhou: {run.stderr[-400:]}")
    found = sorted(out.glob("*.kicad_pcb"))
    if not found:
        raise RuntimeError("Fenolite não gerou .kicad_pcb")
    return found[0]


# ---------------------------------------------------------------- saída
def _remove_blocks(text: str, pattern: str) -> str:
    out, i = [], 0
    rx = re.compile(pattern, re.M)
    while True:
        m = rx.search(text, i)
        if not m:
            out.append(text[i:])
            break
        out.append(text[i:m.start()])
        depth, j = 0, m.start() + text[m.start():].index("(")
        k = j
        while True:
            ch = text[k]
            if ch == '"':
                k = text.index('"', k + 1) if text[k + 1] != '"' else k + 1
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    break
            k += 1
        i = k + 1
        while i < len(text) and text[i] in "\n\r":
            i += 1
    return "".join(out)


def write_kicad_pcb(imp: Imported, placements: dict, tracks, vias, outline: Rect, out: str | Path, slots: list[Rect] | tuple = ()) -> Path:
    """Reescreve posições/rotações das peças otimizadas, troca o roteamento pelo novo e redesenha o contorno.
    `slots`: cortes da placa (retângulos absolutos, nm, Y para cima), escritos como 4 gr_line em Edge.Cuts depois do contorno."""
    text = imp.src_text
    layer_name = {0: "F.Cu", 2: "In2.Cu", 3: "B.Cu"}
    f = lambda v: f"{v/1e6:.6f}".rstrip("0").rstrip(".")
    text = _remove_blocks(text, r"^\t\((segment|via|arc)\b")
    text = _remove_blocks(text, r'^\t\((gr_line|gr_rect|gr_arc)\b(?=(?:(?!^\t\().)*?\(layer "Edge\.Cuts"\))')
    parts = re.split(r"(?=^\t\(footprint )", text, flags=re.M)
    for k, part in enumerate(parts):
        m = re.match(r'\t\(footprint "([^"]*)"', part)
        if not m:
            continue
        rm = re.search(r'\(property "Reference" "([^"]*)"', part)
        ref = rm.group(1) if rm else None
        if ref not in placements or ref not in imp.initial:
            continue
        old, new = imp.initial[ref], placements[ref]
        at = re.search(r"\(at ([-\d.e]+) ([-\d.e]+)(?: ([-\d.e]+))?\)", part)
        part = part[:at.start()] + f"(at {f(new.x)} {f(-new.y)} {new.rot})" + part[at.end():]
        delta = new.rot - old.rot
        def fix(pm):
            a = float(pm.group(4) or old.rot)
            return f"{pm.group(1)}(at {pm.group(2)} {pm.group(3)} {(a + delta) % 360:g})"
        part = re.sub(r'(\(pad "[^"]*" \w+ \w+\s+)\(at ([-\d.e]+) ([-\d.e]+)(?: ([-\d.e]+))?\)', fix, part)
        parts[k] = part
    text = "".join(parts)
    add = []
    x0, y0, x1, y1 = (outline.x0, -outline.y1, outline.x1, -outline.y0)
    pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    for a, b in zip(pts, pts[1:] + pts[:1]):
        add.append(f'\t(gr_line\n\t\t(start {f(a[0])} {f(a[1])})\n\t\t(end {f(b[0])} {f(b[1])})\n'
                   f'\t\t(stroke\n\t\t\t(width 0.05)\n\t\t\t(type solid)\n\t\t)\n\t\t(layer "Edge.Cuts")\n\t)\n')
    for sr in slots:
        sx0, sy0, sx1, sy1 = (sr.x0, -sr.y1, sr.x1, -sr.y0)
        sp = [(sx0, sy0), (sx1, sy0), (sx1, sy1), (sx0, sy1)]
        for a, b in zip(sp, sp[1:] + sp[:1]):
            add.append(f'\t(gr_line\n\t\t(start {f(a[0])} {f(a[1])})\n\t\t(end {f(b[0])} {f(b[1])})\n'
                       f'\t\t(stroke\n\t\t\t(width 0.05)\n\t\t\t(type solid)\n\t\t)\n\t\t(layer "Edge.Cuts")\n\t)\n')
    for t in tracks:
        add.append(f'\t(segment\n\t\t(start {f(t.a[0])} {f(-t.a[1])})\n\t\t(end {f(t.b[0])} {f(-t.b[1])})\n'
                   f'\t\t(width {f(t.width)})\n\t\t(layer "{layer_name[t.layer]}")\n\t\t(net "{t.net}")\n\t)\n')
    for v in vias:
        add.append(f'\t(via\n\t\t(at {f(v.at[0])} {f(-v.at[1])})\n\t\t(size {f(v.dia)})\n\t\t(drill {f(v.drill)})\n'
                   f'\t\t(layers "F.Cu" "B.Cu")\n\t\t(net "{v.net}")\n\t)\n')
    end = text.rstrip().rfind(")")
    text = text[:end] + "".join(add) + ")\n"
    out = Path(out)
    out.write_text(text)
    for ext in (".kicad_pro", ".kicad_dru"):   # regras e classes acompanham a placa
        side = imp.kicad_pcb.with_suffix(ext)
        if side.exists() and side.parent != out.parent:
            (out.parent / (out.stem + ext)).write_bytes(side.read_bytes())
    return out
