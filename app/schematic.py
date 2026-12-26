"""Esquemático conectado (geometria): posiciona símbolos, liga pinos com fios ortogonais e usa rótulos/portas onde fio não cabe.

Só visualização: não altera cenário, netlist nem otimizador. Determinístico (ordenação por nome, sem aleatoriedade).
Unidade: 1 u = 10 mil (grade do esquemático = 10 u, ver docs/ESQUEMATICO.md e P-13). Coordenadas inteiras, y para baixo.

Garantia central (testada): `connectivity(geometria)` reconstrói, só a partir do desenho (fios, junções, rótulos e portas),
exatamente as ligações da netlist de entrada. Por isso o gerador nunca deixa um fio tocar outra rede: só há cruzamento
perpendicular em pontos internos dos dois fios (sem junção = sem ligação)."""
from __future__ import annotations

import re

from app import symbols as SYM
from app.magic import twin_groups
from engine.model import Board

STUB = 20            # comprimento do cotoco de fio que sai de cada pino (u)
GX, GY = 100, 60     # espaço entre colunas e entre linhas (u)
SNAP = 10
DIRS = {"left": (-1, 0), "right": (1, 0), "top": (0, -1), "bottom": (0, 1)}
MAX_DIRECT = 5       # redes com mais pinos que isso usam rótulo em vez de fio
STRIP_W = 900        # largura da faixa das peças sem ligação de sinal
WRAP_W = 2000        # largura máxima de uma linha de blocos (blocos conexos lado a lado, como a tela é larga)
_GND = re.compile(r"^((A|P|D|S)?GND\w*|VSS\w*|0V)$", re.I)
_SUPPLY = re.compile(r"^(V(CC|DD|BUS|BAT|IN|S|PWR|REG)\w*|\+?\d+V\d*\w*)$", re.I)
_SEED_NET = re.compile(r"^(IN|PWM|EN|CLK|SIG|CTRL|HIN|LIN|SDA|SCL)\w*$", re.I)


def _snap(v: int) -> int:
    return int(round(v / SNAP)) * SNAP


# ---------------------------------------------------------------- entrada
def _prepare(board: Board, edits: dict | None) -> Board:
    from app.netlist import apply_netlist
    from engine.model import Placement
    if edits:
        # as posições não importam ao esquemático; travar/posicionar só exigem que cada peça tenha alguma posição inicial
        dummy = {c.ref: Placement(board.region.x0, board.region.y0, 0, 0) for c in board.components}
        board = apply_netlist(board, dummy, edits)[0]
    return board


def _port_kind(net) -> str | None:
    """'gnd' | 'vcc' para redes desenhadas como porta de alimentação; None = rede de sinal."""
    if net.plane or _GND.match(net.name):
        return "gnd"
    if _SUPPLY.match(net.name):
        return "vcc"
    return None


# ---------------------------------------------------------------- geometria de colisão
def _norm(a: tuple[int, int], b: tuple[int, int]) -> tuple[int, int, int, int]:
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))


def _seg_hits_rect(s: tuple[int, int, int, int], r: tuple[int, int, int, int], closed: bool) -> bool:
    x0, y0, x1, y1 = s
    rx0, ry0, rx1, ry1 = r
    if closed:
        return x0 <= rx1 and x1 >= rx0 and y0 <= ry1 and y1 >= ry0
    return x0 < rx1 and x1 > rx0 and y0 < ry1 and y1 > ry0


