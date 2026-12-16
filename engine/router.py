"""Roteador de grade multicamada (A*), grade fixa de 0,25 mm (parte da simulação).

Regras aplicadas: largura por classe de rede, folga por par de classes, via por classe, pads e vias
estrangeiros como obstáculos com folga exata (aritmética inteira), GND por via curta ao plano L1,
ordem das redes como parâmetro, orçamento de expansões por conexão, nova rodada com redes que
falharam na frente (`retries`). Cobre da mesma rede nunca bloqueia.
"""
from __future__ import annotations

import heapq
from dataclasses import dataclass

import numpy as np

from engine.model import (ROUTABLE, Board, Placement, Rect, all_placements, courtyard, pad_net_map,
                          pad_rect)



@dataclass(frozen=True)
class Track:
    net: str
    layer: int
    a: tuple[int, int]
    b: tuple[int, int]
    width: int


@dataclass(frozen=True)
class Via:
    net: str
    at: tuple[int, int]
    drill: int
    dia: int


@dataclass
class RouteResult:
    tracks: list
    vias: list
    open_pins: int
    total_pins: int          # pinos que precisavam de conexão
    open_nets: list
    length: int              # nm de cobre em trilhas
    unrouted_est: int        # nm Manhattan estimados das conexões que faltaram
    expansions: int
    window: Rect

    @property
    def complete(self) -> bool:
        return self.open_pins == 0


@dataclass
class _Item:
    net: str
    cls: str
    layers: tuple[int, ...]   # índices de grade
    rect: Rect
    is_via: bool = False


