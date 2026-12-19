"""Regras de projeto (ADR-004). Valores em nm. Padrões = Fenolite + decisões do usuário:
potência 1,0 mm, demais redes 0,3 mm, folga 0,2 mm, via 0,6/0,3, borda 0,5 mm, furo-furo 0,25 mm."""
from __future__ import annotations

import re
from dataclasses import dataclass, replace

from engine.ipc2221 import spacing_nm

MM = 1_000_000
POWER_PAT = re.compile(r"^(pwr|power|vin|vbus|hv|dcbus)", re.I)


@dataclass(frozen=True)
class ClassRule:
    width: int = 300_000
    clearance: int = 200_000
    via_dia: int = 600_000
    via_drill: int = 300_000
    voltage: float = 0.0              # tensão de trabalho (V, DC/pico) das redes da classe em relação à referência (0 V)


@dataclass(frozen=True)
class Rules:
    classes: tuple[tuple[str, ClassRule], ...] = (
        ("signal", ClassRule()),
        ("power", ClassRule(width=1_000_000)),
    )
    default_class: str = "signal"
    pair_clearance: tuple[tuple[str, str, int], ...] = ()   # folga maior entre duas classes (ex.: alta tensão)
    grid: int = 250_000                 # resolução do roteador (NÃO muda: faz parte da simulação)
    min_width: int = 250_000
    edge_clearance: int = 500_000       # cobre -> borda da placa
    hole_gap: int = 250_000             # furo -> furo
    annular_min: int = 100_000          # anel mínimo da via
    courtyard_margin: int = 150_000     # margem do courtyard em torno dos pads
    component_gap: int = 200_000        # folga mínima entre courtyards (componentes "colados")
    route_margin: int = 2_000_000       # janela de roteamento além dos courtyards
    via_cost: int = 8
    layers: tuple[int, ...] = (0, 2, 3)   # camadas de cobre roteáveis (físicas: 0 TOP, 2 INNER2, 3 BOTTOM)
    ground_plane: bool = True             # L1 = plano de GND (False: GND roteado como rede comum)
    width_override_power: int | None = None
    via_in_pad: bool = False            # False = via proibida sobre/junto de pad (DFM M-01); True = permitida (via preenchida e tampada)
    via_pad_gap: int = 100_000          # borda da via -> borda do pad (placeholder; M-04)
    ipc_category: str = ""             # "" = desligado; "B1"…"A8": folga mínima da IPC-2221 pela diferença de tensão entre classes

    def rule(self, cls: str) -> ClassRule:
        d = dict(self.classes)
        return d.get(cls) or d.get(self.default_class) or ClassRule()

    def net_width(self, cls: str, plane: bool) -> int:
        """Largura de trilha da rede. Redes de plano (GND) só têm stub curto até a via: largura da classe padrão."""
        w = self.rule(cls).width
        return min(w, self.rule(self.default_class).width) if plane else w

    def clearance(self, a: str, b: str) -> int:
        c = max(self.rule(a).clearance, self.rule(b).clearance)
        for x, y, v in self.pair_clearance:
            if {x, y} == {a, b} or (x == y == a == b):
                c = max(c, v)
        if self.ipc_category:
            c = max(c, spacing_nm(self.ipc_category, self.rule(a).voltage - self.rule(b).voltage))
        return c

    def clearance_source(self, a: str, b: str) -> str:
        """De onde vem a folga entre as classes a e b (transparência na interface): classe, par ou IPC-2221."""
        base = max(self.rule(a).clearance, self.rule(b).clearance)
        pair = max([v for x, y, v in self.pair_clearance if {x, y} == {a, b} or (x == y == a == b)], default=0)
        ipc = spacing_nm(self.ipc_category, self.rule(a).voltage - self.rule(b).voltage) if self.ipc_category else 0
        best = max(base, pair, ipc)
        return "IPC-2221" if ipc == best and ipc > max(base, pair) else ("par" if pair == best and pair > base else "classe")

    def max_clearance(self) -> int:
        names = [n for n, _ in self.classes]
        ipc = [self.clearance(a, b) for a in names for b in names] if self.ipc_category else []
        return max([r.clearance for _, r in self.classes] + [v for *_, v in self.pair_clearance] + ipc)

    def with_class(self, name: str, **kw) -> "Rules":
        d = dict(self.classes)
        d[name] = replace(d.get(name, ClassRule()), **kw)
        return replace(self, classes=tuple(d.items()))

    def is_plane(self, net) -> bool:
        return bool(net.plane and self.ground_plane)

    def cells(self, nm: int) -> int:
        return -(-nm // self.grid)


def is_power_class(name: str) -> bool:
    return bool(POWER_PAT.match(name))