def _conflict(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    """Segmentos de redes diferentes: só é permitido o cruzamento perpendicular em ponto interno aos dois."""
    ah, bh = a[1] == a[3], b[1] == b[3]
    if ah == bh:
        if ah:
            return a[1] == b[1] and a[0] <= b[2] and b[0] <= a[2]
        return a[0] == b[0] and a[1] <= b[3] and b[1] <= a[3]
    h, v = (a, b) if ah else (b, a)
    px, py = v[0], h[1]
    if not (h[0] <= px <= h[2] and v[1] <= py <= v[3]):
        return False
    return not (h[0] < px < h[2] and v[1] < py < v[3])


class _Canvas:
    def __init__(self) -> None:
        self.rects: list[tuple[str, tuple[int, int, int, int]]] = []
        self.segs: list[tuple[str, tuple[int, int, int, int]]] = []

    def free_path(self, net: str, pts: list[tuple[int, int]], own: str | None = None) -> bool:
        for a, b in zip(pts, pts[1:]):
            if a == b:
                continue
            s = _norm(a, b)
            for ref, r in self.rects:
                if _seg_hits_rect(s, r, closed=ref != own):
                    return False
            for n, t in self.segs:
                if n != net and _conflict(s, t):
                    return False
        return True

    def add(self, net: str, pts: list[tuple[int, int]]) -> None:
        for a, b in zip(pts, pts[1:]):
            if a != b:
                self.segs.append((net, _norm(a, b)))


# ---------------------------------------------------------------- posicionamento
def _geom(board: Board, symbols: dict, c) -> dict:
    pads = [p.name for p in c.fp.pads]
    kind = symbols.get(c.ref)
    if kind not in SYM.SYMBOLS:
        kind = SYM.default_symbol(c.ref, c.fp.name, pads)
    g = SYM.geometry(kind, pads)
    if g is None:                      # pads que não casam com o símbolo escolhido: cai na caixa de CI
        kind, g = "ic", SYM.geometry("ic", pads)
    return {**g, "kind": kind}


def _ranks(refs: list[str], adj: dict[str, set[str]], seeds: set[str]) -> dict[str, int]:
    """Profundidade (varredura em largura) a partir das entradas, por componente conexo; ordem estável."""
    rank: dict[str, int] = {}
    for start in sorted(refs):
        if start in rank:
            continue
        comp, stack = [], [start]
        seen = {start}
        while stack:
            r = stack.pop()
            comp.append(r)
            for n in adj[r]:
                if n not in seen:
                    seen.add(n)
                    stack.append(n)
        roots = sorted(r for r in comp if r in seeds) or [min(comp, key=lambda r: (-len(adj[r]), r))]
        frontier = list(roots)
        for r in roots:
            rank[r] = 0
        while frontier:
            nxt = []
            for r in frontier:
                for n in sorted(adj[r]):
                    if n not in rank:
                        rank[n] = rank[r] + 1
                        nxt.append(n)
            frontier = nxt
    return rank


def _order_columns(cols: dict[int, list[str]], adj: dict[str, set[str]], twins: dict[str, list[str]]) -> dict[int, list[str]]:
    lane = {}
    for r, t in twins.items():
        lane[r] = sorted([r, *t]).index(r)
    pos: dict[str, int] = {}
    out: dict[int, list[str]] = {}
    for k in sorted(cols):
        def bary(r: str) -> float:
            ps = [pos[n] for n in adj[r] if n in pos]
            return sum(ps) / len(ps) if ps else 1e9
        items = sorted(cols[k], key=lambda r: (bary(r), lane.get(r, 0), r))
        final: list[str] = []
        for r in items:
            if r in final:
                continue
            final.append(r)
            for t in sorted(twins.get(r, []), key=lambda x: lane.get(x, 0)):
                if t in items and t not in final:
                    final.append(t)
        out[k] = final
        for i, r in enumerate(final):
            pos[r] = i
    return out


def _place(board: Board, geoms: dict[str, dict]) -> dict[str, tuple[int, int]]:
    """Origem (x, y) de cada componente. Colunas por profundidade de sinal; peças sem sinal numa faixa embaixo."""
    refs = sorted(geoms)
    portnames = {n.name for n in board.nets if _port_kind(n)}
    adj: dict[str, set[str]] = {r: set() for r in refs}
    seed_refs: set[str] = {r for r in refs if r[:1].upper() in "JP"}
    for n in board.nets:
        if n.name in portnames or len(n.pins) > MAX_DIRECT + 1:
            continue
        rs = sorted({r for r, _ in n.pins})
        if _SEED_NET.match(n.name):
            seed_refs.update(rs)
        for a in rs:
            adj[a].update(b for b in rs if b != a)
    connected = [r for r in refs if adj[r]]
    loose = [r for r in refs if not adj[r]]
    twins = twin_groups(board)
    rank = _ranks(connected, adj, seed_refs)
    # blocos = componentes conexos, empilhados verticalmente
    blocks: list[list[str]] = []
    done: set[str] = set()
    for r in connected:
        if r in done:
            continue
        comp, stack = [], [r]
        done.add(r)
        while stack:
            x = stack.pop()
            comp.append(x)
            for n in adj[x]:
                if n not in done:
                    done.add(n)
                    stack.append(n)
        blocks.append(sorted(comp))
    place: dict[str, tuple[int, int]] = {}
    y0 = bx = rowh = 0                                 # blocos lado a lado; quebra de linha em WRAP_W
    for blk in blocks:
        cols: dict[int, list[str]] = {}
        for r in blk:
            cols.setdefault(rank[r], []).append(r)
        cols = _order_columns(cols, adj, {r: [t for t in twins.get(r, []) if t in blk] for r in blk})
        heights = {k: sum(geoms[r]["h"] for r in rs) + GY * (len(rs) - 1) for k, rs in cols.items()}
        H = max(heights.values())
        width = sum(max(geoms[r]["w"] for r in rs) + GX for rs in cols.values())
        if bx and bx + width > WRAP_W:
            bx, y0, rowh = 0, y0 + rowh + GY * 2, 0
        x = bx
        for k in sorted(cols):
            wmax = max(geoms[r]["w"] for r in cols[k])
            y = y0 + _snap((H - heights[k]) // 2)
            for r in cols[k]:
                place[r] = (_snap(x), _snap(y))
                y += geoms[r]["h"] + GY
            x += wmax + GX
        bx += width + GX
        rowh = max(rowh, H)
    y0 += rowh + GY * 2 if blocks else 0
    x = y = rowh = 0
    for r in loose:                                   # faixa de peças só com alimentação (desacoplamento etc.)
        w, h = geoms[r]["w"], geoms[r]["h"]
        if x and x + w > STRIP_W:
            x, y, rowh = 0, y + rowh + GY, 0
        place[r] = (_snap(x), _snap(y0 + y))
        x += w + GX // 2
        rowh = max(rowh, h)
    return place


# ---------------------------------------------------------------- ligação
def _stub_end(pin: dict) -> tuple[tuple[int, int], tuple[int, int]]:
    d = DIRS[pin["side"]]
    return (pin["x"] + d[0] * STUB, pin["y"] + d[1] * STUB), d


def _dir_name(d: tuple[int, int]) -> str:
    return {(-1, 0): "left", (1, 0): "right", (0, -1): "up", (0, 1): "down"}[d]


def _candidates_2(a: tuple[int, int], b: tuple[int, int]) -> list[list[tuple[int, int]]]:
    out: list[list[tuple[int, int]]] = []
    if a[0] == b[0] or a[1] == b[1]:
        out.append([a, b])
    out.append([a, (b[0], a[1]), b])
    out.append([a, (a[0], b[1]), b])
    offs = [0]
    for k in range(1, 7):
        offs += [SNAP * k, -SNAP * k]
    mx, my = _snap((a[0] + b[0]) // 2), _snap((a[1] + b[1]) // 2)
    for o in offs:
        out.append([a, (mx + o, a[1]), (mx + o, b[1]), b])
        out.append([a, (a[0], my + o), (b[0], my + o), b])
    clean = []
    for p in out:
        q = [p[0]] + [pt for i, pt in enumerate(p[1:], 1) if pt != p[i - 1]]
        clean.append(q)
    return clean


def _no_backtrack(pts: list[tuple[int, int]], ends: list[tuple[tuple[int, int], tuple[int, int]]]) -> bool:
    """O primeiro e o último trecho não podem voltar sobre o cotoco do pino (direção oposta à de saída)."""
    if len(pts) < 2:
        return True
    (_, d0), (_, d1) = ends[0], ends[1]
    f = (pts[1][0] - pts[0][0], pts[1][1] - pts[0][1])
    l = (pts[-2][0] - pts[-1][0], pts[-2][1] - pts[-1][1])   # noqa: E741
    dot = lambda u, v: u[0] * v[0] + u[1] * v[1]             # noqa: E731
    return dot(f, d0) >= 0 and dot(l, d1) >= 0


def generate(board: Board, netlist_edits: dict | None = None, symbols: dict | None = None, options: dict | None = None) -> dict:
    """Geometria do esquemático da placa `board` (já com a edição `netlist_edits` aplicada aqui, se houver).
    `symbols` {ref: tipo} sobrescreve o símbolo padrão; `options`: {"max_direct": int} (pinos por rede com fio direto)."""
    opt = {"max_direct": MAX_DIRECT, **(options or {})}
    if symbols is None and netlist_edits:
        symbols = netlist_edits.get("symbols")
    symbols = symbols or {}
    board = _prepare(board, netlist_edits)
    comps = sorted(board.components, key=lambda c: c.ref)
    geoms = {c.ref: _geom(board, symbols, c) for c in comps}
    place = _place(board, geoms)
    cv = _Canvas()
    syms, pin_abs = [], {}
    for c in comps:
        g, (ox, oy) = geoms[c.ref], place[c.ref]
        pins = [{"role": p["role"], "pad": p["pad"], "x": ox + p["x"], "y": oy + p["y"], "side": p["side"]} for p in g["pins"]]
        for p in pins:
            pin_abs[(c.ref, p["pad"])] = p
        syms.append({"ref": c.ref, "kind": g["kind"], "x": ox, "y": oy, "rot": 0, "mirror": False, "w": g["w"], "h": g["h"], "pins": pins,
                     "fp": c.fp.name, "prims": g["prims"], "ref_anchor": g["ref_anchor"], "val_anchor": g["val_anchor"]})
        cv.rects.append((c.ref, (ox, oy, ox + g["w"], oy + g["h"])))
    wires: list[dict] = []
    labels: list[dict] = []
    juncs: list[dict] = []
    stubs: dict[tuple[str, str], tuple] = {}
    nets = sorted(board.nets, key=lambda n: n.name)
    for n in nets:                                   # cotocos de todos os pinos primeiro: reservam o espaço dos pinos
        for ref, pad in sorted(n.pins):
            p = pin_abs.get((ref, pad))
            if p is None:
                continue
            e, d = _stub_end(p)
            if not cv.free_path(n.name, [(p["x"], p["y"]), e], own=ref):
                e, d = (p["x"], p["y"]), (0, 0)       # sem espaço: o pino fica sem cotoco (rótulo sobre o pino)
            stubs[(ref, pad)] = (e, d)
            if e != (p["x"], p["y"]):
                cv.add(n.name, [(p["x"], p["y"]), e])
                wires.append({"net": n.name, "pts": [[p["x"], p["y"]], list(e)]})
    for n in nets:
        ends = [(stubs[k][0], stubs[k][1]) for k in sorted(n.pins) if k in stubs]
        if not ends:
            continue
        pk = _port_kind(n)
        if pk:                                       # porta de alimentação em cada pino (sem fios longos)
            for e, d in ends:
                dy = 1 if pk == "gnd" else -1
                tip = e
                if d[0] != 0:                        # pino lateral: sobe (VCC) ou desce (GND) antes da porta
                    cand = [e, (e[0], e[1] + dy * STUB)]
                    if cv.free_path(n.name, cand):
                        cv.add(n.name, cand)
                        wires.append({"net": n.name, "pts": [list(q) for q in cand]})
                        tip = cand[1]
                labels.append({"net": n.name, "x": tip[0], "y": tip[1], "kind": "power", "symbol": "power_gnd" if pk == "gnd" else "power_vcc",
                               "dir": "down" if pk == "gnd" else "up"})
            continue
        routed = False
        if 2 <= len(ends) <= opt["max_direct"]:
            routed = _route(cv, n.name, ends, wires, juncs)
        if not routed:
            for e, d in ends:
                labels.append({"net": n.name, "x": e[0], "y": e[1], "kind": "net", "symbol": "netlabel", "dir": _dir_name(d) if d != (0, 0) else "right"})
    return {"unit": "10mil", "grid": 10, "stub": STUB, "twins": twin_groups(board), "symbols": syms, "wires": wires, "junctions": juncs, "labels": labels,
            "bounds": _bounds(syms, wires, labels),
            "stats": {"nets": len(nets), "direct": len({w["net"] for w in wires if len(w["pts"]) > 2 or _long(w)}),
                      "labels": len(labels)}}


def _long(w: dict) -> bool:
    (a, b) = w["pts"][0], w["pts"][-1]
    return abs(a[0] - b[0]) + abs(a[1] - b[1]) > STUB


def _route(cv: _Canvas, net: str, ends: list, wires: list, juncs: list) -> bool:
    if len(ends) == 2:
        (a, da), (b, db) = ends
        for pts in _candidates_2(a, b):
            if _no_backtrack(pts, [(a, da), (b, db)]) and cv.free_path(net, pts):
                cv.add(net, pts)
                wires.append({"net": net, "pts": [list(p) for p in pts]})
                return True
        return False
    ys = [e[1] for e, _ in ends]
    xs = sorted(e[0] for e, _ in ends)
    med = _snap(xs[len(xs) // 2])
    offs = [0]
    for k in range(1, 9):
        offs += [SNAP * k, -SNAP * k]
    for o in offs:
        xt = med + o
        ymin, ymax = min(ys), max(ys)
        paths = []
        okay = True
        for e, d in ends:
            if e[0] == xt:
                continue
            if (xt - e[0]) * d[0] < 0:               # voltaria sobre o cotoco
                okay = False
                break
            paths.append([e, (xt, e[1])])
        if not okay or ymin == ymax:
            continue
        trunk = [(xt, ymin), (xt, ymax)]
        if all(cv.free_path(net, p) for p in paths) and cv.free_path(net, trunk):
            for p in paths + [trunk]:
                cv.add(net, p)
                wires.append({"net": net, "pts": [list(q) for q in p]})
            for e, _ in ends:
                if ymin < e[1] < ymax:
                    juncs.append({"net": net, "x": xt, "y": e[1]})
            return True
    return False


def _bounds(syms: list, wires: list, labels: list) -> list[int]:
    xs, ys = [], []
    for s in syms:
        xs += [s["x"], s["x"] + s["w"]]
        ys += [s["y"], s["y"] + s["h"]]
    for w in wires:
        for x, y in w["pts"]:
            xs.append(x)
            ys.append(y)
    for lb in labels:
        xs.append(lb["x"])
        ys.append(lb["y"])
    if not xs:
        return [0, 0, 0, 0]
    return [min(xs) - 40, min(ys) - 40, max(xs) + 40, max(ys) + 40]


# ---------------------------------------------------------------- verificação independente
def connectivity(geo: dict) -> list[dict]:
    """Reconstrói as redes SÓ do desenho. Regras do Altium: fios se ligam por vértices coincidentes ou por junção; cruzar sem
    junção não liga; rótulos/portas de mesmo nome ligam. Devolve [{pins: frozenset((ref, pad)), names: set}] (só grupos com pino)."""
    parent: dict = {}

    def find(a):
        parent.setdefault(a, a)
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        parent[find(a)] = find(b)

    segs = []
    for w in geo["wires"]:
        pts = [tuple(p) for p in w["pts"]]
        for a, b in zip(pts, pts[1:]):
            union(("p", *a), ("p", *b))
            segs.append((a, b, w["net"]))
        find(("p", *pts[0]))
    for j in geo["junctions"]:
        P = (j["x"], j["y"])
        for a, b, _ in segs:
            x0, y0, x1, y1 = _norm(a, b)
            if x0 <= P[0] <= x1 and y0 <= P[1] <= y1:
                union(("p", *P), ("p", *a))
    for lb in geo["labels"]:
        union(("p", lb["x"], lb["y"]), ("n", lb["net"]))
    names: dict = {}
    for w in geo["wires"]:
        names.setdefault(find(("p", *w["pts"][0])), set()).add(w["net"])
    groups: dict = {}
    for s in geo["symbols"]:
        for p in s["pins"]:
            groups.setdefault(find(("p", p["x"], p["y"])), set()).add((s["ref"], p["pad"]))
    out = []
    labs: dict = {}
    for lb in geo["labels"]:
        labs.setdefault(find(("p", lb["x"], lb["y"])), set()).add(lb["net"])
    for root, pins in groups.items():
        nm = set(labs.get(root, set())) | set(names.get(root, set()))
        out.append({"pins": frozenset(pins), "names": nm})
    return out
