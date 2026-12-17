"""DRC independente: confere o resultado com geometria exata (não usa a grade nem o código do roteador).

Verifica: sobreposição e folga entre courtyards; folga cobre-cobre entre redes diferentes (pads, trilhas, vias,
por camada, com folga por par de classes); largura mínima e largura da classe; anel e furo da via; furo-furo;
cobre à borda do contorno; keepouts; e conectividade (cada rede forma um só grupo).
"""
from __future__ import annotations

from dataclasses import dataclass

from engine.model import Board, Layout, Placement, Rect, all_placements, courtyard, pad_net_map, pad_rect


@dataclass(frozen=True)
class Violation:
    kind: str
    detail: str


def _seg_rect(t) -> Rect:
    hw = t.width // 2
    return Rect(min(t.a[0], t.b[0]) - hw, min(t.a[1], t.b[1]) - hw,
                max(t.a[0], t.b[0]) + t.width - hw, max(t.a[1], t.b[1]) + t.width - hw)


def copper_items(board: Board, layout: Layout):
    """(net, classe, camada, Rect, tipo, id). Pads passantes e vias aparecem em todas as camadas roteáveis."""
    full = all_placements(board, layout.placements)
    nm = pad_net_map(board)
    cls = {n.name: n.cls for n in board.nets}
    out = []
    for c in board.components:
        p = full[c.ref]
        for pd in c.fp.pads:
            net = nm.get((c.ref, pd.name), f"~{c.ref}.{pd.name}")
            lays = board.rules.layers if pd.thru else ((0,) if p.layer == 0 else (3,))
            for ly in lays:
                out.append((net, cls.get(net, board.rules.default_class), ly, pad_rect(pd, p), "pad", f"{c.ref}.{pd.name}"))
    for k, t in enumerate(layout.tracks):
        out.append((t.net, cls.get(t.net, board.rules.default_class), t.layer, _seg_rect(t), "track", f"T{k}"))
    for k, v in enumerate(layout.vias):
        r = Rect(v.at[0] - v.dia // 2, v.at[1] - v.dia // 2, v.at[0] - v.dia // 2 + v.dia, v.at[1] - v.dia // 2 + v.dia)
        for ly in board.rules.layers:
            out.append((v.net, cls.get(v.net, board.rules.default_class), ly, r, "via", f"V{k}"))
    return out


def check(board: Board, layout: Layout, outline: Rect | None = None) -> list[Violation]:
    R = board.rules
    full = all_placements(board, layout.placements)
    vio: list[Violation] = []
    # --- courtyards
    cys = [(c.ref, courtyard(board, c, full[c.ref])) for c in board.components]
    for a in range(len(cys)):
        for b in range(a + 1, len(cys)):
            ra, rb = cys[a], cys[b]
            if ra[1].intersects(rb[1]):
                vio.append(Violation("courtyard_overlap", f"{ra[0]}/{rb[0]}"))
            else:
                g = ra[1].gap(rb[1])
                if g < R.component_gap:
                    vio.append(Violation("component_gap", f"{ra[0]}/{rb[0]} {g/1e6:.3f} mm < {R.component_gap/1e6:.3f}"))
    for ref, cy in cys:
        for k in board.blocked:
            if cy.intersects(k):
                vio.append(Violation("keepout", ref))
        if board.comp(ref).fixed is None and not board.region.contains(cy):
            vio.append(Violation("outside_region", ref))
    # --- cobre
    items = copper_items(board, layout)
    by_layer: dict[int, list] = {}
    for it in items:
        by_layer.setdefault(it[2], []).append(it)
    for ly, lst in by_layer.items():
        for a in range(len(lst)):
            ia = lst[a]
            for b in range(a + 1, len(lst)):
                ib = lst[b]
                if ia[0] == ib[0]:
                    continue
                need = R.clearance(ia[1], ib[1])
                if ia[3].gap(ib[3]) < need - 0.5:
                    vio.append(Violation("clearance", f"L{ly} {ia[0]}:{ia[5]} x {ib[0]}:{ib[5]} "
                                         f"{ia[3].gap(ib[3])/1e6:.3f} mm < {need/1e6:.3f}"))
    # --- trilhas e vias
    cls_of = {n.name: n.cls for n in board.nets}
    plane_of = {n.name: R.is_plane(n) for n in board.nets}
    for k, t in enumerate(layout.tracks):
        want = R.net_width(cls_of.get(t.net, R.default_class), plane_of.get(t.net, False))
        if t.width < R.min_width:
            vio.append(Violation("min_width", f"T{k} {t.net}"))
        if t.width != want:
            vio.append(Violation("class_width", f"T{k} {t.net} {t.width/1e6:.3f} != {want/1e6:.3f}"))
    for k, v in enumerate(layout.vias):
        if (v.dia - v.drill) // 2 < R.annular_min:
            vio.append(Violation("annular_ring", f"V{k}"))
    vs = layout.vias
    for a in range(len(vs)):
        for b in range(a + 1, len(vs)):
            d = ((vs[a].at[0] - vs[b].at[0]) ** 2 + (vs[a].at[1] - vs[b].at[1]) ** 2) ** 0.5
            if d - (vs[a].drill + vs[b].drill) / 2 < R.hole_gap - 0.5:
                vio.append(Violation("hole_gap", f"V{a}/V{b}"))
    # --- borda
    if outline is not None:
        inner = Rect(outline.x0 + R.edge_clearance, outline.y0 + R.edge_clearance,
                     outline.x1 - R.edge_clearance, outline.y1 - R.edge_clearance)
        for it in items:
            if not inner.contains(it[3]):
                vio.append(Violation("edge_clearance", f"{it[0]}:{it[5]}"))
                break
    # --- conectividade (união-busca sobre cobre da mesma rede que se toca/sobrepõe na mesma camada)
    for n in board.nets:
        pins = [(r, p) for r, p in n.pins]
        plane = R.is_plane(n)
        if len(pins) < (1 if plane else 2):
            continue
        mine = [it for it in items if it[0] == n.name]
        parent = list(range(len(mine)))

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x
        for a in range(len(mine)):
            for b in range(a + 1, len(mine)):
                ia, ib = mine[a], mine[b]
                if (ia[2] == ib[2] and ia[3].gap(ib[3]) == 0) or (ia[5] == ib[5] and ia[4] != 'track'):
                    parent[find(a)] = find(b)
        pad_ids = [f"{r}.{p}" for r, p in pins]
        if plane:   # cada pino precisa estar ligado (por cobre) a uma via ao plano
            via_roots = {find(k) for k, it in enumerate(mine) if it[4] == "via"}
            for pid in pad_ids:
                idx = [k for k, it in enumerate(mine) if it[4] == "pad" and it[5] == pid]
                if not idx or find(idx[0]) not in via_roots:
                    vio.append(Violation("open", f"{n.name} {pid} sem via ao plano"))
            continue
        roots = set()
        for pid in pad_ids:
            idx = [k for k, it in enumerate(mine) if it[4] == "pad" and it[5] == pid]
            roots.add(find(idx[0]) if idx else -1)
        # pads de furo passante e vias conectam camadas porque aparecem em todas; basta checar 1 raiz
        if len(roots) > 1:
            vio.append(Violation("open", f"{n.name}: {len(roots)} grupos"))
    return vio
