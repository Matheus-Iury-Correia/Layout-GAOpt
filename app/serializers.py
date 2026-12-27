"""Converte placa/layout do motor (nm, Y para cima) em JSON de geometria em mm para o front-end."""
from __future__ import annotations

from engine.model import Board, Layout, Placement, all_placements, courtyard, pad_net_map, pad_rect, slot_rects

_NM = 1e6
LAYER_NAMES = {0: "TOP", 1: "GND", 2: "INNER2", 3: "BOTTOM"}


def _r(rect) -> list[float]:
    return [round(rect.x0 / _NM, 3), round(rect.y0 / _NM, 3), round(rect.x1 / _NM, 3), round(rect.y1 / _NM, 3)]


def board_info(board: Board) -> dict:
    R = board.rules
    return {
        "name": board.name,
        "region": _r(board.region),
        "blocked": [_r(b) for b in board.blocked],
        "layers": [{"id": l, "name": LAYER_NAMES.get(l, str(l))} for l in R.layers],
        "plane": bool(R.ground_plane),
        "grid_mm": R.grid / _NM if R.grid > 1000 else R.grid,
        "nets": [{"name": n.name, "cls": n.cls, "plane": bool(R.is_plane(n)), "pins": len(n.pins)} for n in board.nets],
        "n_components": len(board.components),
        "n_movable": len(board.movable),
    }


def layout_json(board: Board, placements: dict[str, Placement], layout: Layout | None = None) -> dict:
    allp = all_placements(board, placements)
    pnm = pad_net_map(board)
    comps = []
    for c in board.components:
        p = allp.get(c.ref)
        if p is None:
            continue
        comps.append({
            "ref": c.ref, "fp": c.fp.name, "fixed": c.fixed is not None,
            "x": round(p.x / _NM, 3), "y": round(p.y / _NM, 3), "rot": p.rot, "layer": p.layer,
            "court": _r(courtyard(board, c, p)),
            "slots": [_r(q) for q in slot_rects(c, p)],
            "pads": [{"n": pd.name, "net": pnm.get((c.ref, pd.name), ""), "r": _r(pad_rect(pd, p)), "thru": pd.thru} for pd in c.fp.pads],
        })
    out = {"components": comps, "tracks": [], "vias": []}
    if layout is not None:
        out["tracks"] = [{"net": t.net, "layer": t.layer, "a": [round(t.a[0] / _NM, 3), round(t.a[1] / _NM, 3)],
                          "b": [round(t.b[0] / _NM, 3), round(t.b[1] / _NM, 3)], "w": round(t.width / _NM, 3)} for t in layout.tracks]
        out["vias"] = [{"net": v.net, "at": [round(v.at[0] / _NM, 3), round(v.at[1] / _NM, 3)],
                        "drill": round(v.drill / _NM, 3), "dia": round(v.dia / _NM, 3)} for v in layout.vias]
    return out


def clean(o):
    """Troca NaN/Inf por None (JSON válido para o navegador); recursivo."""
    import math
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    return o
