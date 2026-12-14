"""Placas sintéticas (só públicas/inventadas) com classes de potência e sinal."""
from __future__ import annotations

import random

from engine.model import Board, Component, Footprint, Net, Pad, Placement, Rect, mm
from engine.rules import Rules


def chip2(name: str, w: float, h: float, pitch: float) -> Footprint:
    return Footprint(name, (Pad("1", (-mm(pitch) // 2, 0), (mm(w), mm(h))), Pad("2", (mm(pitch) // 2, 0), (mm(w), mm(h)))))


def soic(n: int, name="SOIC") -> Footprint:
    pads = []
    half = n // 2
    for k in range(half):
        y = mm(1.27) * (half - 1) // 2 - mm(1.27) * k
        pads.append(Pad(str(k + 1), (-mm(2.6), y), (mm(1.6), mm(0.6))))
        pads.append(Pad(str(n - k), (mm(2.6), y), (mm(1.6), mm(0.6))))
    return Footprint(name, tuple(pads))


def fet(name="DPAK") -> Footprint:
    return Footprint(name, (Pad("G", (-mm(2.5), -mm(2.3)), (mm(1.4), mm(1.2))),
                            Pad("S", (-mm(2.5), mm(2.3)), (mm(1.4), mm(1.2))),
                            Pad("D", (mm(1.5), 0), (mm(4.0), mm(5.0)))))


R0603 = chip2("R0603", 0.8, 0.9, 1.6)
C0805 = chip2("C0805", 1.2, 1.4, 2.0)


def _region(spread_mm: float) -> Rect:
    h = mm(spread_mm)
    return Rect(-h, -h, h, h)


def _scatter(refs, rng, spread_mm):
    return {r: Placement(rng.randrange(-mm(spread_mm), mm(spread_mm)) // 50_000 * 50_000,
                         rng.randrange(-mm(spread_mm), mm(spread_mm)) // 50_000 * 50_000,
                         rng.choice((0, 90, 180, 270))) for r in refs}


def make_halfbridge(rules: Rules | None = None, seed: int = 0) -> tuple[Board, dict[str, Placement]]:
    """Meia ponte: 2 MOSFETs, driver SOIC-8, bootstrap, bypass e resistores de gate."""
    rules = rules or Rules()
    comps = [Component("Q1", fet()), Component("Q2", fet()), Component("U1", soic(8)),
             Component("CB", Footprint("C0603", R0603.pads)), Component("DB", chip2("SOD123", 1.0, 1.2, 3.2)),
             Component("CIN", C0805), Component("CV", C0805), Component("RG1", R0603), Component("RG2", R0603),
             Component("RP", R0603)]
    nets = [
        Net("VIN", "power", (("Q1", "D"), ("CIN", "1"))),
        Net("SW", "power", (("Q1", "S"), ("Q2", "D"), ("CB", "2"))),
        Net("GND", "power", (("Q2", "S"), ("CIN", "2"), ("CV", "2"), ("U1", "4")), plane=True),
        Net("VCC", "signal", (("U1", "8"), ("CV", "1"), ("DB", "1"))),
        Net("BOOT", "signal", (("DB", "2"), ("CB", "1"), ("U1", "1"))),
        Net("GH", "signal", (("U1", "7"), ("RG1", "1"))),
        Net("GHQ", "signal", (("RG1", "2"), ("Q1", "G"))),
        Net("GL", "signal", (("U1", "5"), ("RG2", "1"))),
        Net("GLQ", "signal", (("RG2", "2"), ("Q2", "G"))),
        Net("PWM", "signal", (("U1", "2"), ("RP", "1"))),
        Net("EN", "signal", (("U1", "3"), ("RP", "2"))),
    ]
    board = Board("halfbridge", tuple(comps), tuple(nets), rules, _region(18), hot_nets=("VIN", "SW", "GND"))
    return board, _scatter([c.ref for c in comps], random.Random(seed), 14)


def make_chain(n: int = 6, rules: Rules | None = None, seed: int = 0) -> tuple[Board, dict[str, Placement]]:
    """Cadeia de n resistores 0603 entre VIN (potência) e GND (plano), com redes de sinal entre eles."""
    rules = rules or Rules()
    comps = [Component(f"R{k}", R0603) for k in range(n)]
    nets = [Net("VIN", "power", (("R0", "1"),)), Net("GND", "power", ((f"R{n-1}", "2"),), plane=True)]
    for k in range(n - 1):
        nets.append(Net(f"N{k}", "signal", ((f"R{k}", "2"), (f"R{k+1}", "1"))))
    board = Board(f"chain{n}", tuple(comps), tuple(nets), rules, _region(14))
    return board, _scatter([c.ref for c in comps], random.Random(seed), 10)


def make_inverter(rules: Rules | None = None, seed: int = 0) -> tuple[Board, dict[str, Placement]]:
    """Ponte completa trifásica: 6 MOSFETs, 3 drivers SOIC-8 e periféricos = 35 componentes."""
    rules = rules or Rules()
    comps: list[Component] = []
    nets: list[Net] = []
    vin_pins: list = []
    gnd_pins: list = []
    for ph in "ABC":
        comps += [Component(f"QH{ph}", fet()), Component(f"QL{ph}", fet()), Component(f"U{ph}", soic(8)),
                  Component(f"RGH{ph}", R0603), Component(f"RGL{ph}", R0603), Component(f"CB{ph}", Footprint("C0603", R0603.pads)),
                  Component(f"DB{ph}", chip2("SOD123", 1.0, 1.2, 3.2)), Component(f"CV{ph}", C0805),
                  Component(f"RP{ph}", R0603)]
        vin_pins.append((f"QH{ph}", "D"))
        nets += [
            Net(f"SW{ph}", "power", ((f"QH{ph}", "S"), (f"QL{ph}", "D"), (f"CB{ph}", "2"))),
            Net(f"VCC{ph}", "signal", ((f"U{ph}", "8"), (f"CV{ph}", "1"), (f"DB{ph}", "1"))),
            Net(f"BOOT{ph}", "signal", ((f"DB{ph}", "2"), (f"CB{ph}", "1"), (f"U{ph}", "1"))),
            Net(f"GH{ph}", "signal", ((f"U{ph}", "7"), (f"RGH{ph}", "1"))),
            Net(f"GHQ{ph}", "signal", ((f"RGH{ph}", "2"), (f"QH{ph}", "G"))),
            Net(f"GL{ph}", "signal", ((f"U{ph}", "5"), (f"RGL{ph}", "1"))),
            Net(f"GLQ{ph}", "signal", ((f"RGL{ph}", "2"), (f"QL{ph}", "G"))),
            Net(f"PWM{ph}", "signal", ((f"U{ph}", "2"), (f"RP{ph}", "1"))),
            Net(f"EN{ph}", "signal", ((f"U{ph}", "3"), (f"RP{ph}", "2"))),
        ]
        gnd_pins += [(f"QL{ph}", "S"), (f"CV{ph}", "2"), (f"U{ph}", "4")]
    comps += [Component(f"CIN{k}", C0805) for k in range(5)] + [Component(f"RSH{p}", R0603) for p in "ABC"]
    vin_pins += [(f"CIN{k}", "1") for k in range(5)]
    gnd_pins += [(f"CIN{k}", "2") for k in range(5)] + [(f"RSH{p}", "1") for p in "ABC"]
    nets += [Net("VIN", "power", tuple(vin_pins)), Net("GND", "power", tuple(gnd_pins), plane=True)]
    board = Board("inverter35", tuple(comps), tuple(nets), rules, _region(45), hot_nets=("VIN",) + tuple(f"SW{p}" for p in "ABC"))
    return board, _scatter([c.ref for c in comps], random.Random(seed), 35)