def _idx_range(lo: int, hi: int, o: int, g: int, n: int) -> tuple[int, int]:
    """Células cujo centro está no intervalo ABERTO (lo, hi). Retorna [i0, i1) recortado a [0, n)."""
    half = g // 2
    i0 = (lo - o - half) // g + 1
    i1 = -((-(hi - o - half)) // g)   # ceil
    return max(i0, 0), min(i1, n)


def window_for(board: Board, pl: dict[str, Placement]) -> Rect:
    full = all_placements(board, pl)
    r: Rect | None = None
    for c in board.components:
        cy = courtyard(board, c, full[c.ref])
        r = cy if r is None else r.union(cy)
    assert r is not None
    return r.inflate(board.rules.route_margin)


def route(board: Board, pl: dict[str, Placement], order: list[str] | None = None, *,
          max_expand: int = 40_000, retries: int = 0, window: Rect | None = None) -> RouteResult:
    best: RouteResult | None = None
    order = list(order) if order else [n.name for n in board.nets]
    for attempt in range(retries + 1):
        res = _route_once(board, pl, order, max_expand, window)
        if best is None or res.open_pins < best.open_pins:
            best = res
        if res.complete or attempt == retries:
            break
        failed = [n for n in order if n in set(res.open_nets)]
        order = failed + [n for n in order if n not in failed]
    assert best is not None
    return best


def _route_once(board: Board, pl: dict[str, Placement], order: list[str], max_expand: int,
                window: Rect | None) -> RouteResult:
    rules = board.rules
    g = rules.grid
    LAYERS = rules.layers            # índice de grade -> camada física
    NL = len(LAYERS)
    ALL = tuple(range(NL))
    BOT = LAYERS.index(3) if 3 in LAYERS else NL - 1
    full = all_placements(board, pl)
    win = window or window_for(board, pl)
    ox, oy = win.x0, win.y0
    nx, ny = -(-win.w // g), -(-win.h // g)
    net_of = pad_net_map(board)
    cls_of = {n.name: n.cls for n in board.nets}

    items: list[_Item] = []
    pins: dict[str, list[tuple[Rect, tuple[int, ...]]]] = {n.name: [] for n in board.nets}
    for c in board.components:
        p = full[c.ref]
        for pd in c.fp.pads:
            r = pad_rect(pd, p)
            lay = ALL if pd.thru else ((0,) if p.layer == 0 else (BOT,))
            net = net_of.get((c.ref, pd.name))
            items.append(_Item(net or f"~{c.ref}.{pd.name}", cls_of.get(net, rules.default_class), lay, r))
            if net:
                pins[net].append((r, lay))
    for k in board.blocked:  # keepout: cobre fantasma de rede inexistente
        items.append(_Item("~keepout", rules.default_class, ALL, k))

    tracks: list[Track] = []
    vias: list[Via] = []
    open_pins = 0
    total_pins = 0
    open_nets: list[str] = []
    length = 0
    unrouted = 0
    expansions = 0
    nets = {n.name: n for n in board.nets}

    def paint(net: str, cls: str, radius: int, for_via: bool) -> list[np.ndarray]:
        masks = [np.zeros((ny, nx), dtype=bool) for _ in ALL]
        for it in items:
            if it.net == net:
                continue
            r = rules.clearance(cls, it.cls) + radius
            ex = it.rect
            i0, i1 = _idx_range(ex.x0 - r, ex.x1 + r, ox, g, nx)
            j0, j1 = _idx_range(ex.y0 - r, ex.y1 + r, oy, g, ny)
            if i0 >= i1 or j0 >= j1:
                continue
            for li in it.layers:
                masks[li][j0:j1, i0:i1] = True
        # fora da janela interna (folga de borda) também bloqueia
        e = rules.edge_clearance + radius
        ia, ib = _idx_range(win.x0 + e, win.x1 - e, ox, g, nx)
        ja, jb = _idx_range(win.y0 + e, win.y1 - e, oy, g, ny)
        for m in masks:
            keep = np.zeros_like(m)
            keep[ja:jb, ia:ib] = True
            m |= ~keep
        return masks

    def terminals(r: Rect, lay: tuple[int, ...], blocked: list[np.ndarray]) -> list[tuple[int, int, int]]:
        i0, i1 = _idx_range(r.x0 - 1, r.x1 + 1, ox, g, nx)
        j0, j1 = _idx_range(r.y0 - 1, r.y1 + 1, oy, g, ny)
        out = []
        for li in lay:
            for j in range(j0, j1):
                for i in range(i0, i1):
                    if not blocked[li][j, i]:
                        out.append((li, i, j))
        if not out:  # pad menor que a célula: aceita a célula mais próxima do centro
            cx, cy = (r.x0 + r.x1) // 2, (r.y0 + r.y1) // 2
            i = min(max((cx - ox) // g, 0), nx - 1)
            j = min(max((cy - oy) // g, 0), ny - 1)
            for li in lay:
                if not blocked[li][j, i]:
                    out.append((li, i, j))
        return out

    def center(i: int, j: int) -> tuple[int, int]:
        return ox + i * g + g // 2, oy + j * g + g // 2

    def astar(sources, goal_cells, blk, via_ok, plane_goal: bool, tx: int, ty: int, via_cost: int):
        nonlocal expansions
        gs = {s: 0 for s in sources}
        par: dict = {}
        h = [(0, n_, s) for n_, s in enumerate(sources)]
        heapq.heapify(h)
        cnt = len(sources)
        exp = 0
        while h:
            f, _, s = heapq.heappop(h)
            li, i, j = s
            gcur = gs[s]
            if s in goal_cells and not plane_goal:
                break
            if plane_goal and li == NL:
                break
            if f - (0 if plane_goal else (abs(i - tx) + abs(j - ty))) > gcur:
                continue
            exp += 1
            if exp > max_expand:
                expansions += exp
                return None
            if li == NL:
                continue
            for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                a, b = i + di, j + dj
                if 0 <= a < nx and 0 <= b < ny and not blk[li][b, a]:
                    t = (li, a, b)
                    ng = gcur + 1
                    if ng < gs.get(t, 1 << 30):
                        gs[t] = ng
                        par[t] = s
                        heapq.heappush(h, (ng + (0 if plane_goal else abs(a - tx) + abs(b - ty)), cnt, t))
                        cnt += 1
            if via_ok[j, i]:
                if plane_goal and li == 0:
                    t = (NL, i, j)       # estado "plano" (cada via curta ao L1)
                    ng = gcur + via_cost
                    if ng < gs.get(t, 1 << 30):
                        gs[t] = ng
                        par[t] = s
                        heapq.heappush(h, (ng, cnt, t))
                        cnt += 1
                for lj in ALL:
                    if lj != li and not blk[lj][j, i]:
                        t = (lj, i, j)
                        ng = gcur + via_cost
                        if ng < gs.get(t, 1 << 30):
                            gs[t] = ng
                            par[t] = s
                            heapq.heappush(h, (ng + (0 if plane_goal else abs(i - tx) + abs(j - ty)), cnt, t))
                            cnt += 1
        else:
            expansions += exp
            return None
        expansions += exp
        end = s
        path = [end]
        while path[-1] in par:
            path.append(par[path[-1]])
        path.reverse()
        return path

    def emit(net: str, cls: str, path, width: int, rv: int) -> None:
        nonlocal length
        cr = rules.rule(cls)
        run_start = None
        for k in range(len(path) - 1):
            (l0, i0, j0), (l1, i1, j1) = path[k], path[k + 1]
            if l1 == NL or l0 != l1:
                vias.append(Via(net, center(i0, j0), cr.via_drill, cr.via_dia))
                items.append(_Item(net, cls, ALL, Rect(*(lambda c: (c[0] - cr.via_dia // 2, c[1] - cr.via_dia // 2,
                                                                    c[0] - cr.via_dia // 2 + cr.via_dia,
                                                                    c[1] - cr.via_dia // 2 + cr.via_dia))(center(i0, j0))), True))
        # trilhas: agrupa passos colineares na mesma camada
        k = 0
        while k < len(path) - 1:
            l0, i0, j0 = path[k]
            if path[k + 1][0] != l0 or path[k + 1][0] == NL:
                k += 1
                continue
            k2 = k + 1
            di, dj = path[k + 1][1] - i0, path[k + 1][2] - j0
            while (k2 + 1 < len(path) and path[k2 + 1][0] == l0
                   and (path[k2 + 1][1] - path[k2][1], path[k2 + 1][2] - path[k2][2]) == (di, dj)):
                k2 += 1
            a, b = center(i0, j0), center(path[k2][1], path[k2][2])
            tracks.append(Track(net, LAYERS[l0], a, b, width))
            length += abs(a[0] - b[0]) + abs(a[1] - b[1])
            hw = width // 2
            items.append(_Item(net, cls, (l0,), Rect(min(a[0], b[0]) - hw, min(a[1], b[1]) - hw,
                                                      max(a[0], b[0]) + hw + (width % 2),
                                                      max(a[1], b[1]) + hw + (width % 2))))
            k = k2

    for name in order:
        net = nets.get(name)
        isplane = rules.is_plane(net) if net is not None else False
        if net is None or len(pins[name]) < (1 if isplane else 2):
            continue
        cls = net.cls
        cr = rules.rule(cls)
        wnet = rules.net_width(cls, isplane)
        blk = paint(name, cls, wnet // 2, False)
        vblk = paint(name, cls, cr.via_dia // 2, True)
        via_ok = ~np.logical_or.reduce(vblk)
        pl_pins = pins[name]
        total_pins += len(pl_pins) if isplane else len(pl_pins) - 1
        if isplane:
            failed = 0
            for r, lay in pl_pins:
                src = terminals(r, lay, blk)
                path = astar(src, set(), blk, via_ok, True, 0, 0, rules.via_cost) if src else None
                if path is None:
                    failed += 1
                    unrouted += 4 * g
                    continue
                emit(name, cls, path, wnet, cr.via_dia // 2)
            if failed:
                open_pins += failed
                open_nets.append(name)
            continue
        # Prim: parte do pino mais central, liga o mais próximo da árvore
        cent = [((r.x0 + r.x1) // 2, (r.y0 + r.y1) // 2) for r, _ in pl_pins]
        mx = sum(c[0] for c in cent) // len(cent)
        my = sum(c[1] for c in cent) // len(cent)
        first = min(range(len(cent)), key=lambda k: abs(cent[k][0] - mx) + abs(cent[k][1] - my))
        tree: set = set(terminals(pl_pins[first][0], pl_pins[first][1], blk))
        remaining = [k for k in range(len(pl_pins)) if k != first]
        net_failed = False
        in_tree = [first]
        if not tree:
            open_pins += len(remaining)
            unrouted += len(remaining) * 4 * g
            open_nets.append(name)
            continue
        while remaining:
            k = min(remaining, key=lambda q: min(abs(cent[q][0] - cent[t][0]) + abs(cent[q][1] - cent[t][1])
                                                  for t in in_tree))
            remaining.remove(k)
            goal = set(terminals(pl_pins[k][0], pl_pins[k][1], blk))
            path = None
            if goal:
                gi = ((cent[k][0] - ox) // g, (cent[k][1] - oy) // g)
                path = astar(list(tree), goal, blk, via_ok, False, gi[0], gi[1], rules.via_cost)
            if path is None:
                open_pins += 1
                net_failed = True
                t = min(in_tree, key=lambda q: abs(cent[k][0] - cent[q][0]) + abs(cent[k][1] - cent[q][1]))
                unrouted += abs(cent[k][0] - cent[t][0]) + abs(cent[k][1] - cent[t][1])
                continue
            emit(name, cls, path, wnet, cr.via_dia // 2)
            tree.update(path)
            tree.update(terminals(pl_pins[k][0], pl_pins[k][1], blk))
            in_tree.append(k)
            # as próximas ligações podem reaproveitar o cobre recém criado: nada a repintar (mesma rede)
        if net_failed:
            open_nets.append(name)
        # cobre novo da rede passa a bloquear as redes seguintes (items já recebeu os itens em emit)

    return RouteResult(tracks, vias, open_pins, total_pins, open_nets, length, unrouted, expansions, win)
