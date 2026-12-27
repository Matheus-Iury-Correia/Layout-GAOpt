"""Roteador de grade multicamada (A*), grade fixa de 0,25 mm (parte da simulação).

Regras aplicadas: largura por classe de rede, folga por par de classes, via por classe, pads e vias
estrangeiros como obstáculos com folga exata (aritmética inteira), GND por via curta ao plano L1,
ordem das redes como parâmetro, orçamento de expansões por conexão, nova rodada com redes que
falharam na frente (`retries`). Cobre da mesma rede nunca bloqueia.

Melhorias de roteamento (opcionais, desligadas por padrão para manter a saída anterior):
- `ripup=N`: estilo Freerouting. Rede que falha é roteada de novo com o cobre alheio como obstáculo
  *suave* (custo), as redes atravessadas são desfeitas e refeitas depois, no máximo N tentativas.
- Negociação de congestionamento estilo PathFinder/OrthoRoute: cada conflito soma custo de histórico
  nas células e o custo de presença cresce a cada tentativa, o que quebra ciclos de disputa.
- `polish=K`: K passadas em que cada rede completa é refeita com as demais fixas, mantendo o
  resultado só se `comprimento + vias` não piorar.
"""
from __future__ import annotations

import heapq
import math
from dataclasses import dataclass

import numpy as np

from engine.model import (Board, Placement, Rect, all_placements, courtyard, pad_net_map,
                          pad_rect, slot_rects)


_DIAG = math.sqrt(2.0)          # custo do passo diagonal (passo ortogonal = 1)
_DIAG_X = _DIAG - 1.0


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
    ripups: int = 0          # tentativas suaves (rip-up) feitas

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


class _NS:
    """Estado de uma rede já roteada (ou pendente de reroteamento)."""
    __slots__ = ("tracks", "vias", "items", "open", "unrouted", "total", "length", "pending")

    def __init__(self, total: int):
        self.tracks: list = []
        self.vias: list = []
        self.items: list = []
        self.open = 0
        self.unrouted = 0
        self.total = total
        self.length = 0
        self.pending = False


