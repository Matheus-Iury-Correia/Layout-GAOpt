"""R4: limpeza de trilhas e vias depois do roteamento. Só remove ou funde cobre redundante (a geometria
resultante cobre o mesmo que antes onde há conexão), então conectividade e folgas não pioram.

1. funde segmentos colineares da mesma rede/camada/largura que se tocam ou se sobrepõem;
2. poda pontas mortas: trilha cuja extremidade não toca pad, via nem outro segmento da rede;
3. remove vias que não ligam camadas (tocadas por cobre de uma camada só e sem pad passante).
Repete até estabilizar.
"""
from __future__ import annotations

from collections import defaultdict

from engine.model import Board, Placement, all_placements, pad_net_map, pad_rect
from engine.router import Track, Via


def _on_seg(p, t: Track) -> bool:
    (ax, ay), (bx, by) = t.a, t.b
    if not (min(ax, bx) <= p[0] <= max(ax, bx) and min(ay, by) <= p[1] <= max(ay, by)):
        return False
    if ax == bx or ay == by:
        return True
    return (bx - ax) * (p[1] - ay) == (by - ay) * (p[0] - ax)     # diagonal: precisa estar sobre o segmento


def _merge(tracks: list[Track]) -> list[Track]:
    groups: dict = defaultdict(list)
    out: list[Track] = []
    for t in tracks:
        if t.a[1] == t.b[1]:
            groups[(t.net, t.layer, t.width, "h", t.a[1])].append((min(t.a[0], t.b[0]), max(t.a[0], t.b[0])))
        elif t.a[0] == t.b[0]:
            groups[(t.net, t.layer, t.width, "v", t.a[0])].append((min(t.a[1], t.b[1]), max(t.a[1], t.b[1])))
        else:
            out.append(t)
    for (net, layer, w, d, c), segs in groups.items():
        segs.sort()
        cur = list(segs[0])
        merged = []
        for lo, hi in segs[1:]:
            if lo <= cur[1]:
                cur[1] = max(cur[1], hi)
            else:
                merged.append(tuple(cur))
                cur = [lo, hi]
        merged.append(tuple(cur))
        for lo, hi in merged:
            a, b = ((lo, c), (hi, c)) if d == "h" else ((c, lo), (c, hi))
            out.append(Track(net, layer, a, b, w))
    return out


def cleanup(board: Board, pl: dict[str, Placement], tracks: list, vias: list) -> tuple[list, list]:
    R = board.rules
    full = all_placements(board, pl)
    nm = pad_net_map(board)
    pads: dict[str, list] = defaultdict(list)            # rede -> [(Rect, camadas)]
    for c in board.components:
        for pd in c.fp.pads:
            net = nm.get((c.ref, pd.name))
            if net:
                lays = R.layers if pd.thru else ((0,) if full[c.ref].layer == 0 else (3,))
                pads[net].append((pad_rect(pd, full[c.ref]), lays))
    plane = {n.name: R.is_plane(n) for n in board.nets}

    def in_pad(net: str, layer: int, p) -> bool:
        return any(layer in lays and r.x0 <= p[0] <= r.x1 and r.y0 <= p[1] <= r.y1 for r, lays in pads.get(net, ()))

    tracks, vias = list(tracks), list(vias)
    while True:
        n0 = (len(tracks), len(vias), sum(abs(t.a[0] - t.b[0]) + abs(t.a[1] - t.b[1]) for t in tracks))
        tracks = _merge(tracks)
        by_net: dict[str, list[Track]] = defaultdict(list)
        for t in tracks:
            by_net[t.net].append(t)
        # vias que não ligam camadas
        keep_v = []
        for v in vias:
            ts = by_net.get(v.net, [])
            touched = {t.layer for t in ts if _on_seg(v.at, t)}
            thru = any(in_pad(v.net, L, v.at) for L in R.layers if L not in (0, 3)) or \
                len({L for L in R.layers if in_pad(v.net, L, v.at)}) > 1
            if plane.get(v.net) and (touched or in_pad(v.net, 0, v.at) or in_pad(v.net, 3, v.at)):
                keep_v.append(v)                      # via ao plano: precisa tocar cobre/pad da rede
            elif not plane.get(v.net) and (len(touched) + (1 if any(in_pad(v.net, L, v.at) for L in R.layers) else 0) >= 2 or thru):
                keep_v.append(v)
        vias = keep_v
        vat = defaultdict(set)
        for v in vias:
            vat[v.net].add(v.at)
        # pontas mortas
        keep_t = []
        for t in tracks:
            others = [u for u in by_net[t.net] if u is not t and u.layer == t.layer]

            def alive(e):
                return (in_pad(t.net, t.layer, e) or e in vat[t.net] or any(_on_seg(e, u) for u in others))
            if alive(t.a) and alive(t.b):
                keep_t.append(t)
            # senão: ponta solta (não liga nada em uma das extremidades), descarta
        tracks = keep_t
        n1 = (len(tracks), len(vias), sum(abs(t.a[0] - t.b[0]) + abs(t.a[1] - t.b[1]) for t in tracks))
        if n1 == n0:
            return tracks, vias


def refine(board: Board, pl: dict[str, Placement], order: list[str], *, ripup: int = 40, via_mult: float = 3.0,
           passes: int = 2, max_expand: int = 40_000, diag: bool = False):
    """Refino final (R4) de uma solução do arquivo: reroteia com rip-up, polimento com custo de via maior
    (aceito só por dominância de Pareto em comprimento e vias) e limpeza geométrica. Não altera posições.
    Devolve (RouteResult, tracks, vias) ou None se o resultado ficar incompleto."""
    from engine.router import route
    r = route(board, pl, order, max_expand=max_expand, ripup=ripup, polish=passes, polish_via=via_mult, diag=diag)
    if not r.complete:
        return None
    tr, vi = cleanup(board, pl, r.tracks, r.vias)
    return r, tr, vi
