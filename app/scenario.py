"""Cenário de otimização = placa + regras de projeto (estilo Altium) + atribuição de classes às redes.
Tudo em mm na interface; nm no motor. A grade do roteador (0,25 mm) e as camadas são fixas (R-01) e só aparecem
como leitura. Cada execução guarda o cenário completo, para auditoria e para clonar."""
from __future__ import annotations

import dataclasses

from engine.ipc2221 import CATEGORIES, spacing_nm
from engine.model import Board, Net, netlist_hash
from engine.rules import ClassRule, Rules

MM = 1_000_000
GLOBALS = [  # (campo, rótulo, ajuda)
    ("edge_clearance", "Cobre → borda da placa", "Folga mínima do cobre ao contorno."),
    ("hole_gap", "Furo → furo", "Distância mínima entre bordas de furos (vias)."),
    ("via_pad_gap", "Via → pad (DFM)", "Folga mínima entre a borda da via e qualquer pad (placeholder). Vale quando via em pad está proibida."),
    ("annular_min", "Anel mínimo da via", "(Ø via − Ø furo)/2 mínimo."),
    ("courtyard_margin", "Margem do courtyard", "Margem em volta dos pads usada como courtyard."),
    ("component_gap", "Folga entre courtyards", "Mínimo entre componentes (cresce sozinho se a folga entre classes exigir)."),
    ("min_width", "Largura mínima de trilha", "Piso de largura aceito pelo DRC."),
    ("route_margin", "Margem da janela de roteamento", "Área de roteamento além dos courtyards."),
]
LOCKED = {"grid": "Grade do roteador (R-01: não muda)", "layers": "Camadas roteáveis", "ground_plane": "Plano de GND em L1"}


def _mm(v: int) -> float:
    return round(v / MM, 4)


def rules_to_json(R: Rules) -> dict:
    return {
        "classes": [{"name": n, "width": _mm(c.width), "clearance": _mm(c.clearance), "via_dia": _mm(c.via_dia),
                     "via_drill": _mm(c.via_drill), "voltage": c.voltage} for n, c in R.classes],
        "pairs": [{"a": a, "b": b, "clearance": _mm(v)} for a, b, v in R.pair_clearance],
        "globals": {k: _mm(getattr(R, k)) for k, *_ in GLOBALS},
        "via_cost": R.via_cost,
        "ipc_category": R.ipc_category,
        "via_in_pad": R.via_in_pad,
        "default_class": R.default_class,
        "locked": {"grid": _mm(R.grid), "layers": list(R.layers), "ground_plane": R.ground_plane},
    }


def matrix(R: Rules) -> dict:
    names = [n for n, _ in R.classes]
    return {"classes": names,
            "cells": [[{"mm": _mm(R.clearance(a, b)), "src": R.clearance_source(a, b)} for b in names] for a in names]}


def apply_scenario(board: Board, sc: dict | None, initial: dict | None = None):
    """Devolve uma NOVA placa com as regras/classes do cenário (só a placa)."""
    return apply_full(board, initial or {}, sc)[0]


def apply_full(board: Board, initial: dict, sc: dict | None):
    """(placa, posições iniciais, relatório da edição de netlist). Sem `netlist` no cenário a conectividade nunca muda (R-06);
    com ela, a edição é explícita e fica registrada (R-11)."""
    from app.netlist import apply_netlist, is_empty
    if not sc:
        return board, dict(initial), None
    base = board
    board, initial, rep = apply_netlist(board, initial, sc.get("netlist"))
    edited = not is_empty(sc.get("netlist"))
    R = board.rules
    rj = sc.get("rules")
    if rj:
        classes = tuple((c["name"], ClassRule(width=round(c["width"] * MM), clearance=round(c["clearance"] * MM),
                                              via_dia=round(c["via_dia"] * MM), via_drill=round(c["via_drill"] * MM),
                                              voltage=float(c.get("voltage", 0)))) for c in rj["classes"])
        names = {n for n, _ in classes}
        kw = {k: round(v * MM) for k, v in (rj.get("globals") or {}).items() if k in {g[0] for g in GLOBALS}}
        pairs = tuple((p["a"], p["b"], round(p["clearance"] * MM)) for p in rj.get("pairs", []) if p["a"] in names and p["b"] in names)
        R = dataclasses.replace(R, classes=classes, pair_clearance=pairs, ipc_category=rj.get("ipc_category", "") or "", via_in_pad=bool(rj.get("via_in_pad", R.via_in_pad)),
                                via_cost=int(rj.get("via_cost", R.via_cost)), **kw)
        if R.default_class not in names:
            R = dataclasses.replace(R, default_class=classes[0][0])
    nets = board.nets
    nc = sc.get("net_classes") or {}
    if nc:
        names = {n for n, _ in R.classes}
        bad = [c for c in nc.values() if c not in names]
        if bad:
            raise ValueError(f"classe inexistente: {bad[0]}")
        nets = tuple(Net(n.name, nc.get(n.name, n.cls), n.pins, n.plane) for n in board.nets)
    out = dataclasses.replace(board, rules=R, nets=nets)
    assert {(n.name, n.pins) for n in out.nets} == {(n.name, n.pins) for n in board.nets}
    if not edited:
        assert {(n.name, n.pins) for n in out.nets} == {(n.name, n.pins) for n in base.nets}
    return out, initial, rep