class _Session:
    PRES0, PRES_STEP, HIST = 10, 1, 6      # custo de presença inicial, crescimento por tentativa, histórico por conflito

    def __init__(self, board: Board, pl: dict[str, Placement], max_expand: int, window: Rect | None):
        self.board = board
        self.rules = rules = board.rules
        self.g = rules.grid
        self.LAYERS = rules.layers
        self.NL = len(self.LAYERS)
        self.ALL = tuple(range(self.NL))
        self.BOT = self.LAYERS.index(3) if 3 in self.LAYERS else self.NL - 1
        self.max_expand = max_expand
        full = all_placements(board, pl)
        self.win = win = window or window_for(board, pl)
        self.ox, self.oy = win.x0, win.y0
        self.nx, self.ny = -(-win.w // self.g), -(-win.h // self.g)
        net_of = pad_net_map(board)
        cls_of = {n.name: n.cls for n in board.nets}
        self.nets = {n.name: n for n in board.nets}
        self.fixed: dict[str, list[_Item]] = {}
        self.pins: dict[str, list] = {n.name: [] for n in board.nets}
        for c in board.components:
            p = full[c.ref]
            for pd in c.fp.pads:
                r = pad_rect(pd, p)
                lay = self.ALL if pd.thru else ((0,) if p.layer == 0 else (self.BOT,))
                net = net_of.get((c.ref, pd.name))
                nm = net or f"~{c.ref}.{pd.name}"
                self.fixed.setdefault(nm, []).append(_Item(nm, cls_of.get(net, rules.default_class), lay, r))
                if net:
                    self.pins[net].append((r, lay))
        for c in board.components:   # cortes da placa: bloqueio de cobre em todas as camadas (folga = edge_clearance)
            for q in slot_rects(c, full[c.ref]):
                self.fixed.setdefault("~slot", []).append(_Item("~slot", rules.default_class, self.ALL, q))
        for k in board.blocked:
            self.fixed.setdefault("~keepout", []).append(_Item("~keepout", rules.default_class, self.ALL, k))
        self.copper: dict[str, list[_Item]] = {}
        self.ver: dict[str, int] = {}
        self.mc: dict = {}
        self.edge: dict[int, np.ndarray] = {}
        self.hist = [np.zeros((self.ny, self.nx), dtype=np.int32) for _ in self.ALL]
        self.states: dict[str, _NS] = {}
        self.expansions = 0
        self.soft_attempts = 0
        self._via_ok = None
        self._drill = 0
        self._vip: dict[int, np.ndarray] = {}
        self.via_cost = rules.via_cost
        self.prefdir: tuple = ()          # por camada de grade: 'H', 'V' ou '' (sem preferência)
        self.wrong = 0                    # custo extra do passo na direção não preferida
        self.diag = False                 # permite passos de 45° (grade e regras inalteradas)

    # ---------- máscaras ----------
    def _edge(self, radius: int) -> np.ndarray:
        m = self.edge.get(radius)
        if m is None:
            g, win, rules = self.g, self.win, self.rules
            e = rules.edge_clearance + radius
            ia, ib = _idx_range(win.x0 + e, win.x1 - e, self.ox, g, self.nx)
            ja, jb = _idx_range(win.y0 + e, win.y1 - e, self.oy, g, self.ny)
            keep = np.zeros((self.ny, self.nx), dtype=bool)
            keep[ja:jb, ia:ib] = True
            m = ~keep
            self.edge[radius] = m
        return m

    def _omask(self, o: str, kind: int, cls: str, radius: int):
        items = self.fixed.get(o) if kind == 0 else self.copper.get(o)
        if not items:
            return None
        ver = 0 if kind == 0 else self.ver.get(o, 0)
        key = (o, kind, cls, radius)
        c = self.mc.get(key)
        if c is not None and c[0] == ver:
            return c[1]
        g, ox, oy, nx, ny, rules = self.g, self.ox, self.oy, self.nx, self.ny, self.rules
        masks = [np.zeros((ny, nx), dtype=bool) for _ in self.ALL]
        for it in items:
            r = (rules.edge_clearance if it.net == "~slot" else rules.clearance(cls, it.cls)) + radius
            ex = it.rect
            i0, i1 = _idx_range(ex.x0 - r, ex.x1 + r, ox, g, nx)
            j0, j1 = _idx_range(ex.y0 - r, ex.y1 + r, oy, g, ny)
            if i0 >= i1 or j0 >= j1:
                continue
            for li in it.layers:
                masks[li][j0:j1, i0:i1] = True
        self.mc[key] = (ver, masks)
        return masks

    def _vip_mask(self, vradius: int) -> np.ndarray:
        """Células onde uma via (raio vradius) ficaria sobre ou a menos de via_pad_gap de QUALQUER pad (DFM M-01/M-04)."""
        m = self._vip.get(vradius)
        if m is None:
            g, ox, oy, nx, ny = self.g, self.ox, self.oy, self.nx, self.ny
            m = np.zeros((ny, nx), dtype=bool)
            if not self.rules.via_in_pad:
                r = vradius + self.rules.via_pad_gap
                for items in self.fixed.values():
                    for it in items:
                        if it.net in ("~keepout", "~slot"):
                            continue
                        e = it.rect
                        i0, i1 = _idx_range(e.x0 - r, e.x1 + r, ox, g, nx)
                        j0, j1 = _idx_range(e.y0 - r, e.y1 + r, oy, g, ny)
                        if i0 < i1 and j0 < j1:
                            m[j0:j1, i0:i1] = True
            self._vip[vradius] = m
        return m

    def _blocked(self, net: str, cls: str, radius: int, with_copper: bool) -> list[np.ndarray]:
        e = self._edge(radius)
        m = [e.copy() for _ in self.ALL]
        for o in self.fixed:
            if o != net:
                om = self._omask(o, 0, cls, radius)
                if om is not None:
                    for li in self.ALL:
                        m[li] |= om[li]
        if with_copper:
            for o in self.copper:
                if o != net:
                    om = self._omask(o, 1, cls, radius)
                    if om is not None:
                        for li in self.ALL:
                            m[li] |= om[li]
        return m

    # ---------- geometria ----------
    def center(self, i: int, j: int) -> tuple[int, int]:
        return self.ox + i * self.g + self.g // 2, self.oy + j * self.g + self.g // 2

    def terminals(self, r: Rect, lay, blocked):
        g, ox, oy, nx, ny = self.g, self.ox, self.oy, self.nx, self.ny
        i0, i1 = _idx_range(r.x0 - 1, r.x1 + 1, ox, g, nx)
        j0, j1 = _idx_range(r.y0 - 1, r.y1 + 1, oy, g, ny)
        out = []
        for li in lay:
            for j in range(j0, j1):
                for i in range(i0, i1):
                    if not blocked[li][j, i]:
                        out.append((li, i, j))
        if not out:
            cx, cy = (r.x0 + r.x1) // 2, (r.y0 + r.y1) // 2
            i = min(max((cx - ox) // g, 0), nx - 1)
            j = min(max((cy - oy) // g, 0), ny - 1)
            for li in lay:
                if not blocked[li][j, i]:
                    out.append((li, i, j))
        return out

    def astar(self, sources, goal_cells, blk, via_ok, plane_goal, tx, ty, via_cost, cost=None, vextra=None, sblk=None):
        NL, nx, ny, ALL = self.NL, self.nx, self.ny, self.ALL
        diag = self.diag
        sb = sblk if sblk is not None else blk
        if diag:
            def hf(a, b):
                dx, dy = abs(a - tx), abs(b - ty)
                return max(dx, dy) + _DIAG_X * min(dx, dy)
        else:
            def hf(a, b):
                return abs(a - tx) + abs(b - ty)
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
            if f - (0 if plane_goal else hf(i, j)) > gcur:
                continue
            exp += 1
            if exp > self.max_expand:
                self.expansions += exp
                return None
            if li == NL:
                continue
            pd_ = self.prefdir[li] if self.wrong else ""
            for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                a, b = i + di, j + dj
                if 0 <= a < nx and 0 <= b < ny and not blk[li][b, a]:
                    t = (li, a, b)
                    ng = gcur + 1 + (int(cost[li][b, a]) if cost is not None else 0)
                    if pd_ and ((pd_ == "H") != (di != 0)):
                        ng += self.wrong
                    if ng < gs.get(t, 1 << 30):
                        gs[t] = ng
                        par[t] = s
                        heapq.heappush(h, (ng + (0 if plane_goal else hf(a, b)), cnt, t))
                        cnt += 1
            if diag:
                # diagonal de 45° só se as duas células laterais também estão livres (sem cortar quina)
                for di, dj in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
                    a, b = i + di, j + dj
                    if (0 <= a < nx and 0 <= b < ny and not blk[li][b, a] and not sb[li][j, a] and not sb[li][b, i]):
                        t = (li, a, b)
                        ng = gcur + _DIAG + (int(cost[li][b, a]) if cost is not None else 0)
                        if ng < gs.get(t, 1 << 30):
                            gs[t] = ng
                            par[t] = s
                            heapq.heappush(h, (ng + (0 if plane_goal else hf(a, b)), cnt, t))
                            cnt += 1
            if via_ok[j, i]:
                vx = int(vextra[j, i]) if vextra is not None else 0
                if plane_goal and li == 0:
                    t = (NL, i, j)
                    ng = gcur + via_cost + vx
                    if ng < gs.get(t, 1 << 30):
                        gs[t] = ng
                        par[t] = s
                        heapq.heappush(h, (ng, cnt, t))
                        cnt += 1
                for lj in ALL:
                    if lj != li and not blk[lj][j, i]:
                        t = (lj, i, j)
                        ng = gcur + via_cost + vx + (int(cost[lj][j, i]) if cost is not None else 0)
                        if ng < gs.get(t, 1 << 30):
                            gs[t] = ng
                            par[t] = s
                            heapq.heappush(h, (ng + (0 if plane_goal else hf(i, j)), cnt, t))
                            cnt += 1
        else:
            self.expansions += exp
            return None
        self.expansions += exp
        end = s
        path = [end]
        while path[-1] in par:
            path.append(par[path[-1]])
        path.reverse()
        return path

    def _side(self, blk, soft: bool):
        """Máscara das células laterais de um passo diagonal: em modo suave, qualquer cobre alheio também as bloqueia
        (a diagonal nunca passa raspando cobre de outra rede; só a célula de destino pode ser conflito suave)."""
        if not (self.diag and soft):
            return None
        ac = getattr(self, "_anycop", None)
        return [blk[li] | ac[li] for li in self.ALL] if ac is not None else None

    def _near_vias(self, ns: _NS, i: int, j: int) -> None:
        """Proíbe, para as próximas ligações da MESMA rede, vias cujo furo fique a menos de
        `furo + hole_gap` deste (o DRC checa furo a furo, inclusive dentro da rede)."""
        va = self._via_ok
        if va is None:
            return
        g = self.g
        mind = self._drill + self.rules.hole_gap
        r = mind // g + 1
        for dj in range(-r, r + 1):
            for di in range(-r, r + 1):
                if (di or dj) and (di * g) ** 2 + (dj * g) ** 2 < mind * mind:
                    a, b = i + di, j + dj
                    if 0 <= a < self.nx and 0 <= b < self.ny:
                        va[b, a] = False

    def _bad_via(self, path):
        """Primeira via do caminho que fica perto demais (furo a furo) de outra via do MESMO caminho."""
        NL, g = self.NL, self.g
        mind = self._drill + self.rules.hole_gap
        vs = []
        for k in range(len(path) - 1):
            (l0, i0, j0), (l1, _, _) = path[k], path[k + 1]
            if l1 == NL or l0 != l1:
                vs.append((i0, j0))
        for b in range(1, len(vs)):
            for a in range(b):
                dx, dy = (vs[a][0] - vs[b][0]) * g, (vs[a][1] - vs[b][1]) * g
                if (dx or dy) and dx * dx + dy * dy < mind * mind:
                    return vs[b]
        return None

    def search(self, sources, goal_cells, blk, via_ok, plane_goal, tx, ty, via_cost, cost=None, vextra=None, sblk=None):
        """A* que repete a busca quando o caminho põe duas vias a menos de furo + hole_gap uma da outra."""
        va = via_ok
        for _ in range(5):
            path = self.astar(sources, goal_cells, blk, va, plane_goal, tx, ty, via_cost, cost, vextra, sblk)
            if path is None:
                return None
            bad = self._bad_via(path)
            if bad is None:
                return path
            if va is via_ok:
                va = via_ok.copy()
            va[bad[1], bad[0]] = False
        return None

    def emit(self, ns: _NS, net: str, cls: str, path, width: int) -> None:
        NL, LAYERS, ALL = self.NL, self.LAYERS, self.ALL
        cr = self.rules.rule(cls)
        cu = self.copper.setdefault(net, [])
        for k in range(len(path) - 1):
            (l0, i0, j0), (l1, _, _) = path[k], path[k + 1]
            if l1 == NL or l0 != l1:
                c = self.center(i0, j0)
                if any(v.at == c for v in ns.vias):
                    continue                      # trecho reaproveita via já existente da rede
                self._near_vias(ns, i0, j0)
                ns.vias.append(Via(net, c, cr.via_drill, cr.via_dia))
                d = cr.via_dia
                cu.append(_Item(net, cls, ALL, Rect(c[0] - d // 2, c[1] - d // 2, c[0] - d // 2 + d, c[1] - d // 2 + d), True))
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
            a, b = self.center(i0, j0), self.center(path[k2][1], path[k2][2])
            ns.tracks.append(Track(net, LAYERS[l0], a, b, width))
            hw = width // 2
            if di and dj:
                # diagonal: o obstáculo é uma cadeia de quadrados (centros e pontos médios) que COBRE a faixa
                # inclinada: meia-aresta = g/4 (espaçamento) + hw/sqrt(2) (meia-largura projetada), arredondada p/ cima
                ns.length += int(round(math.hypot(a[0] - b[0], a[1] - b[1])))
                hq = int(self.g / 4 + hw * 0.7071068) + 2
                cs = [self.center(path[q][1], path[q][2]) for q in range(k, k2 + 1)]
                pts = []
                for q, c in enumerate(cs):
                    pts.append(c)
                    if q + 1 < len(cs):
                        pts.append(((c[0] + cs[q + 1][0]) // 2, (c[1] + cs[q + 1][1]) // 2))
                for cx, cy in pts:
                    cu.append(_Item(net, cls, (l0,), Rect(cx - hq, cy - hq, cx + hq, cy + hq)))
            else:
                ns.length += abs(a[0] - b[0]) + abs(a[1] - b[1])
                cu.append(_Item(net, cls, (l0,), Rect(min(a[0], b[0]) - hw, min(a[1], b[1]) - hw,
                                                      max(a[0], b[0]) + hw + (width % 2),
                                                      max(a[1], b[1]) + hw + (width % 2))))
            k = k2
        self.ver[net] = self.ver.get(net, 0) + 1
        ns.items = cu

    # ---------- estado por rede ----------
    def _total(self, name: str) -> int | None:
        net = self.nets.get(name)
        if net is None:
            return None
        isplane = self.rules.is_plane(net)
        n = len(self.pins[name])
        if n < (1 if isplane else 2):
            return None
        return n if isplane else n - 1

    def _clear(self, name: str) -> None:
        self.copper[name] = []          # lista nova: nunca compartilha com um snapshot
        self.ver[name] = self.ver.get(name, 0) + 1

    def _rip(self, name: str) -> None:
        self._clear(name)
        ns = _NS(self._total(name) or 0)
        ns.pending = True
        self.states[name] = ns

    def _soft_ctx(self, net: str, cls: str, radius: int, vradius: int, pres: int):
        cnt = [np.zeros((self.ny, self.nx), dtype=np.int32) for _ in self.ALL]
        vcnt = np.zeros((self.ny, self.nx), dtype=np.int32)
        per, vper = {}, {}
        for o in self.copper:
            if o == net:
                continue
            om = self._omask(o, 1, cls, radius)
            if om is None:
                continue
            per[o] = om
            for li in self.ALL:
                cnt[li] += om[li]
            vm = self._omask(o, 1, cls, vradius)
            vany = np.logical_or.reduce(vm)
            vper[o] = vany
            vcnt += vany
        cost = [pres * (cnt[li] > 0).astype(np.int32) + self.hist[li] for li in self.ALL]
        vextra = pres * (vcnt > 0).astype(np.int32)
        self._anycop = [c > 0 for c in cnt]
        return per, vper, cost, vextra

    def route_net(self, name: str, soft: bool = False, pres: int = 0) -> tuple[bool, list[str]]:
        """Roteia (ou refaz) uma rede. Em modo suave desfaz as redes atravessadas e devolve a lista."""
        rules, g, NL = self.rules, self.g, self.NL
        total = self._total(name)
        self._clear(name)
        if total is None:
            self.states.pop(name, None)
            return True, []
        net = self.nets[name]
        isplane = rules.is_plane(net)
        cls = net.cls
        cr = rules.rule(cls)
        wnet = rules.net_width(cls, isplane)
        ns = _NS(total)
        self.states[name] = ns
        radius, vradius = wnet // 2, cr.via_dia // 2
        pl_pins = self.pins[name]
        blk = self._blocked(name, cls, radius, not soft)
        vblk = self._blocked(name, cls, vradius, not soft)
        via_ok = ~np.logical_or.reduce(vblk) & ~self._vip_mask(vradius)
        self._via_ok, self._drill = via_ok, cr.via_drill
        ripped: list[str] = []

        def ctx():
            return self._soft_ctx(name, cls, radius, vradius, pres) if soft else (None, None, None, None)

        def settle(path, per, vper):
            """Em modo suave: acha redes atravessadas, soma histórico, desfaz."""
            hit: set[str] = set()
            prev = None
            for (li, i, j) in path:
                if li == NL:                       # via curta ao plano: checa a via no ponto
                    for o, vany in vper.items():
                        if vany[j, i]:
                            hit.add(o)
                            self.hist[0][j, i] += self.HIST
                    continue
                conflict = False
                for o, om in per.items():
                    if om[li][j, i]:
                        hit.add(o)
                        conflict = True
                if prev is not None and prev[0] != li and (prev[1], prev[2]) == (i, j):
                    for o, vany in vper.items():
                        if vany[j, i]:
                            hit.add(o)
                            conflict = True
                if conflict:
                    self.hist[li][j, i] += self.HIST
                prev = (li, i, j)
            for o in sorted(hit):
                self._rip(o)
                ripped.append(o)

        if isplane:
            for r, lay in pl_pins:
                per, vper, cost, vextra = ctx()
                src = self.terminals(r, lay, blk)
                path = self.search(src, set(), blk, via_ok, True, 0, 0, self.via_cost, cost, vextra, self._side(blk, soft)) if src else None
                if path is None:
                    ns.open += 1
                    ns.unrouted += 4 * g
                    continue
                if soft:
                    settle(path, per, vper)
                self.emit(ns, name, cls, path, wnet)
            return ns.open == 0, ripped
        cent = [((r.x0 + r.x1) // 2, (r.y0 + r.y1) // 2) for r, _ in pl_pins]
        mx = sum(c[0] for c in cent) // len(cent)
        my = sum(c[1] for c in cent) // len(cent)
        first = min(range(len(cent)), key=lambda k: abs(cent[k][0] - mx) + abs(cent[k][1] - my))
        tree: set = set(self.terminals(pl_pins[first][0], pl_pins[first][1], blk))
        remaining = [k for k in range(len(pl_pins)) if k != first]
        in_tree = [first]
        if not tree:
            ns.open += len(remaining)
            ns.unrouted += len(remaining) * 4 * g
            return False, ripped
        while remaining:
            k = min(remaining, key=lambda q: min(abs(cent[q][0] - cent[t][0]) + abs(cent[q][1] - cent[t][1])
                                                  for t in in_tree))
            remaining.remove(k)
            goal = set(self.terminals(pl_pins[k][0], pl_pins[k][1], blk))
            path = None
            per = vper = cost = vextra = None
            if goal:
                per, vper, cost, vextra = ctx()
                gi = ((cent[k][0] - self.ox) // g, (cent[k][1] - self.oy) // g)
                path = self.search(list(tree), goal, blk, via_ok, False, gi[0], gi[1], self.via_cost, cost, vextra, self._side(blk, soft))
            if path is None:
                ns.open += 1
                t = min(in_tree, key=lambda q: abs(cent[k][0] - cent[q][0]) + abs(cent[k][1] - cent[q][1]))
                ns.unrouted += abs(cent[k][0] - cent[t][0]) + abs(cent[k][1] - cent[t][1])
                continue
            if soft:
                settle(path, per, vper)
            self.emit(ns, name, cls, path, wnet)
            tree.update(path)
            tree.update(self.terminals(pl_pins[k][0], pl_pins[k][1], blk))
            in_tree.append(k)
        return ns.open == 0, ripped

    # ---------- orquestração ----------
    def _est_open(self) -> int:
        return sum(s.total if s.pending else s.open for s in self.states.values())

    def _est_cost(self) -> int:
        return sum(s.length + len(s.vias) * self.rules.via_cost * self.g for s in self.states.values())

    def _snapshot(self):
        return dict(self.states)

    def _restore(self, snap) -> None:
        self.states = dict(snap)
        for n in list(self.copper):
            self.copper[n] = []
            self.ver[n] = self.ver.get(n, 0) + 1
        for n, s in self.states.items():
            self.copper[n] = s.items
            self.ver[n] = self.ver.get(n, 0) + 1

    def ripup_loop(self, order: list[str], budget: int) -> None:
        queue = [n for n in order if n in self.states and self.states[n].open > 0]
        if not queue:
            return
        fresh = set(queue)                      # já falharam em modo duro com este cobre: pular nova tentativa dura
        best = (self._est_open(), self._est_cost())
        best_snap = self._snapshot()
        steps, limit = 0, 8 * budget + len(order)
        while queue and self.soft_attempts < budget and steps < limit:
            n = queue.pop(0)
            steps += 1
            ok = False
            if n not in fresh:
                ok, _ = self.route_net(n)
            fresh.discard(n)
            if not ok:
                self.soft_attempts += 1
                ok, ripped = self.route_net(n, soft=True, pres=self.PRES0 + self.PRES_STEP * self.soft_attempts)
                for r in ripped:
                    if r not in queue:
                        queue.append(r)
            if not any(s.pending for s in self.states.values()):
                cur = (self._est_open(), self._est_cost())
                if cur < best:
                    best, best_snap = cur, self._snapshot()
        if any(s.pending for s in self.states.values()) or (self._est_open(), self._est_cost()) > best:
            self._restore(best_snap)

    def polish(self, order: list[str], via_mult: float = 1.0) -> None:
        """Refaz cada rede completa com as demais fixas e `via_cost × via_mult`. Aceita se o resultado
        não piora comprimento nem número de vias e melhora um deles (dominância de Pareto)."""
        base = self.rules.via_cost
        for n in sorted((x for x in order if x in self.states), key=lambda x: -len(self.states[x].vias)):
            old = self.states[n]
            if old.open or old.pending or not old.tracks:
                continue
            self.via_cost = max(1, int(round(base * via_mult)))
            ok, _ = self.route_net(n)
            self.via_cost = base
            new = self.states[n]
            lv, nv = len(old.vias), len(new.vias)
            if ok and new.length <= old.length and nv <= lv and (new.length < old.length or nv < lv):
                continue
            self._clear(n)
            self.copper[n] = old.items
            self.ver[n] = self.ver.get(n, 0) + 1
            self.states[n] = old

    def result(self, order: list[str]) -> RouteResult:
        tracks, vias, open_nets = [], [], []
        open_pins = total = length = unrouted = 0
        for n in order:
            s = self.states.get(n)
            if s is None:
                continue
            tracks += s.tracks
            vias += s.vias
            total += s.total
            open_pins += s.open
            unrouted += s.unrouted
            length += s.length
            if s.open:
                open_nets.append(n)
        return RouteResult(tracks, vias, open_pins, total, open_nets, length, unrouted, self.expansions,
                           self.win, self.soft_attempts)


def route(board: Board, pl: dict[str, Placement], order: list[str] | None = None, *,
          max_expand: int = 40_000, retries: int = 0, window: Rect | None = None,
          ripup: int = 0, polish: int = 0, polish_via: float = 1.0,
          prefdir: tuple = (), wrong: int = 0, diag: bool = False) -> RouteResult:
    best: RouteResult | None = None
    order = list(order) if order else [n.name for n in board.nets]
    for attempt in range(retries + 1):
        res = _route_once(board, pl, order, max_expand, window, ripup, polish, polish_via, prefdir, wrong, diag)
        if best is None or res.open_pins < best.open_pins:
            best = res
        if res.complete or attempt == retries:
            break
        failed = [n for n in order if n in set(res.open_nets)]
        order = failed + [n for n in order if n not in failed]
    assert best is not None
    return best


def _route_once(board: Board, pl: dict[str, Placement], order: list[str], max_expand: int,
                window: Rect | None, ripup: int = 0, polish: int = 0, polish_via: float = 1.0, prefdir: tuple = (), wrong: int = 0, diag: bool = False) -> RouteResult:
    S = _Session(board, pl, max_expand, window)
    S.prefdir, S.wrong = tuple(prefdir), wrong
    S.diag = bool(diag)
    for name in order:
        S.route_net(name)
    if ripup:
        S.ripup_loop(order, ripup)
    for _ in range(polish):
        S.polish(order, polish_via)
    return S.result(order)
