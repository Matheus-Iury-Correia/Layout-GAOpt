"""NSGA-II próprio + técnicas de exploração (ADR-004).

Objetivos (minimizar): área da placa (mm²), comprimento de trilha (mm), nº de vias.
Roteamento incompleto:
  * mode="deb"        : feasível-primeiro (violação = pinos abertos), como na prova de conceito;
  * mode="penalized"  : indivíduo parcialmente roteado recebe objetivos PENALIZADOS
                        (área·(1+α·aberto), comprimento + β·estimativa do que faltou) e compete no
                        Pareto — indica onde fica o contorno da solução sem exigir rota completa.
Resgate (rescue): para poucos indivíduos escolhidos por eficiência = completude / área relativa, afasta
os componentes aos poucos (placa cresce) e reroteia até achar solução factível.
Diversidade: ilhas com parâmetros distintos + migração, reinício parcial por estagnação, mutação adaptativa.
Toda aleatoriedade vem de numpy.random.Generator passado por argumento.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field, replace

import numpy as np

from engine.drc import check
from engine.model import (Board, Layout, Placement, Rect, all_placements, courtyard, netlist_hash, pad_net_map, pad_rect, slot_rects,
                          pads_bbox)
from engine.ordering import heuristic_order, net_features, search_order
from engine.router import RouteResult, route

SNAP = 125_000


@dataclass(frozen=True)
class GAConfig:
    pop: int = 24
    max_evals: int = 600
    mode: str = "deb"             # "deb" | "penalized"
    alpha: float = 1.0            # penalidade de área por fração de pinos abertos
    beta: float = 2.0             # multiplicador do comprimento estimado não roteado
    rescue_k: int = 0             # indivíduos resgatados por geração (por ilha)
    rescue_steps: int = 5
    rescue_growth: float = 0.07
    rescue_cap: float = 0.35      # só resgata se fração aberta <= cap
    islands: int = 1
    migrate_every: int = 5
    stagnation: int = 0           # 0 desliga o reinício por estagnação
    restart_frac: float = 0.4
    adaptive_sigma: bool = False
    p_attract: float = 0.3
    p_compact: float = 0.2
    sigma_mm: float = 2.0
    oversample: int = 2
    prescreen: str = "area_hpwl"   # "area_hpwl" | "rudy" (3º objetivo: congestionamento estimado, sem rotear)
    max_expand: int = 40_000
    ripup: int = 0                # tentativas de rip-up/negociação por roteamento (0 = guloso puro); só age se houver falha
    prefdir: tuple = ()           # direção preferida por camada de grade, ex.: ("H","V","H"); () = sem preferência
    diag: bool = False            # permite trilhas a 45° (além de 90°); grade e regras inalteradas
    wrong: int = 0                # custo extra do passo contra a direção preferida
    order_k: int = 0              # indivíduos/geração/ilha com falhas que recebem busca de ORDEM das redes (layout fixo)
    order_budget: int = 8         # roteamentos por indivíduo na busca de ordem (contam no orçamento)
    order_seeds: float = 0.0      # fração das sementes cuja ordem de redes vem de uma heurística (dificuldade primeiro)
    random_search: bool = False   # baseline: filhos = sementes novas + compactação (sem cruzamento nem mutação)
    max_seconds: float = 3600.0   # PARADA FORÇADA: encerra a execução (com o que já tem) após este tempo de relógio
    polish: int = 0               # passadas de polimento (refaz cada rede com as demais fixas) em redes completas
    eval_workers: int = 1         # processos para os roteamentos de cada lote (1 = sequencial)
    analytic_frac: float = 0.0    # fração das sementes "mixed" vinda do posicionamento quadrático
    seed_mode: str = "random"    # "random" | "mixed" (aleatório + força + prateleiras + perturbação)
    compact_frac: float = 0.0     # fração de filhos que passam por compactação local (gravidade em direção ao centro)
    qd_frac: float = 0.0          # fração de pais sorteados do arquivo de nichos (qualidade-diversidade)
    seed: int = 0

    @classmethod
    def recommended(cls, **over) -> "GAConfig":
        """Configuração adotada (variante K da ablação: ilhas + compactação + rip-up 40). Ver memory/DECISOES.md E-11/E-12."""
        base = dict(mode="penalized", islands=3, stagnation=4, adaptive_sigma=True, seed_mode="mixed",
                    compact_frac=0.7, ripup=40)
        base.update(over)
        return cls(**base)


@dataclass
class Ind:
    pos: np.ndarray               # (n,2) nm
    rot: np.ndarray               # (n,) 0..3
    key: np.ndarray               # (m,) prioridade das redes
    ev: "Eval | None" = None


@dataclass
class Eval:
    area: float
    length: float
    vias: int
    open_pins: int
    total_pins: int
    f: np.ndarray                 # objetivos usados na seleção
    route: RouteResult
    placements: dict
    conflicts: int = 0

    @property
    def feasible(self) -> bool:
        return self.open_pins == 0 and self.conflicts == 0


_W: dict = {}


def _init_worker(board: Board) -> None:
    _W["b"] = board


def _route_job(a):
    pl, order, max_expand, retries, ripup, polish, prefdir, wrong, diag = a
    return route(_W["b"], pl, order, max_expand=max_expand, retries=retries, ripup=ripup, polish=polish,
                 prefdir=prefdir, wrong=wrong, diag=diag)


class Problem:
    def __init__(self, board: Board):
        self.b = board
        self.analytic_frac = 0.0
        self.order_seed_frac = 0.0
        self.mov = list(board.movable)
        self.n = len(self.mov)
        self.netnames = [n.name for n in board.nets]
        self.nm = pad_net_map(board)
        self.netcls = {n.name: n.cls for n in board.nets}
        self.partners: dict[str, set[str]] = {r: set() for r in self.mov}
        for n in board.nets:
            refs = {r for r, _ in n.pins}
            for r in refs & set(self.mov):
                self.partners[r] |= refs - {r}
        self.partners = {r: sorted(v) for r, v in self.partners.items()}   # ordem estável entre processos
        fixed_pl = {c.ref: c.fixed for c in board.components if c.fixed is not None}
        self.fixed_cy = [courtyard(board, board.comp(r), p) for r, p in fixed_pl.items()]
        self.gapm = self._gap_matrix(fixed_pl)
        self.floor = sum(courtyard(board, board.comp(r), Placement(0, 0, 0)).area for r in self.mov) / 1e12 \
            + sum(c.area for c in self.fixed_cy) / 1e12
        offs = [(dx, dy) for dx in range(-48, 49) for dy in range(-48, 49)]
        offs.sort(key=lambda t: (t[0] ** 2 + t[1] ** 2, t))
        self.offsets = np.array(offs[1:], dtype=np.int64) * SNAP
        self.cyo = []   # courtyard relativo à posição, por peça e rotação: (dx0, dy0, dx1, dy1)
        for r in self.mov:
            c = board.comp(r)
            row = []
            for rot in range(4):
                q = courtyard(board, c, Placement(0, 0, rot * 90))
                row.append((q.x0, q.y0, q.x1, q.y1))
            self.cyo.append(row)
        # cortes (slots): relativos por peça e rotação; os das peças fixas são absolutos. Sem corte nada muda.
        self.has_slots = any(c.fp.slots for c in board.components)
        self.slo = [[[(q.x0, q.y0, q.x1, q.y1) for q in slot_rects(board.comp(r), Placement(0, 0, rot * 90))]
                     for rot in range(4)] for r in self.mov]
        self.fixed_sl = [(q.x0, q.y0, q.x1, q.y1) for r, p in fixed_pl.items() for q in slot_rects(board.comp(r), p)]
        self.cache: dict[bytes, Eval] = {}
        self.evals = 0
        self.pool = None

    def _gap_matrix(self, fixed_pl) -> np.ndarray:
        """Folga mínima exigida entre courtyards de cada par (móvel k × [fixas..., móveis...]): o maior entre
        `component_gap` e (clearance exigida entre os pads dos dois, classes diferentes) − 2·margem do courtyard.
        Com as regras padrão isto é exatamente `component_gap` (comportamento anterior)."""
        b, R = self.b, self.b.rules
        refs = list(fixed_pl) + self.mov
        cl = []
        for r in refs:
            cs = set()
            for pd in b.comp(r).fp.pads:
                net = self.nm.get((r, pd.name))
                cs.add((net, self.netcls.get(net, R.default_class)))
            cl.append(cs)
        F = len(fixed_pl)
        G = np.full((self.n, len(refs)), R.component_gap, dtype=np.int64)
        for k in range(self.n):
            for j in range(len(refs)):
                if j == F + k:
                    continue
                need = max((R.clearance(ca, cb) for na, ca in cl[F + k] for nb, cb in cl[j] if na is None or na != nb), default=0)
                G[k, j] = max(R.component_gap, need - 2 * R.courtyard_margin)
        return G

    # ---- representação
    def placements(self, ind: Ind) -> dict[str, Placement]:
        return {r: Placement(int(ind.pos[k, 0]), int(ind.pos[k, 1]), int(ind.rot[k]) * 90) for k, r in enumerate(self.mov)}

    def cy(self, k: int, x: int, y: int, rot: int) -> Rect:
        o = self.cyo[k][rot]
        return Rect(x + o[0], y + o[1], x + o[2], y + o[3])

    def _free(self, k: int, rot: int, X: np.ndarray, Y: np.ndarray, placed: np.ndarray, cols=None, sl=None) -> np.ndarray:
        """Vetorizado: quais posições candidatas (X,Y) são legais para a peça k (região, keepouts, folga)."""
        o = self.cyo[k][rot]
        x0, y0, x1, y1 = X + o[0], Y + o[1], X + o[2], Y + o[3]
        g, r = (self.b.rules.component_gap if cols is None else self.gapm[k, cols][None, :]), self.b.region
        ok = (x0 >= r.x0) & (y0 >= r.y0) & (x1 <= r.x1) & (y1 <= r.y1)
        for z in self.b.blocked:
            ok &= ~((x0 < z.x1) & (z.x0 < x1) & (y0 < z.y1) & (z.y0 < y1))
        if len(placed):
            hit = ((x0[:, None] - g < placed[None, :, 2]) & (placed[None, :, 0] < x1[:, None] + g)
                   & (y0[:, None] - g < placed[None, :, 3]) & (placed[None, :, 1] < y1[:, None] + g))
            ok &= ~hit.any(1)
        if self.has_slots:
            ok &= self._slots_ok(k, rot, X, Y, placed, sl)
        return ok

    def _slots_ok(self, k: int, rot: int, X, Y, placed: np.ndarray, sl) -> np.ndarray:
        """Cortes: o corte da peça k fica na região e fora dos courtyards das outras; o courtyard de k fica fora dos cortes das outras."""
        o, r = self.cyo[k][rot], self.b.region
        ok = np.ones(len(X), dtype=bool)
        if sl is not None and len(sl):
            x0, y0, x1, y1 = X + o[0], Y + o[1], X + o[2], Y + o[3]
            hit = ((x0[:, None] < sl[None, :, 2]) & (sl[None, :, 0] < x1[:, None])
                   & (y0[:, None] < sl[None, :, 3]) & (sl[None, :, 1] < y1[:, None]))
            ok &= ~hit.any(1)
        for q in self.slo[k][rot]:
            x0, y0, x1, y1 = X + q[0], Y + q[1], X + q[2], Y + q[3]
            ok &= (x0 >= r.x0) & (y0 >= r.y0) & (x1 <= r.x1) & (y1 <= r.y1)
            if len(placed):
                hit = ((x0[:, None] < placed[None, :, 2]) & (placed[None, :, 0] < x1[:, None])
                       & (y0[:, None] < placed[None, :, 3]) & (placed[None, :, 1] < y1[:, None]))
                ok &= ~hit.any(1)
        return ok

    def legalize(self, ind: Ind, rng: np.random.Generator) -> Ind:
        """Repara: região, keepouts e folga entre courtyards (deslocamento mínimo em reticulado)."""
        placed = np.zeros((len(self.fixed_cy) + self.n, 4), dtype=np.int64)
        for i, f in enumerate(self.fixed_cy):
            placed[i] = (f.x0, f.y0, f.x1, f.y1)
        m = len(self.fixed_cy)
        F = m
        cols = list(range(F))
        sls = list(self.fixed_sl)
        for k in rng.permutation(self.n):
            k = int(k)
            x, y = int(ind.pos[k, 0]) // SNAP * SNAP, int(ind.pos[k, 1]) // SNAP * SNAP
            rot = int(ind.rot[k])
            sa = np.array(sls, dtype=np.int64).reshape(-1, 4) if self.has_slots else None
            if not self._free(k, rot, np.array([x]), np.array([y]), placed[:m], cols, sa)[0]:
                ok = self._free(k, rot, x + self.offsets[:, 0], y + self.offsets[:, 1], placed[:m], cols, sa)
                if ok.any():
                    j = int(np.argmax(ok))
                    x, y = x + int(self.offsets[j, 0]), y + int(self.offsets[j, 1])
                else:   # sem vaga perto: varre o reticulado da região por distância crescente (T-067; só age onde antes falhava)
                    far = self._far_slot(k, rot, x, y, placed[:m], cols, sa)
                    if far is not None:
                        x, y = far
            ind.pos[k] = (x, y)
            o = self.cyo[k][rot]
            placed[m] = (x + o[0], y + o[1], x + o[2], y + o[3])
            if self.has_slots:
                sls += [(x + q[0], y + q[1], x + q[2], y + q[3]) for q in self.slo[k][rot]]
            cols.append(F + k)
            m += 1
        ind.ev = None
        return ind

    def _far_slot(self, k: int, rot: int, x: int, y: int, placed: np.ndarray, cols, sl) -> tuple[int, int] | None:
        """Vaga legal mais próxima de (x, y) em todo o reticulado SNAP da região, buscada em blocos por distância crescente."""
        r, o = self.b.region, self.cyo[k][rot]
        xs = np.arange(-(-(r.x0 - o[0]) // SNAP) * SNAP, (r.x1 - o[2]) // SNAP * SNAP + 1, SNAP, dtype=np.int64)
        ys = np.arange(-(-(r.y0 - o[1]) // SNAP) * SNAP, (r.y1 - o[3]) // SNAP * SNAP + 1, SNAP, dtype=np.int64)
        if not len(xs) or not len(ys):
            return None
        X, Y = np.meshgrid(xs, ys)
        X, Y = X.ravel(), Y.ravel()
        order = np.argsort((X - x) ** 2 + (Y - y) ** 2, kind="stable")
        for i in range(0, len(order), 4096):
            sel = order[i:i + 4096]
            ok = self._free(k, rot, X[sel], Y[sel], placed, cols, sl)
            if ok.any():
                j = sel[int(np.argmax(ok))]
                return int(X[j]), int(Y[j])
        return None

    def compact(self, ind: Ind, rng: np.random.Generator, strength: float = 1.0, max_steps: int = 24) -> Ind:
        """Compactação local: cada peça (das mais distantes para as mais próximas do centro) desliza em direção ao
        centroide, passo SNAP, enquanto o trecho percorrido for todo legal. `strength` limita o alcance (sorteado,
        para não colapsar a diversidade). Mantém o indivíduo legal; não reroteia."""
        cen = ind.pos.mean(0)
        rects = np.zeros((len(self.fixed_cy) + self.n, 4), dtype=np.int64)
        for i, f in enumerate(self.fixed_cy):
            rects[i] = (f.x0, f.y0, f.x1, f.y1)
        base = len(self.fixed_cy)
        for k in range(self.n):
            o = self.cyo[k][int(ind.rot[k])]
            rects[base + k] = (ind.pos[k, 0] + o[0], ind.pos[k, 1] + o[1], ind.pos[k, 0] + o[2], ind.pos[k, 1] + o[3])
        steps_max = max(1, int(round(max_steps * strength)))
        order = np.argsort(-np.linalg.norm(ind.pos - cen, axis=1))
        for k in order:
            k = int(k)
            others = np.delete(rects, base + k, axis=0)
            ocols = np.delete(np.arange(base + self.n), base + k)
            for axis in rng.permutation(2):
                d = cen[axis] - ind.pos[k, axis]
                sgn = 0 if abs(d) < SNAP else (1 if d > 0 else -1)
                if not sgn:
                    continue
                n = min(steps_max, int(abs(d) // SNAP))
                t = np.arange(1, n + 1) * SNAP * sgn
                X = ind.pos[k, 0] + (t if axis == 0 else 0 * t)
                Y = ind.pos[k, 1] + (t if axis == 1 else 0 * t)
                sa = None
                if self.has_slots:
                    sa = np.array(list(self.fixed_sl) + [(ind.pos[j, 0] + q[0], ind.pos[j, 1] + q[1], ind.pos[j, 0] + q[2], ind.pos[j, 1] + q[3])
                                                         for j in range(self.n) if j != k for q in self.slo[j][int(ind.rot[j])]],
                                  dtype=np.int64).reshape(-1, 4)
                ok = self._free(k, int(ind.rot[k]), X, Y, others, ocols, sa)
                bad = np.nonzero(~ok)[0]
                go = int(bad[0]) if len(bad) else n          # maior prefixo todo legal
                if go:
                    ind.pos[k, axis] += int(t[go - 1])
                    o = self.cyo[k][int(ind.rot[k])]
                    rects[base + k] = (ind.pos[k, 0] + o[0], ind.pos[k, 1] + o[1], ind.pos[k, 0] + o[2], ind.pos[k, 1] + o[3])
        ind.ev = None
        return ind

    def conflicts(self, ind: Ind) -> int:
        """Pares de courtyards que violam a folga, mais peças fora da região ou em keepout (0 = legal)."""
        b = self.b
        F = len(self.fixed_cy)
        rects = [self.cy(k, int(ind.pos[k, 0]), int(ind.pos[k, 1]), int(ind.rot[k])) for k in range(self.n)]
        n = 0
        for i, r in enumerate(rects):
            if not b.region.contains(r) or any(r.intersects(z) for z in b.blocked):
                n += 1
            n += sum(r.inflate(int(self.gapm[i, j])).intersects(o) for j, o in enumerate(self.fixed_cy))
            n += sum(r.inflate(int(self.gapm[i, F + j])).intersects(o) for j, o in enumerate(rects) if j > i)
        if self.has_slots:
            allsl = [(k, Rect(*q)) for k in range(self.n) for q in self._abs_slots(k, ind)]
            fsl = [Rect(*q) for q in self.fixed_sl]
            for k, q in allsl:
                n += (not b.region.contains(q)) + sum(q.intersects(o) for o in self.fixed_cy)
                n += sum(q.intersects(o) for j, o in enumerate(rects) if j != k)
            for i, r in enumerate(rects):
                n += sum(r.intersects(q) for q in fsl)
        return n

    def _abs_slots(self, k: int, ind: Ind) -> list[tuple]:
        x, y, rot = int(ind.pos[k, 0]), int(ind.pos[k, 1]), int(ind.rot[k])
        return [(x + q[0], y + q[1], x + q[2], y + q[3]) for q in self.slo[k][rot]]

    def random_ind(self, rng: np.random.Generator, spread: float | None = None) -> Ind:
        s = spread if spread is not None else (self.floor * 3.0) ** 0.5 * 1e6 / 2
        cx = (self.b.region.x0 + self.b.region.x1) // 2
        cy = (self.b.region.y0 + self.b.region.y1) // 2
        pos = np.stack([rng.uniform(-s, s, self.n) + cx, rng.uniform(-s, s, self.n) + cy], 1).astype(np.int64)
        return self.legalize(Ind(pos, rng.integers(0, 4, self.n), rng.random(len(self.netnames))), rng)

    def force_ind(self, rng: np.random.Generator, iters: int = 6) -> Ind:
        """Semente dirigida pela netlist: relaxação por molas (cada peça vai ao centroide dos parceiros)."""
        ind = self.random_ind(rng)
        for _ in range(iters):
            tgt = ind.pos.astype(float).copy()
            for k, r in enumerate(self.mov):
                part = [self.mov.index(q) for q in self.partners[r] if q in self.mov]
                if part:
                    tgt[k] = ind.pos[part].mean(0)
            ind.pos = (ind.pos + rng.uniform(0.3, 0.7) * (tgt - ind.pos)).astype(np.int64)
            self.legalize(ind, rng)
        return ind

    def rows_ind(self, rng: np.random.Generator) -> Ind:
        """Semente compacta por prateleiras: vizinhos de netlist ficam adjacentes; razão de aspecto sorteada."""
        gap = self.b.rules.component_gap
        order, seen = [], set()
        start = list(rng.permutation(self.n))
        for s0 in start:
            if int(s0) in seen:
                continue
            queue = [int(s0)]
            seen.add(int(s0))
            while queue:
                k = queue.pop(0)
                order.append(k)
                nb = [self.mov.index(q) for q in self.partners[self.mov[k]] if q in self.mov]
                rng.shuffle(nb)
                for q in nb:
                    if q not in seen:
                        seen.add(q)
                        queue.append(q)
        rot = rng.integers(0, 4, self.n)
        sizes = {k: self.cy(k, 0, 0, int(rot[k])) for k in order}
        total = sum(r.area for r in sizes.values())
        width = (total ** 0.5) * rng.uniform(0.7, 1.8)
        pos = np.zeros((self.n, 2), dtype=np.int64)
        x = y = rowh = 0
        for k in order:
            r = sizes[k]
            if x > 0 and x + r.w > width:
                x, y, rowh = 0, y + rowh + gap, 0
            pos[k] = (x - r.x0, y - r.y0)
            x += r.w + gap
            rowh = max(rowh, r.h)
        pos += np.array([(self.b.region.x0 + self.b.region.x1) // 2, (self.b.region.y0 + self.b.region.y1) // 2]) \
            - (pos.max(0) + pos.min(0)) // 2
        return self.legalize(Ind(pos, rot, rng.random(len(self.netnames))), rng)

    def analytic_ind(self, rng: np.random.Generator, boost: float = 1.0) -> Ind:
        """Semente analítica (posicionamento quadrático, como no estágio global de PA-ICM/RePlAce).
        1) minimiza a soma de pesos × distância² entre peças (modelo de clique 1/(k-1) por rede; peças fixas são
           âncoras; pesos sorteados em torno de 1, redes de potência mais pesadas, planos de GND ~0);
        2) espalha por postos em cada eixo para uma caixa de razão de aspecto e folga sorteadas;
        3) escolhe a rotação de cada peça que minimiza a distância dos seus pads ao centroide dos parceiros;
        4) `legalize` resolve o que sobrar."""
        n, mov, idx = self.n, self.mov, {r: k for k, r in enumerate(self.mov)}
        L = np.zeros((n, n))
        bx, by = np.zeros(n), np.zeros(n)
        fixed = {c.ref: (c.fixed.x, c.fixed.y) for c in self.b.components if c.fixed is not None}
        for net in self.b.nets:
            refs = sorted({r for r, _ in net.pins})
            if len(refs) < 2 or self.b.rules.is_plane(net):
                continue
            w = float(np.exp(rng.normal(0, 0.4))) / (len(refs) - 1)
            if self.netcls.get(net.name) == "power":
                w *= rng.uniform(1.0, 3.0)
            for a in range(len(refs)):
                for c in range(a + 1, len(refs)):
                    ra, rc = refs[a], refs[c]
                    ia, ic = idx.get(ra), idx.get(rc)
                    if ia is not None and ic is not None:
                        L[ia, ia] += w; L[ic, ic] += w; L[ia, ic] -= w; L[ic, ia] -= w
                    elif ia is not None and rc in fixed:
                        L[ia, ia] += w; bx[ia] += w * fixed[rc][0]; by[ia] += w * fixed[rc][1]
                    elif ic is not None and ra in fixed:
                        L[ic, ic] += w; bx[ic] += w * fixed[ra][0]; by[ic] += w * fixed[ra][1]
        cx = (self.b.region.x0 + self.b.region.x1) / 2
        cy = (self.b.region.y0 + self.b.region.y1) / 2
        eps = 1e-3 * (np.trace(L) / n + 1e-9) + 1e-9
        L += eps * np.eye(n)
        bx += eps * cx
        by += eps * cy
        sx, sy = np.linalg.solve(L, bx), np.linalg.solve(L, by)
        # espalhamento por postos: mantém a ordem relativa da solução quadrática
        slack, aspect = rng.uniform(1.5, 2.3) * boost, rng.uniform(0.7, 1.8)
        area = self.floor * 1e12 * slack
        W = (area * aspect) ** 0.5
        Hh = area / W
        lam = rng.uniform(0.6, 1.0)          # mistura entre a solução original reescalada e a espalhada por postos

        def spread_axis(v, span, centre):
            rank = np.argsort(np.argsort(v + rng.normal(0, 1e-3 * (np.ptp(v) + 1), n)))
            uni = (rank + 0.5) / n - 0.5
            raw = (v - v.mean()) / (np.ptp(v) + 1e-9)
            return centre + span * (lam * uni + (1 - lam) * raw)
        pos = np.stack([spread_axis(sx, W, cx), spread_axis(sy, Hh, cy)], 1).astype(np.int64)
        rot = rng.integers(0, 4, n)
        # rotação: aproxima cada pad do centroide dos outros componentes da sua rede
        cen = {r: (float(pos[k, 0]), float(pos[k, 1])) for r, k in idx.items()}
        cen.update({r: (float(x), float(y)) for r, (x, y) in fixed.items()})
        plane_nets = {net.name for net in self.b.nets if self.b.rules.is_plane(net)}
        netcomps = {net.name: sorted({r for r, _ in net.pins}) for net in self.b.nets}
        for k, r in enumerate(mov):
            comp = self.b.comp(r)
            tg = {}
            for pd in comp.fp.pads:
                nn = self.nm.get((r, pd.name))
                if nn and nn not in plane_nets:
                    oth = [cen[q] for q in netcomps[nn] if q != r and q in cen]
                    if oth:
                        tg[pd.name] = (sum(o[0] for o in oth) / len(oth), sum(o[1] for o in oth) / len(oth))
            if not tg:
                continue
            best, bc = [], None
            for ro in range(4):
                plc = Placement(int(pos[k, 0]), int(pos[k, 1]), 90 * ro)
                c = 0.0
                for pd in comp.fp.pads:
                    if pd.name in tg:
                        pr = pad_rect(pd, plc)
                        c += abs((pr.x0 + pr.x1) / 2 - tg[pd.name][0]) + abs((pr.y0 + pr.y1) / 2 - tg[pd.name][1])
                if bc is None or c < bc - 1:
                    best, bc = [ro], c
                elif abs(c - bc) <= 1:
                    best.append(ro)
            rot[k] = int(rng.choice(best))
        return self.legalize(Ind(pos, rot, rng.random(len(self.netnames))), rng)

    def seed_ind(self, rng: np.random.Generator, initial: dict | None) -> Ind:
        for _ in range(4):   # sementes ilegais são refeitas
            ind = self._seed_once(rng, initial)
            if not self.conflicts(ind):
                break
        if self.order_seed_frac > 0 and rng.random() < self.order_seed_frac and not self.conflicts(ind):
            kind = ("min_gap+", "pins-", "power-", "score", "mean_gap+", "hpwl+", "hpwl-")[int(rng.integers(7))]
            o = heuristic_order(self.b, net_features(self.b, self.placements(ind)), kind)
            for _ in range(int(rng.integers(0, 4))):          # pequena perturbação: sementes da mesma heurística diferem
                a, c = rng.integers(0, len(o), 2)
                o[a], o[c] = o[c], o[a]
            pos = {n: k / len(o) for k, n in enumerate(o)}
            ind.key = np.array([pos[n] for n in self.netnames])
        return ind

    def _seed_once(self, rng: np.random.Generator, initial: dict | None) -> Ind:
        u = rng.random()
        af = self.analytic_frac
        if af > 0:
            if u < af:
                for t in range(8):      # folga cresce até o legalize achar lugar para todas as peças
                    ind = self.analytic_ind(rng, 1.0 + 0.2 * t)
                    if not self.conflicts(ind):
                        break
                return ind
            u = (u - af) / (1 - af)          # o resto segue as proporções de "mixed"
        if u < 0.25:
            return self.random_ind(rng)
        if u < 0.50:
            return self.force_ind(rng)
        if u < 0.85 or initial is None:
            return self.rows_ind(rng)
        ind = self.from_placements(initial, rng)
        ind.pos = ind.pos + rng.normal(0, 3e6, ind.pos.shape).astype(np.int64)
        ind.rot = np.where(rng.random(self.n) < 0.3, rng.integers(0, 4, self.n), ind.rot)
        return self.legalize(ind, rng)

    def descriptor(self, ind: Ind) -> tuple[int, int]:
        """Nicho: razão de aspecto da caixa das peças (6 faixas log) × dispersão das peças de potência (3 faixas)."""
        rs = [self.cy(k, int(ind.pos[k, 0]), int(ind.pos[k, 1]), int(ind.rot[k])) for k in range(self.n)]
        w = max(r.x1 for r in rs) - min(r.x0 for r in rs)
        h = max(r.y1 for r in rs) - min(r.y0 for r in rs)
        a = int(np.clip((np.log2(w / max(h, 1)) + 1.5) / 3.0 * 6, 0, 5))
        pw = [k for k, r in enumerate(self.mov) if any(self.nm.get((r, p.name)) and self.netcls.get(self.nm[(r, p.name)]) == "power"
                                                    or False for p in self.b.comp(r).fp.pads)] or list(range(self.n))
        c = ind.pos[pw].astype(float)
        spread = float(np.mean(np.linalg.norm(c - c.mean(0), axis=1))) / max((self.floor ** 0.5) * 1e6, 1)
        return a, int(np.clip(spread / 1.0 * 3, 0, 2))

    def from_placements(self, pl: dict[str, Placement], rng) -> Ind:
        pos = np.array([[pl[r].x, pl[r].y] for r in self.mov], dtype=np.int64)
        rot = np.array([pl[r].rot // 90 for r in self.mov])
        return self.legalize(Ind(pos, rot, rng.random(len(self.netnames))), rng)

    # ---- avaliação
    def _key(self, ind: Ind, cfg: GAConfig, retries: int) -> bytes:
        return (ind.pos.tobytes() + ind.rot.tobytes() + np.argsort(ind.key).astype(np.int16).tobytes()
                + bytes([retries]) + repr((cfg.mode, cfg.alpha, cfg.beta, cfg.max_expand, cfg.ripup, cfg.polish, cfg.prefdir, cfg.wrong) + ((cfg.diag,) if cfg.diag else ())).encode())

    def _illegal_route(self, conf: int) -> RouteResult:
        # layout ilegal (legalize não achou lugar): não roteia, conta como todos os pinos abertos
        pl_ = self.b.rules.is_plane
        tp = sum(len(n.pins) - (0 if pl_(n) else 1) for n in self.b.nets if len(n.pins) >= (1 if pl_(n) else 2))
        res = RouteResult([], [], max(tp, 1), max(tp, 1), [], 0, 0, 0, Rect(0, 0, 1, 1))
        res.unrouted_est = 100 * self.b.rules.grid * tp
        return res

    def evaluate_many(self, inds: list, cfg: GAConfig, retries: int = 0) -> list:
        """Avalia vários indivíduos; os roteamentos ainda não calculados vão em paralelo se houver pool."""
        todo: dict[bytes, tuple] = {}
        for ind in inds:
            key = self._key(ind, cfg, retries)
            hit = self.cache.get(key)
            if hit is not None:
                ind.ev = hit
            elif key not in todo:
                pl = self.placements(ind)
                conf = self.conflicts(ind)
                order = [self.netnames[i] for i in np.argsort(ind.key)]
                todo[key] = (pl, order, conf)
        jobs = [(k, v) for k, v in todo.items() if not v[2]]
        if self.pool is not None and len(jobs) > 1:
            routed = self.pool.map(_route_job, [(v[0], v[1], cfg.max_expand, retries, cfg.ripup, cfg.polish, cfg.prefdir, cfg.wrong, cfg.diag) for _, v in jobs], chunksize=1)
        else:
            routed = [route(self.b, v[0], v[1], max_expand=cfg.max_expand, retries=retries, ripup=cfg.ripup,
                       polish=cfg.polish, prefdir=cfg.prefdir, wrong=cfg.wrong, diag=cfg.diag) for _, v in jobs]
        res_of = {k: r for (k, _), r in zip(jobs, routed)}
        for key, (pl, order, conf) in todo.items():
            res = res_of[key] if not conf else self._illegal_route(conf)
            self.cache[key] = self._finish(pl, res, conf, cfg)
            self.evals += 1
        for ind in inds:
            if ind.ev is None or ind.ev is not self.cache.get(self._key(ind, cfg, retries)):
                ind.ev = self.cache[self._key(ind, cfg, retries)]
        return [i.ev for i in inds]

    def evaluate(self, ind: Ind, cfg: GAConfig, retries: int = 0) -> Eval:
        return self.evaluate_many([ind], cfg, retries)[0]

    def _finish(self, pl: dict, res: RouteResult, conf: int, cfg: GAConfig) -> Eval:
        full = all_placements(self.b, pl)
        box = None
        for c in self.b.components:
            r = pads_bbox(c, full[c.ref])
            box = r if box is None else box.union(r)
        for t in res.tracks:
            hw = t.width // 2
            box = box.union(Rect(min(t.a[0], t.b[0]) - hw, min(t.a[1], t.b[1]) - hw, max(t.a[0], t.b[0]) + hw + 1, max(t.a[1], t.b[1]) + hw + 1))
        for v in res.vias:
            box = box.union(Rect(v.at[0] - v.dia // 2, v.at[1] - v.dia // 2, v.at[0] + v.dia // 2 + 1, v.at[1] + v.dia // 2 + 1))
        box = box.inflate(self.b.rules.edge_clearance)
        area = box.area / 1e12
        length = res.length / 1e6
        vias = len(res.vias)
        fo = res.open_pins / max(res.total_pins, 1) + conf
        if cfg.mode == "penalized":
            f = np.array([area * (1 + cfg.alpha * fo), length + cfg.beta * res.unrouted_est / 1e6, vias], dtype=float)
        else:
            f = np.array([area, length, vias], dtype=float)
        return Eval(area, length, vias, res.open_pins, res.total_pins, f, res, pl, conf)

    def proxy(self, ind: Ind, cong: bool = False) -> tuple:
        """Estimativas baratas (sem rotear): (área, HPWL[, congestionamento RUDY])."""
        pl = all_placements(self.b, self.placements(ind))
        box = None
        for c in self.b.components:
            r = courtyard(self.b, c, pl[c.ref])
            box = r if box is None else box.union(r)
        hp = 0.0
        boxes = []
        for n in self.b.nets:
            pts = [pad_rect(next(p for p in self.b.comp(r).fp.pads if p.name == pn), pl[r]) for r, pn in n.pins]
            if len(pts) > 1:
                xs = [(p.x0 + p.x1) / 2 for p in pts]
                ys = [(p.y0 + p.y1) / 2 for p in pts]
                hp += (max(xs) - min(xs) + max(ys) - min(ys)) / 1e6
                boxes.append((min(xs), min(ys), max(xs), max(ys), n.cls))
        if not cong:
            return box.area / 1e12, hp
        return box.area / 1e12, hp, self.rudy(box, boxes)

    def rudy(self, box: Rect, boxes: list, cell_mm: float = 0.5) -> float:
        """Congestionamento estilo RUDY (Rectangular Uniform wire DensitY): cada rede espalha
        (w+h)/(w·h) de fio por mm² na sua caixa; capacidade da célula = camadas × área / passo da trilha.
        Devolve a soma do excesso quadrático de utilização acima de 50 %, em unidades de célula."""
        c = int(cell_mm * 1e6)
        x0, y0 = box.x0 - c, box.y0 - c
        nx, ny = (box.w + 2 * c) // c + 1, (box.h + 2 * c) // c + 1
        dem = np.zeros((ny, nx))
        r_ = self.b.rules
        for (ax, ay, bx, by, cls) in boxes:
            w, h = max(bx - ax, c / 2) / 1e6, max(by - ay, c / 2) / 1e6
            wire = (r_.rule(cls).width + r_.clearance(cls, cls)) / 1e6      # mm de passo ocupado por fio
            dens = wire * (w + h) / (w * h)                                   # fração de área ocupada
            i0, i1 = int((ax - x0) // c), int((bx - x0) // c) + 1
            j0, j1 = int((ay - y0) // c), int((by - y0) // c) + 1
            dem[j0:j1, i0:i1] += dens
        util = dem / max(len(r_.layers), 1)
        return float((np.maximum(util - 0.5, 0) ** 2).sum())


# ---------------- NSGA-II
def _dominance(F: np.ndarray, viol: np.ndarray) -> np.ndarray:
    le = (F[:, None, :] <= F[None, :, :]).all(2)
    lt = (F[:, None, :] < F[None, :, :]).any(2)
    pareto = le & lt
    va, vb = viol[:, None], viol[None, :]
    return np.where((va == 0) & (vb == 0), pareto, va < vb)   # [i,j]: i domina j


def nds(F: np.ndarray, viol: np.ndarray) -> list[list[int]]:
    D = _dominance(F, viol)
    cnt = D.sum(0)
    fronts, cur = [], [i for i in range(len(F)) if cnt[i] == 0]
    cnt = cnt.copy()
    while cur:
        fronts.append(cur)
        nxt = []
        for i in cur:
            for j in np.nonzero(D[i])[0]:
                cnt[j] -= 1
                if cnt[j] == 0:
                    nxt.append(int(j))
        cur = nxt
    return fronts


def crowding(F: np.ndarray, idx: list[int]) -> np.ndarray:
    d = np.zeros(len(idx))
    if len(idx) <= 2:
        return d + np.inf
    sub = F[idx]
    for m in range(F.shape[1]):
        o = np.argsort(sub[:, m])
        span = sub[o[-1], m] - sub[o[0], m] or 1.0
        d[o[0]] = d[o[-1]] = np.inf
        d[o[1:-1]] += (sub[o[2:], m] - sub[o[:-2], m]) / span
    return d


def select(F: np.ndarray, viol: np.ndarray, k: int) -> list[int]:
    out: list[int] = []
    for fr in nds(F, viol):
        if len(out) + len(fr) <= k:
            out += fr
        else:
            cd = crowding(F, fr)
            out += [fr[i] for i in np.argsort(-cd)[: k - len(out)]]
            break
    return out


def hv2d(points: list[tuple[float, float]], ref: tuple[float, float]) -> float:
    pts = sorted(p for p in points if p[0] < ref[0] and p[1] < ref[1])
    hv, best_y = 0.0, ref[1]
    for x, y in pts:
        if y < best_y:
            hv += (ref[0] - x) * (best_y - y)
            best_y = y
    return hv


# ---------------- operadores
def crossover(p: Problem, a: Ind, b: Ind, rng) -> Ind:
    m = rng.random(p.n) < 0.5
    pos = np.where(m[:, None], a.pos, b.pos)
    rot = np.where(m, a.rot, b.rot)
    w = rng.random()
    return Ind(pos.copy(), rot.copy(), w * a.key + (1 - w) * b.key)


def mutate(p: Problem, c: Ind, rng, sigma_mm: float, cfg: GAConfig) -> Ind:
    pm = max(1.5 / max(p.n, 1), 0.1)
    for k in range(p.n):
        if rng.random() < pm:
            c.pos[k] += (rng.normal(0, sigma_mm * 1e6, 2)).astype(np.int64)
        if rng.random() < pm * 0.5:
            c.rot[k] = rng.integers(0, 4)
    if p.n > 1 and rng.random() < 0.2:
        i, j = rng.choice(p.n, 2, replace=False)
        c.pos[[i, j]] = c.pos[[j, i]]
    if rng.random() < 0.3:
        c.key[rng.integers(0, len(c.key))] = rng.random()
    if rng.random() < cfg.p_attract:  # atrai um componente para o centroide dos parceiros de rede
        k = int(rng.integers(0, p.n))
        part = [p.mov.index(r) for r in p.partners[p.mov[k]] if r in p.mov]
        if part:
            tgt = c.pos[part].mean(0)
            c.pos[k] = (c.pos[k] + rng.uniform(0.3, 0.9) * (tgt - c.pos[k])).astype(np.int64)
    if rng.random() < cfg.p_compact:  # compactação global
        cen = c.pos.mean(0)
        c.pos = (cen + rng.uniform(0.88, 0.98) * (c.pos - cen)).astype(np.int64)
    c = p.legalize(c, rng)
    if cfg.compact_frac and rng.random() < cfg.compact_frac:
        p.compact(c, rng, strength=rng.uniform(0.3, 1.0))
    return c


def spread(p: Problem, ind: Ind, factor: float, rng) -> Ind:
    cen = ind.pos.mean(0)
    n = Ind((cen + factor * (ind.pos - cen)).astype(np.int64), ind.rot.copy(), ind.key.copy())
    return p.legalize(n, rng)


# ---------------- GA
@dataclass
class History:
    rows: list = field(default_factory=list)       # por geração: dict
    archive: list = field(default_factory=list)    # fronteira factível acumulada [(area, length, vias, ind)]
    snapshots: list = field(default_factory=list)  # melhores indivíduos ao longo da convergência (até 6)
    rescues: dict = field(default_factory=lambda: {"tried": 0, "ok": 0})
    order_rescues: dict = field(default_factory=lambda: {"tried": 0, "ok": 0, "partial": 0})
    restarts: int = 0
    stopped: str = ""                               # "" = terminou o orçamento; "tempo" = parada forçada por max_seconds


_REF_MEMO: dict = {}


def _ref_cache_path(board: Board, seed: int, n: int):
    """Arquivo de cache em disco do ponto de referência (None se desativado).
    A chave cobre a placa inteira (geometria, regras, netlist) + seed + n + RESULT_COMPAT: o valor é idêntico
    ao recalculado, então o cache é só desempenho (sem bump de RESULT_COMPAT)."""
    import hashlib
    import os
    from pathlib import Path
    from engine import RESULT_COMPAT
    base = os.environ.get("PCBC_CACHE_DIR")
    if base == "":
        return None
    root = Path(base) if base else Path(__file__).resolve().parent.parent / ".cache"
    h = hashlib.sha256(f"{board!r}|{seed}|{n}|{RESULT_COMPAT}".encode()).hexdigest()[:32]
    return root / "refpoint" / f"{h}.json"



def reference_point(board: Board, seed: int = 12345, n: int = 40) -> tuple[float, float]:
    """Ponto de referência fixo do hipervolume: pior área/comprimento entre layouts aleatórios factíveis.
    Em placas grandes nenhum layout aleatório fecha o roteamento: tenta com rip-up e, em último caso, usa os
    layouts legais com a métrica do que foi roteado (limite superior prático)."""
    from engine import RESULT_COMPAT
    key = (netlist_hash(board), seed, n, RESULT_COMPAT)
    if key in _REF_MEMO:
        return _REF_MEMO[key]
    import json
    path = _ref_cache_path(board, seed, n)
    try:
        if path is not None and path.exists():
            a, l = json.loads(path.read_text())
            _REF_MEMO[key] = (float(a), float(l))
            return _REF_MEMO[key]
    except (OSError, ValueError, TypeError):
        pass   # cache corrompido: recalcula
    p = Problem(board)
    out = None
    for cfg in (GAConfig(), GAConfig(ripup=40)):
        rng = np.random.default_rng(seed)
        A, L = [], []
        for _ in range(n):
            ev = p.evaluate(p.random_ind(rng), cfg)
            if ev.feasible:
                A.append(ev.area)
                L.append(ev.length)
        if A:
            out = (float(np.max(A)), float(np.max(L)))
            break
    if out is None:
        rng = np.random.default_rng(seed)
        A, L = [], []
        for _ in range(n):
            ev = p.evaluate(p.random_ind(rng), GAConfig(ripup=40))
            if not ev.conflicts:
                A.append(ev.area)
                L.append(ev.length)
        if not A:
            raise RuntimeError("nenhuma amostra aleatória legal para o ponto de referência")
        out = (float(np.max(A)), float(np.max(L)))
    _REF_MEMO[key] = out
    try:
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(list(out)))
            tmp.replace(path)
    except OSError:
        pass   # sem permissão de escrita: segue sem cache
    return out


def efficiency(ev: Eval, floor: float) -> float:
    """Métrica de seleção do resgate: completude de roteamento por área relativa ao piso."""
    comp = 1 - ev.open_pins / max(ev.total_pins, 1)
    return comp / max(ev.area / floor, 1e-9)


def run(board: Board, cfg: GAConfig, initial: dict[str, Placement] | None = None,
        ref: tuple[float, float] | None = None, callback=None, should_stop=None, progress=None) -> tuple[Problem, History]:
    t_begin = time.time()      # o relógio de max_seconds começa aqui: inclui Problem(), pool e população inicial (BUG-005/006)
    P = Problem(board)
    rng = np.random.default_rng(cfg.seed)
    ref = ref or reference_point(board)
    if cfg.eval_workers > 1:
        from engine import parallel
        P.pool = parallel.context().Pool(cfg.eval_workers, _init_worker, (board,))
    try:
        return _run(P, board, cfg, initial, ref, callback, rng, should_stop, progress, t_begin)
    finally:
        if P.pool is not None:
            P.pool.close()
            P.pool = None


def _run(P, board, cfg, initial, ref, callback, rng, should_stop=None, progress=None, t_begin=None):
    H = History()
    isz = max(cfg.pop // cfg.islands, 4)
    islands: list[list[Ind]] = []
    for i in range(cfg.islands):
        P.analytic_frac = cfg.analytic_frac if cfg.seed_mode == "mixed" else 0.0
        P.order_seed_frac = cfg.order_seeds if cfg.seed_mode == "mixed" else 0.0
        pop = [P.seed_ind(rng, initial) if cfg.seed_mode == "mixed" else P.random_ind(rng) for _ in range(isz)]
        if i == 0 and initial is not None:
            pop[0] = P.from_placements(initial, rng)
        islands.append(pop)
    sigma = [cfg.sigma_mm * (0.6 + 0.8 * i / max(cfg.islands - 1, 1)) for i in range(cfg.islands)]
    patt = [cfg.p_attract * (0.5 + i) if cfg.islands > 1 else cfg.p_attract for i in range(cfg.islands)]
    best_score = [np.inf] * cfg.islands
    stall = [0] * cfg.islands
    snap_at = {1, 2, 5, 10, 20, 40}
    gen = 0

    def vec(ev: Eval) -> np.ndarray:
        return ev.f

    def viol(ev: Eval) -> float:
        return float(ev.open_pins + 1000 * ev.conflicts) if cfg.mode == "deb" else float(1000 * ev.conflicts)

    qd: dict = {}

    def scal(i: Ind) -> float:
        return float(viol(i.ev)) * 1e6 + i.ev.f[0] / ref[0] + i.ev.f[1] / ref[1]

    def record(ind: Ind) -> None:
        ev = ind.ev
        if ev is not None:
            cell = P.descriptor(ind)
            if cell not in qd or scal(ind) < scal(qd[cell]):
                qd[cell] = ind
        if ev is not None and ev.feasible:
            H.archive.append((ev.area, ev.length, ev.vias, ind))
            H.archive = [a for a in H.archive if not any(
                (b[0] <= a[0] and b[1] <= a[1] and (b[0] < a[0] or b[1] < a[1])) for b in H.archive)]
            if len(H.archive) > 400:
                H.archive = H.archive[:400]

    t_start = t_begin if t_begin is not None else time.time()   # relógio da parada forçada: começa em run() (BUG-005/006)
    chunk = max(1, cfg.eval_workers)
    for pop in islands:             # população inicial em blocos: dá para parar (tempo/usuário) sem esperar tudo (BUG-006)
        for k in range(0, len(pop), chunk):
            if H.stopped:
                break
            part = pop[k:k + chunk]
            P.evaluate_many(part, cfg)
            for ind in part:
                record(ind)
            if time.time() - t_start > cfg.max_seconds:
                H.stopped = "tempo"
            elif should_stop is not None and should_stop():
                H.stopped = "usuario"

    while P.evals < cfg.max_evals and not H.stopped:
        if time.time() - t_start > cfg.max_seconds:
            H.stopped = "tempo"
            break
        if should_stop is not None and should_stop():
            H.stopped = "usuario"
            break
        gen += 1
        for isl in range(cfg.islands):
            if time.time() - t_start > cfg.max_seconds:
                H.stopped = "tempo"
                break
            if should_stop is not None and should_stop():
                H.stopped = "usuario"
                break
            pop = islands[isl]
            cfgi = replace(cfg, p_attract=patt[isl])
            # --- filhos (com pré-triagem por proxy)
            kids: list[Ind] = []
            for _ in range(cfg.pop // cfg.islands * cfg.oversample):
                if cfg.random_search:
                    k_ = P.seed_ind(rng, initial)
                    for _c in range(2):
                        k_ = P.compact(k_, rng, 1.0, 60)
                    kids.append(k_)
                    continue
                a, b = (pop[int(i)] for i in rng.integers(0, len(pop), 2))
                if cfg.qd_frac and qd and rng.random() < cfg.qd_frac:
                    cells = list(qd)
                    a = qd[cells[int(rng.integers(0, len(cells)))]]
                kids.append(mutate(P, crossover(P, a, b, rng), rng, sigma[isl], cfgi))
            if cfg.oversample > 1:
                pr = np.array([P.proxy(k, cong=cfg.prescreen == "rudy") for k in kids])
                keep = select(pr, np.zeros(len(kids)), len(pop))
                kids = [kids[i] for i in keep]
            P.evaluate_many(kids, cfg)
            # --- resgate por reordenação das redes (layout fixo)
            if cfg.order_k > 0:
                cand = [i for i in pop + kids if i.ev and i.ev.open_pins > 0 and not i.ev.conflicts
                        and i.ev.open_pins / max(i.ev.total_pins, 1) <= cfg.rescue_cap]
                cand.sort(key=lambda i: i.ev.open_pins)
                for src in cand[: cfg.order_k]:
                    H.order_rescues["tried"] += 1
                    o0 = [P.netnames[j] for j in np.argsort(src.key)]
                    o, r, used = search_order(P.b, P.placements(src), o0, cfg.order_budget,
                                              np.random.default_rng(int(rng.integers(1 << 31))),
                                              max_expand=cfg.max_expand, ripup=cfg.ripup, diag=cfg.diag)
                    P.evals += used
                    if r.open_pins < src.ev.open_pins:
                        pos = {n: k / len(o) for k, n in enumerate(o)}
                        new = Ind(src.pos.copy(), src.rot.copy(), np.array([pos[n] for n in P.netnames]), None)
                        P.evaluate(new, cfg)
                        kids.append(new)
                        H.order_rescues["ok" if new.ev.feasible else "partial"] += 1
            # --- resgate de poucos
            if cfg.rescue_k > 0:
                cand = [i for i in pop + kids if i.ev and i.ev.open_pins > 0
                        and i.ev.open_pins / max(i.ev.total_pins, 1) <= cfg.rescue_cap]
                cand.sort(key=lambda i: -efficiency(i.ev, P.floor))
                for src in cand[: cfg.rescue_k]:
                    H.rescues["tried"] += 1
                    best = None
                    for s in range(1, cfg.rescue_steps + 1):
                        cur2 = spread(P, src, 1 + cfg.rescue_growth * s, rng)
                        ev = P.evaluate(cur2, cfg, retries=1 if s == cfg.rescue_steps else 0)
                        if best is None or ev.open_pins < best.ev.open_pins:
                            best = cur2
                        if ev.feasible:
                            H.rescues["ok"] += 1
                            break
                    if best is not None and best.ev.open_pins < src.ev.open_pins:
                        kids.append(best)
            for k in kids:
                record(k)
            pool = pop + kids
            F = np.array([vec(i.ev) for i in pool])
            V = np.array([viol(i.ev) for i in pool])
            islands[isl] = [pool[i] for i in select(F, V, isz)]
            # --- estagnação -> reinício parcial
            sc = min(i.ev.f[0] / ref[0] + i.ev.f[1] / ref[1] for i in islands[isl])
            if sc < best_score[isl] - 1e-3:
                best_score[isl], stall[isl] = sc, 0
            else:
                stall[isl] += 1
            if cfg.stagnation and stall[isl] >= cfg.stagnation:
                nrep = max(1, int(cfg.restart_frac * isz))
                order = np.argsort([-viol(i.ev) * 1e6 - (i.ev.f[0] / ref[0] + i.ev.f[1] / ref[1]) for i in islands[isl]])
                for o in order[:nrep]:
                    imm = P.random_ind(rng)
                    P.evaluate(imm, cfg)
                    record(imm)
                    islands[isl][int(o)] = imm
                stall[isl] = 0
                H.restarts += 1
                if cfg.adaptive_sigma:
                    sigma[isl] = min(sigma[isl] * 1.5, 6.0)
            elif cfg.adaptive_sigma:
                sigma[isl] = max(cfg.sigma_mm * 0.5, sigma[isl] * 0.97)
        if cfg.islands > 1 and gen % cfg.migrate_every == 0:
            for isl in range(cfg.islands):
                src = islands[isl]
                best = min(src, key=lambda i: (viol(i.ev), i.ev.f[0] / ref[0] + i.ev.f[1] / ref[1]))
                dst = islands[(isl + 1) % cfg.islands]
                worst = max(range(len(dst)), key=lambda q: (viol(dst[q].ev), dst[q].ev.f[0] / ref[0] + dst[q].ev.f[1] / ref[1]))
                dst[worst] = best
        # --- métricas da geração
        allp = [i for pop in islands for i in pop]
        feas = [i for i in allp if i.ev.feasible]
        hv = hv2d([(a[0], a[1]) for a in H.archive], ref) / (ref[0] * ref[1])
        xs = np.array([i.pos.ravel() for i in allp], dtype=float)
        div = float(np.mean(np.std(xs, 0))) / 1e6 if len(xs) > 1 else 0.0
        best_a = min((a[0] for a in H.archive), default=float("nan"))
        row = dict(gen=gen, t=round(time.time() - t_start, 1), evals=P.evals, hv=hv, best_area=best_a, feas_frac=len(feas) / len(allp),
                   diversity=div, rescues=dict(H.rescues), order_rescues=dict(H.order_rescues), restarts=H.restarts,
                   mean_open=float(np.mean([i.ev.open_pins for i in allp])),
                   coverage=len({P.descriptor(i) for i in allp}), qd_cells=len(qd))
        H.rows.append(row)
        if gen in snap_at and H.archive:
            b = min(H.archive, key=lambda a: a[0])
            H.snapshots.append((gen, b[0], b[3]))
        if callback:
            callback(row)
        if progress:
            progress(row, P, H)
    return P, H


def best_solution(P: Problem, H: History):
    """Melhor solução factível por área; reavalia e confere no DRC independente."""
    if not H.archive:
        return None
    a = min(H.archive, key=lambda a: (a[0], a[1]))
    ind = a[3]
    ev = ind.ev
    lay = Layout(ev.placements, list(ev.route.tracks), list(ev.route.vias))
    return ind, ev, lay, check(P.b, lay)
