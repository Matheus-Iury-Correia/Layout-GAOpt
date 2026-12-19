"""Ordem de roteamento das redes em um layout FIXO: features por rede, ordens heurísticas e busca.

O roteador é sequencial: a ordem decide quem fica com os corredores livres. Aqui ficam:
- `net_features`: números por rede que dependem só do layout (sem rotear);
- `heuristic_order`: ordens por uma feature (crescente/decrescente) ou por pontuação combinada;
- `search_order`: busca na permutação com orçamento de roteamentos (falha-na-frente com memória,
  inserção/troca guiadas pelas redes que falharam).
"""
from __future__ import annotations

import numpy as np

from engine.model import Board, Placement, all_placements, pad_net_map, pad_rect
from engine.router import RouteResult, route


def net_features(board: Board, pl: dict[str, Placement], cell_mm: float = 0.5) -> dict[str, dict]:
    R = board.rules
    full = all_placements(board, pl)
    nm = pad_net_map(board)
    pads = []   # (net, cx, cy, rect, ref)
    for c in board.components:
        for pd in c.fp.pads:
            r = pad_rect(pd, full[c.ref])
            pads.append((nm.get((c.ref, pd.name)), (r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2, r, c.ref))
    allx = [p[1] for p in pads]
    ally = [p[2] for p in pads]
    cx0, cy0 = np.mean(allx), np.mean(ally)
    feats: dict[str, dict] = {}
    boxes = {}
    for n in board.nets:
        pts = [(p[1], p[2], p[4]) for p in pads if p[0] == n.name]
        if len(pts) < 2:
            feats[n.name] = None
            continue
        xs, ys = np.array([p[0] for p in pts]) / 1e6, np.array([p[1] for p in pts]) / 1e6
        w, h = xs.max() - xs.min(), ys.max() - ys.min()
        refs = sorted({p[2] for p in pts})
        cc = np.array([[full[r].x, full[r].y] for r in refs], float) / 1e6
        md = 0.0
        if len(refs) > 1:
            d = np.abs(cc[:, None, :] - cc[None, :, :]).sum(2)
            md = float(d[np.triu_indices(len(refs), 1)].mean())
        boxes[n.name] = (xs.min(), ys.min(), xs.max(), ys.max())
        # folga mínima entre cada pad da rede e o pad estrangeiro mais próximo (dificuldade de escape)
        gaps = []
        for p in pads:
            if p[0] == n.name:
                g = min((p[3].gap(q[3]) for q in pads if q[0] != n.name), default=1e9)
                gaps.append(g / 1e6)
        feats[n.name] = dict(
            hpwl=float(w + h), pins=len(pts), ncomp=len(refs), area=float(max(w, 0.25) * max(h, 0.25)),
            power=float(n.cls == "power"), plane=float(R.is_plane(n)), mean_dist=md,
            dist_center=float(np.hypot(xs.mean() - cx0 / 1e6, ys.mean() - cy0 / 1e6)),
            min_gap=float(min(gaps)) if gaps else 99.0, mean_gap=float(np.mean(gaps)) if gaps else 99.0,
            aspect=float(max(w, h) / max(min(w, h), 0.25)))
    # congestionamento: soma da densidade (w+h)/(w·h) das OUTRAS redes dentro da caixa desta
    ov = {}
    for a, ba in boxes.items():
        s = 0.0
        k = 0
        for b2, bb in boxes.items():
            if a == b2:
                continue
            ix = min(ba[2], bb[2]) - max(ba[0], bb[0])
            iy = min(ba[3], bb[3]) - max(ba[1], bb[1])
            if ix >= 0 and iy >= 0:
                k += 1
                wb, hb = max(bb[2] - bb[0], 0.25), max(bb[3] - bb[1], 0.25)
                s += (wb + hb) / (wb * hb) * (max(ix, 0.1) * max(iy, 0.1))
        ov[a] = (k, s)
    for a in boxes:
        feats[a]["overlap_n"], feats[a]["overlap_dens"] = ov[a]
    return {k: v for k, v in feats.items() if v is not None}


FEATURES = ["hpwl", "pins", "ncomp", "area", "power", "mean_dist", "dist_center", "min_gap", "mean_gap",
            "aspect", "overlap_n", "overlap_dens"]


def heuristic_order(board: Board, feats: dict[str, dict], kind: str) -> list[str]:
    """kind: '<feature>+' (crescente) | '<feature>-' (decrescente) | 'score' | 'natural'."""
    names = [n.name for n in board.nets]
    if kind == "natural":
        return names
    if kind == "score":     # estilo da literatura: 1/comprimento + pinos + densidade (descendente), pesos normalizados
        def z(f):
            v = np.array([feats[n][f] for n in names if n in feats], float)
            return (v - v.mean()) / (v.std() + 1e-9)
        keys = [n for n in names if n in feats]
        sc = z("pins") + z("overlap_dens") - z("hpwl")
        rank = dict(zip(keys, sc))
        return sorted(names, key=lambda n: -rank.get(n, -1e9))
    f, d = kind[:-1], kind[-1]
    sgn = 1 if d == "+" else -1
    return sorted(names, key=lambda n: sgn * feats[n][f] if n in feats else 1e9)


def search_order(board: Board, pl: dict[str, Placement], start: list[str], budget: int, rng: np.random.Generator, *,
                 max_expand: int = 40_000, ripup: int = 0, method: str = "guided", diag: bool = False) -> tuple[list[str], RouteResult, int]:
    """Busca de ordem com `budget` roteamentos. Devolve (melhor ordem, resultado, roteamentos usados).
    guided: move redes que falharam para a frente (posição sorteada antes da atual), com memória das
    redes difíceis (peso cresce a cada falha); aceita empate. random: melhor de `budget` permutações."""
    def run(o):
        return route(board, pl, o, max_expand=max_expand, ripup=ripup, diag=diag)
    best_o, best = list(start), run(start)
    used = 1
    if best.complete:
        return best_o, best, used
    names = [n.name for n in board.nets]
    hard = {n: 0.0 for n in names}
    cur_o, cur = list(best_o), best
    while used < budget:
        if method == "random":
            o = list(rng.permutation(names))
        else:
            for n in cur.open_nets:
                hard[n] += 1.0
            o = list(cur_o)
            k = int(rng.integers(1, 3))
            fails = list(cur.open_nets) or [o[int(rng.integers(len(o)))]]
            for _ in range(k):
                n = fails[int(rng.integers(len(fails)))]
                i = o.index(n)
                j = int(rng.integers(0, max(i, 1)))
                o.insert(j, o.pop(i))
            if rng.random() < 0.3:      # troca aleatória para escapar de platôs
                a, b = rng.integers(0, len(o), 2)
                o[a], o[b] = o[b], o[a]
        r = run(o)
        used += 1
        if method == "random":
            if r.open_pins < best.open_pins or (r.open_pins == best.open_pins and r.length < best.length):
                best_o, best = o, r
        else:
            if r.open_pins <= cur.open_pins:
                cur_o, cur = o, r
            if r.open_pins < best.open_pins or (r.open_pins == best.open_pins and r.length < best.length):
                best_o, best = o, r
        if best.complete:
            break
    return best_o, best, used