def validate(board: Board) -> list[dict]:
    """Avisos de consistência das regras (não impedem executar, mas aparecem na interface)."""
    R, out = board.rules, []
    for n, c in R.classes:
        if c.width < R.min_width:
            out.append({"level": "erro", "msg": f"classe {n}: largura {_mm(c.width)} mm < mínima {_mm(R.min_width)} mm"})
        if (c.via_dia - c.via_drill) // 2 < R.annular_min:
            out.append({"level": "erro", "msg": f"classe {n}: anel da via {_mm((c.via_dia - c.via_drill) // 2)} mm < mínimo {_mm(R.annular_min)} mm"})
        if c.clearance < 50_000:
            out.append({"level": "aviso", "msg": f"classe {n}: folga {_mm(c.clearance)} mm abaixo do usual de fabricação (0,05 mm)"})
        if R.ipc_category and c.voltage and R.clearance(n, R.default_class) < spacing_nm(R.ipc_category, c.voltage):
            out.append({"level": "erro", "msg": f"classe {n}: folga menor que a IPC-2221 para {c.voltage} V"})
    if R.max_clearance() > 3_000_000:
        out.append({"level": "aviso", "msg": f"folga máxima {_mm(R.max_clearance())} mm: a placa pode não caber na região disponível"})
    # footprint: pads de redes diferentes mais próximos que a folga exigida (a posição não resolve; o roteamento fica inviável)
    from engine.model import Placement, pad_rect
    pn = {(r, p): n.name for n in board.nets for r, p in n.pins}
    cls = {n.name: n.cls for n in board.nets}
    seen = set()
    for c in board.components:
        if c.fp.name in seen:
            continue
        seen.add(c.fp.name)
        rs = [(pd, pad_rect(pd, Placement(0, 0, 0)), pn.get((c.ref, pd.name))) for pd in c.fp.pads]
        for i in range(len(rs)):
            for j in range(i + 1, len(rs)):
                (pa, ra, na), (pb, rb, nb) = rs[i], rs[j]
                if na is None or nb is None or na == nb:
                    continue
                need = R.clearance(cls.get(na, R.default_class), cls.get(nb, R.default_class))
                g = ra.gap(rb)
                if g < need - 0.5:
                    out.append({"level": "aviso", "msg": f"{c.ref} ({c.fp.name}): pads {pa.name}×{pb.name} a {_mm(int(g))} mm < folga exigida {_mm(need)} mm "
                                f"(redes {na}/{nb}): o footprint não cumpre a regra; essas conexões tendem a ficar em aberto"})
                    break
            else:
                continue
            break
    ref = {n.cls for n in board.nets}
    for cls in ref:
        if cls not in {n for n, _ in R.classes} and cls != R.default_class:
            out.append({"level": "aviso", "msg": f"rede(s) com classe '{cls}' sem regra própria: usa a classe padrão"})
    return out


def describe(board: Board, sc: dict | None = None, initial: dict | None = None) -> dict:
    from app.netlist import netlist_json
    from app.serializers import board_info, layout_json
    b, ini, rep = apply_full(board, initial or {}, sc)
    R = b.rules
    extra = {"netlist": netlist_json(b, ((sc or {}).get("netlist") or {}).get("symbols"), ((sc or {}).get("netlist") or {}).get("notes")), "netlist_report": rep, "base_netlist_hash": netlist_hash(board)}
    if initial is not None:
        extra.update(info=board_info(b), initial=layout_json(b, ini))
    return {**extra,
        "rules": rules_to_json(R), "matrix": matrix(R), "warnings": validate(b),
        "nets": [{"name": n.name, "cls": n.cls, "pins": len(n.pins), "plane": bool(R.is_plane(n))} for n in b.nets],
        "ipc_categories": {k: v[0] for k, v in CATEGORIES.items()}, "netlist_hash": netlist_hash(b),
        "globals_meta": [{"key": k, "label": l, "help": h} for k, l, h in GLOBALS], "locked_meta": LOCKED,
    }
