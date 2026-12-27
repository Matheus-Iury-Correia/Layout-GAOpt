"""DRC independente: confere o resultado com geometria exata (não usa a grade nem o código do roteador).

"footprint_clearance": pads de redes diferentes do MESMO componente mais próximos que a regra exige. É propriedade do
footprint (posição e roteamento não resolvem), então é reportada à parte e não conta como defeito do layout.
Verifica: sobreposição e folga entre courtyards; folga cobre-cobre entre redes diferentes (pads, trilhas, vias,
por camada, com folga por par de classes); largura mínima e largura da classe; anel e furo da via; furo-furo;
cobre à borda do contorno; keepouts; e conectividade (cada rede forma um só grupo).
"""
from __future__ import annotations

from dataclasses import dataclass

from engine.model import Board, Layout, Rect, all_placements, courtyard, pad_net_map, pad_rect, slot_rects


@dataclass(frozen=True)
class Violation:
    kind: str
    detail: str


def _seg_rect(t) -> Rect:   # caixa envolvente (para diagonais é só filtro; a checagem exata usa o polígono)
    hw = t.width // 2
    return Rect(min(t.a[0], t.b[0]) - hw, min(t.a[1], t.b[1]) - hw,
                max(t.a[0], t.b[0]) + t.width - hw, max(t.a[1], t.b[1]) + t.width - hw)


def _poly(t):
    """Polígono (convexo) exato de uma trilha diagonal: retângulo girado, sem tampas. None se ortogonal."""
    (ax, ay), (bx, by) = t.a, t.b
    if ax == bx or ay == by:
        return None
    dx, dy = bx - ax, by - ay
    L = (dx * dx + dy * dy) ** 0.5
    nx, ny = -dy / L * t.width / 2, dx / L * t.width / 2
    return [(ax + nx, ay + ny), (bx + nx, by + ny), (bx - nx, by - ny), (ax - nx, ay - ny)]


def _rect_poly(r: Rect):
    return [(r.x0, r.y0), (r.x1, r.y0), (r.x1, r.y1), (r.x0, r.y1)]


def _pt_seg(p, a, b) -> float:
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / (dx * dx + dy * dy)))
    return ((p[0] - ax - t * dx) ** 2 + (p[1] - ay - t * dy) ** 2) ** 0.5


def _cross(o, a, b) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _seg_cross(a, b, c, d) -> bool:
    """Segmentos [a,b] e [c,d] se cruzam ou se tocam."""
    d1, d2, d3, d4 = _cross(c, d, a), _cross(c, d, b), _cross(a, b, c), _cross(a, b, d)
    if ((d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0)) and ((d3 > 0 and d4 < 0) or (d3 < 0 and d4 > 0)):
        return True
    return ((d1 == 0 and _pt_seg(a, c, d) == 0) or (d2 == 0 and _pt_seg(b, c, d) == 0)
            or (d3 == 0 and _pt_seg(c, a, b) == 0) or (d4 == 0 and _pt_seg(d, a, b) == 0))


def _inside(p, poly) -> bool:
    n = len(poly)
    s = [_cross(poly[i], poly[(i + 1) % n], p) for i in range(n)]
    return all(v >= 0 for v in s) or all(v <= 0 for v in s)


def poly_dist(P, Q) -> float:
    """Distância euclidiana exata entre dois polígonos convexos (0 se tocam ou se sobrepõem)."""
    n, m = len(P), len(Q)
    for i in range(n):
        for j in range(m):
            if _seg_cross(P[i], P[(i + 1) % n], Q[j], Q[(j + 1) % m]):
                return 0.0
    if _inside(P[0], Q) or _inside(Q[0], P):
        return 0.0
    d = min(_pt_seg(p, Q[j], Q[(j + 1) % m]) for p in P for j in range(m))
    return min(d, min(_pt_seg(q, P[i], P[(i + 1) % n]) for q in Q for i in range(n)))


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
        out.append((t.net, cls.get(t.net, board.rules.default_class), t.layer, _seg_rect(t), "track", f"T{k}", _poly(t)))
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
    # --- cortes (slots) que acompanham as peças
    slots = [(c.ref, sr) for c in board.components for sr in slot_rects(c, full[c.ref])]
    if slots:
        for ref, sr in slots:
            if not board.region.contains(sr):
                vio.append(Violation("slot_region", f"{ref} corte fora da região"))
            for oref, cy in cys:
                if oref != ref and cy.intersects(sr):
                    vio.append(Violation("slot_component", f"{ref} corte x courtyard {oref}"))
    # --- cobre
    items = copper_items(board, layout)
    for ref, sr in slots:
        for it in items:
            if it[4] == "pad" and it[5].split(".")[0] == ref:
                continue
            g = sr.gap(it[3])
            if g >= R.edge_clearance - 0.5:
                continue
            if len(it) > 6 and it[6]:
                g = poly_dist(_rect_poly(sr), it[6])
                if g >= R.edge_clearance - 0.5:
                    continue
            vio.append(Violation("slot_copper", f"{ref} corte x {it[0]}:{it[5]} L{it[2]} {g/1e6:.3f} mm < {R.edge_clearance/1e6:.3f}"))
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
                g = ia[3].gap(ib[3])
                if g >= need - 0.5 and not (len(ia) > 6 and ia[6] or len(ib) > 6 and ib[6]):
                    continue
                if g >= need + 1:                      # caixas distantes: nenhuma forma pode violar
                    continue
                pa = ia[6] if len(ia) > 6 and ia[6] else _rect_poly(ia[3])
                pb = ib[6] if len(ib) > 6 and ib[6] else _rect_poly(ib[3])
                if len(ia) > 6 and ia[6] or len(ib) > 6 and ib[6]:
                    g = poly_dist(pa, pb)
                if g < need - 0.5:
                    same_fp = ia[4] == ib[4] == "pad" and ia[5].split(".")[0] == ib[5].split(".")[0]
                    vio.append(Violation("footprint_clearance" if same_fp else "clearance", f"L{ly} {ia[0]}:{ia[5]} x {ib[0]}:{ib[5]} "
                                         f"{g/1e6:.3f} mm < {need/1e6:.3f}"))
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
    if not R.via_in_pad and vs:      # DFM M-01/M-04: via sobre ou junto de pad (qualquer rede) estraga a máscara/solda
        pads = {it[5]: it[3] for it in copper_items(board, layout) if it[4] == "pad"}
        for k, v in enumerate(vs):
            h = v.dia // 2
            for pid, r in pads.items():
                gx = max(r.x0 - (v.at[0] + h), (v.at[0] - h) - r.x1, 0)
                gy = max(r.y0 - (v.at[1] + h), (v.at[1] - h) - r.y1, 0)
                if max(gx, gy) < R.via_pad_gap - 0.5:
                    vio.append(Violation("via_in_pad", f"V{k} {v.net} x {pid} {max(gx, gy)/1e6:.3f} mm < {R.via_pad_gap/1e6:.3f}"))
                    break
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
                if ia[2] == ib[2] and ia[3].gap(ib[3]) == 0 and (len(ia) > 6 and ia[6] or len(ib) > 6 and ib[6]):
                    touch = poly_dist(ia[6] if len(ia) > 6 and ia[6] else _rect_poly(ia[3]),
                                      ib[6] if len(ib) > 6 and ib[6] else _rect_poly(ib[3])) == 0
                else:
                    touch = ia[2] == ib[2] and ia[3].gap(ib[3]) == 0
                if touch or (ia[5] == ib[5] and ia[4] != 'track'):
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
