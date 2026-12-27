"""Modelo canônico (ADR-003, estendido por ADR-004): inteiros em nm, Y para cima, só rotações de 90°."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from engine.rules import Rules

ROUTABLE = (0, 2, 3)  # L0 TOP, L2 INNER2, L3 BOTTOM; L1 é o plano de GND


def mm(v: float) -> int:
    return int(round(v * 1_000_000))


def to_mm(v: int) -> float:
    return v / 1_000_000


@dataclass(frozen=True)
class Rect:
    x0: int
    y0: int
    x1: int
    y1: int

    def __post_init__(self) -> None:
        if not (self.x0 < self.x1 and self.y0 < self.y1):
            raise ValueError(f"Rect inválido: {self}")

    @property
    def w(self) -> int:
        return self.x1 - self.x0

    @property
    def h(self) -> int:
        return self.y1 - self.y0

    @property
    def area(self) -> int:
        return self.w * self.h

    def inflate(self, d: int) -> "Rect":
        return Rect(self.x0 - d, self.y0 - d, self.x1 + d, self.y1 + d)

    def intersects(self, o: "Rect") -> bool:  # bordas que apenas se tocam NÃO intersectam
        return self.x0 < o.x1 and o.x0 < self.x1 and self.y0 < o.y1 and o.y0 < self.y1

    def union(self, o: "Rect") -> "Rect":
        return Rect(min(self.x0, o.x0), min(self.y0, o.y0), max(self.x1, o.x1), max(self.y1, o.y1))

    def contains(self, o: "Rect") -> bool:
        return self.x0 <= o.x0 and self.y0 <= o.y0 and o.x1 <= self.x1 and o.y1 <= self.y1

    def gap(self, o: "Rect") -> float:
        """Distância euclidiana entre retângulos (0 se tocam ou sobrepõem)."""
        dx = max(o.x0 - self.x1, self.x0 - o.x1, 0)
        dy = max(o.y0 - self.y1, self.y0 - o.y1, 0)
        return (dx * dx + dy * dy) ** 0.5


@dataclass(frozen=True)
class Pad:
    name: str
    off: tuple[int, int]      # centro no frame local do footprint
    size: tuple[int, int]
    thru: bool = False        # furo passante: cobre em todas as camadas roteáveis


@dataclass(frozen=True)
class Footprint:
    name: str
    pads: tuple[Pad, ...]
    slots: tuple[Rect, ...] = ()   # cortes (slots) da placa que acompanham a peça; nm relativos à origem, rotação 0


@dataclass(frozen=True)
class Placement:
    x: int
    y: int
    rot: int = 0              # 0, 90, 180, 270 (anti-horário)
    layer: int = 0            # 0 TOP; 3 BOTTOM (só para peças fixas)

    def __post_init__(self) -> None:
        if self.rot not in (0, 90, 180, 270):
            raise ValueError("rotação inválida")


@dataclass(frozen=True)
class Component:
    ref: str
    fp: Footprint
    fixed: Placement | None = None   # None => o GA pode mover (SMD, TOP)


@dataclass(frozen=True)
class Net:
    name: str
    cls: str                          # nome da classe (ex.: "signal", "power", "PWR")
    pins: tuple[tuple[str, str], ...]  # (ref, pad)
    plane: bool = False               # True: conecta ao plano L1 por via curta (GND)


@dataclass(frozen=True)
class Board:
    name: str
    components: tuple[Component, ...]
    nets: tuple[Net, ...]
    rules: Rules
    region: Rect                      # área onde peças móveis podem ficar
    blocked: tuple[Rect, ...] = ()    # keepouts
    hot_nets: tuple[str, ...] = ()

    def comp(self, ref: str) -> Component:
        return self._idx()[ref]

    def _idx(self) -> dict[str, Component]:
        d = self.__dict__.get("_ci")
        if d is None:
            d = {c.ref: c for c in self.components}
            object.__setattr__(self, "_ci", d)
        return d

    @property
    def movable(self) -> tuple[str, ...]:
        return tuple(c.ref for c in self.components if c.fixed is None)


def rotate(x: int, y: int, rot: int) -> tuple[int, int]:
    for _ in range(rot // 90):
        x, y = -y, x
    return x, y


def pad_rect(pad: Pad, p: Placement) -> Rect:
    ox, oy = rotate(pad.off[0], pad.off[1], p.rot)
    w, h = pad.size if p.rot % 180 == 0 else (pad.size[1], pad.size[0])
    cx, cy = p.x + ox, p.y + oy
    return Rect(cx - w // 2, cy - h // 2, cx - w // 2 + w, cy - h // 2 + h)


def slot_rects(c: Component, p: Placement) -> list[Rect]:
    """Cortes da peça já girados e deslocados (mesma transformação de pad_rect). Só TOP: peça em BOTTOM não tem corte."""
    if not c.fp.slots or p.layer != 0:
        return []
    out = []
    for s in c.fp.slots:
        ax, ay = rotate(s.x0, s.y0, p.rot)
        bx, by = rotate(s.x1, s.y1, p.rot)
        out.append(Rect(p.x + min(ax, bx), p.y + min(ay, by), p.x + max(ax, bx), p.y + max(ay, by)))
    return out


def pads_bbox(c: Component, p: Placement) -> Rect:
    r = [pad_rect(pd, p) for pd in c.fp.pads]
    return Rect(min(a.x0 for a in r), min(a.y0 for a in r), max(a.x1 for a in r), max(a.y1 for a in r))


def courtyard(board: Board, c: Component, p: Placement) -> Rect:
    return pads_bbox(c, p).inflate(board.rules.courtyard_margin)


def netlist_hash(board: Board) -> str:
    lines = [f"{n.name}|{r}.{p}" for n in board.nets for r, p in n.pins]
    lines += [f"CLASS|{n.name}|{n.cls}|{int(n.plane)}" for n in board.nets]
    return hashlib.sha256("\n".join(sorted(lines)).encode()).hexdigest()


def validate_board(board: Board) -> list[str]:
    errs: list[str] = []
    refs = [c.ref for c in board.components]
    if len(set(refs)) != len(refs):
        errs.append("ref duplicado")
    names = [n.name for n in board.nets]
    if len(set(names)) != len(names):
        errs.append("net duplicada")
    seen: dict[tuple[str, str], str] = {}
    for n in board.nets:
        for r, p in n.pins:
            if r not in refs:
                errs.append(f"{n.name}: componente {r} inexistente")
                continue
            if p not in {pd.name for pd in board.comp(r).fp.pads}:
                errs.append(f"{n.name}: pad {r}.{p} inexistente")
            if (r, p) in seen:
                errs.append(f"pad {r}.{p} em duas nets")
            seen[(r, p)] = n.name
    for c in board.components:
        for s in c.fp.slots:
            for pd in c.fp.pads:
                pr = pad_rect(pd, Placement(0, 0, 0))
                if s.intersects(pr):
                    errs.append(f"{c.ref}: corte intersecta o pad {pd.name}")
    for h in board.hot_nets:
        if h not in names:
            errs.append(f"hot net {h} inexistente")
    return errs


@dataclass
class Layout:
    """O que o GA evolui/produz: posições + roteamento."""
    placements: dict[str, Placement]
    tracks: list = field(default_factory=list)   # engine.router.Track
    vias: list = field(default_factory=list)     # engine.router.Via


def all_placements(board: Board, layout_pl: dict[str, Placement]) -> dict[str, Placement]:
    out = dict(layout_pl)
    for c in board.components:
        if c.fixed is not None:
            out[c.ref] = c.fixed
    return out


def pad_net_map(board: Board) -> dict[tuple[str, str], str]:
    return {(r, p): n.name for n in board.nets for r, p in n.pins}
