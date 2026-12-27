"""Biblioteca de footprints SMT padrão (só SMD no TOP; PTH fica para um ciclo futuro — ver docs/BIBLIOTECA.md).

Geometria NOMINAL de referência (aprox. IPC-7351B / bibliotecas abertas) para o GA e o DRC próprios trabalharem com formas realistas.
É um PLACEHOLDER: antes de produzir, confira com o datasheet e a regra do fabricante. Unidades: mm no código, nm no modelo.
Cada entrada tem `symbol` (símbolo de esquemático sugerido, ver app/symbols.py) e `roles` (papel de cada pad)."""
from __future__ import annotations

from dataclasses import dataclass

from engine.model import Footprint, Pad, Rect, mm


@dataclass(frozen=True)
class LibEntry:
    name: str
    family: str          # chip | diodo | transistor | ci | potencia
    desc: str
    symbol: str          # resistor | capacitor | inductor | diode | nmos | npn | ic
    fp: Footprint
    aliases: tuple[str, ...] = ()


def _pad(n, x, y, w, h) -> Pad:
    return Pad(str(n), (mm(x), mm(y)), (mm(w), mm(h)))


def chip(name: str, w: float, h: float, pitch: float) -> Footprint:
    return Footprint(name, (_pad(1, -pitch / 2, 0, w, h), _pad(2, pitch / 2, 0, w, h)))


def dual(name: str, n: int, pitch: float, row: float, pw: float, ph: float, ep: tuple[float, float] | None = None) -> Footprint:
    """SOIC/TSSOP/MSOP/DFN em duas fileiras (pino 1 em cima à esquerda, sentido anti-horário); `row` = distância entre centros das fileiras."""
    half = n // 2
    pads = []
    for k in range(half):
        y = pitch * (half - 1) / 2 - pitch * k
        pads += [_pad(k + 1, -row / 2, y, pw, ph), _pad(n - k, row / 2, y, pw, ph)]
    if ep:
        pads.append(_pad("EP", 0, 0, *ep))
    return Footprint(name, tuple(pads))


def quad(name: str, per_side: int, pitch: float, row: float, pw: float, ph: float, ep: float | None = None) -> Footprint:
    """QFN/LQFP: pino 1 no lado esquerdo em cima, anti-horário. pw = comprimento do pad (radial), ph = largura."""
    pads, k = [], 1
    span = pitch * (per_side - 1) / 2
    for i in range(per_side):                       # esquerda, de cima para baixo
        pads.append(_pad(k, -row / 2, span - pitch * i, pw, ph)); k += 1
    for i in range(per_side):                       # embaixo, da esquerda para a direita
        pads.append(_pad(k, -span + pitch * i, -row / 2, ph, pw)); k += 1
    for i in range(per_side):                       # direita, de baixo para cima
        pads.append(_pad(k, row / 2, -span + pitch * i, pw, ph)); k += 1
    for i in range(per_side):                       # em cima, da direita para a esquerda
        pads.append(_pad(k, span - pitch * i, row / 2, ph, pw)); k += 1
    if ep:
        pads.append(_pad("EP", 0, 0, ep, ep))
    return Footprint(name, tuple(pads))


def sot(name: str, pins: int, pitch: float = 0.95, row: float = 2.3, pw: float = 1.0, ph: float = 0.6) -> Footprint:
    """SOT-23 (3 pinos: 2 à esquerda, 1 à direita), SOT-23-5 e SOT-23-6 (3 à esquerda; 2 ou 3 à direita)."""
    if pins == 3:
        return Footprint(name, (_pad(1, -row / 2, pitch, pw, ph), _pad(2, -row / 2, -pitch, pw, ph), _pad(3, row / 2, 0, pw, ph)))
    ys = (pitch, 0.0, -pitch)
    left = [_pad(k + 1, -row / 2, ys[k], pw, ph) for k in range(3)]
    right_pins = (6, 5, 4) if pins == 6 else (5, 4)
    right_y = ys if pins == 6 else (pitch, -pitch)
    pads = left + [_pad(n, row / 2, y, pw, ph) for n, y in zip(right_pins, right_y)]
    return Footprint(name, tuple(pads))


def _mos(name: str, g, s, d) -> Footprint:      # pads com nomes G/S/D (MOSFET), g/s/d = (x, y, w, h)
    return Footprint(name, (Pad("G", (mm(g[0]), mm(g[1])), (mm(g[2]), mm(g[3]))), Pad("S", (mm(s[0]), mm(s[1])), (mm(s[2]), mm(s[3]))),
                            Pad("D", (mm(d[0]), mm(d[1])), (mm(d[2]), mm(d[3])))))


def _build() -> list[LibEntry]:
    L: list[LibEntry] = []

    def add(fp, family, desc, symbol, *aliases):
        L.append(LibEntry(fp.name, family, desc, symbol, fp, tuple(aliases)))

    # chips R/C/L (largura do pad ao longo do eixo, altura, passo entre centros) — pino 1 = esquerda
    for n, w, h, p in [("0201", 0.32, 0.36, 0.64), ("0402", 0.6, 0.64, 0.96), ("0603", 0.8, 0.9, 1.6), ("0805", 1.0, 1.4, 1.85),
                       ("1206", 1.25, 1.75, 2.85), ("1210", 1.25, 2.7, 2.85), ("1812", 1.6, 3.5, 4.2), ("2010", 1.3, 2.7, 4.5), ("2512", 1.4, 3.4, 6.0)]:
        add(chip(n, w, h, p), "chip", f"Chip {n} (R/C/L), nominal", "resistor", f"R{n}", f"C{n}", f"L{n}")
    # diodos
    add(chip("SOD123", 1.0, 1.2, 3.2), "diodo", "SOD-123 (pino 1 = catodo)", "diode")
    add(chip("SOD323", 0.65, 0.9, 2.1), "diodo", "SOD-323 (pino 1 = catodo)", "diode")
    add(chip("SOD523", 0.55, 0.7, 1.4), "diodo", "SOD-523 (pino 1 = catodo)", "diode")
    add(chip("SMA", 2.0, 1.7, 4.0), "diodo", "SMA / DO-214AC (pino 1 = catodo)", "diode", "DO-214AC")
    add(chip("SMB", 2.15, 2.15, 4.4), "diodo", "SMB / DO-214AA (pino 1 = catodo)", "diode", "DO-214AA")
    add(chip("SMC", 3.0, 2.6, 6.6), "diodo", "SMC / DO-214AB (pino 1 = catodo)", "diode", "DO-214AB")
    # transistores pequenos (pinagem MOSFET 1=G 2=S 3=D; BJT 1=B 2=E 3=C)
    add(sot("SOT23", 3), "transistor", "SOT-23-3 (MOSFET: 1=G 2=S 3=D; BJT: 1=B 2=E 3=C)", "nmos", "SOT-23", "TO-236")
    bjt = sot("SOT23", 3)
    add(Footprint("SOT23-BJT", tuple(Pad(n, q.off, q.size) for n, q in zip(("B", "E", "C"), bjt.pads))), "transistor",
        "SOT-23-3 para BJT com pads nomeados B, E, C (pino 1=B 2=E 3=C)", "npn", "SOT-23-BJT")
    sop4 = dual("SOP4", 4, 2.54, 6.8, 1.6, 1.2)   # optoacoplador SMD; corte da placa entre as fileiras (T-066)
    add(Footprint("SOP4", sop4.pads, (Rect(mm(-0.5), mm(-2.87), mm(0.5), mm(2.87)),)), "ci",
        "SOP-4 optoacoplador (1=anodo 2=catodo 3=emissor 4=coletor) com corte de 1,0 x 5,74 mm entre as fileiras", "optocoupler", "SOP-4")
    add(sot("SC70", 3, 0.65, 2.1, 0.7, 0.45), "transistor", "SC-70 / SOT-323 (3 pinos)", "nmos", "SOT323", "SOT-323")
    add(sot("SOT23-5", 5), "ci", "SOT-23-5", "ic", "SOT-23-5")
    add(sot("SOT23-6", 6), "ci", "SOT-23-6", "ic", "SOT-23-6")
    add(Footprint("SOT223", (_pad(1, -3.15, 2.3, 1.2, 1.5), _pad(2, -3.15, 0, 1.2, 1.5), _pad(3, -3.15, -2.3, 1.2, 1.5), _pad(4, 3.15, 0, 3.4, 2.1))),
        "transistor", "SOT-223 (pino 4 = aba)", "nmos", "SOT-223")
    # potência: nomes G/S/D como o DPAK da placa de exemplo (D = aba)
    add(_mos("DPAK", (-2.5, -2.3, 1.4, 1.2), (-2.5, 2.3, 1.4, 1.2), (1.5, 0, 4.0, 5.0)), "potencia", "DPAK / TO-252 (G, S, D=aba)", "nmos", "TO-252", "DPAK-3")
    add(_mos("D2PAK", (-5.6, -2.54, 2.2, 1.5), (-5.6, 2.54, 2.2, 1.5), (2.2, 0, 8.4, 9.4)), "potencia", "D2PAK / TO-263 (G, S, D=aba)", "nmos", "TO-263", "D2PAK-3")
    add(_mos("PowerPAK-SO8", (-2.6, -1.905, 0.8, 0.6), (-2.6, 1.0, 0.9, 2.6), (1.4, 0, 3.6, 4.4)), "potencia", "PowerPAK SO-8 / PDFN 5x6 simplificado (G, S, D=aba)", "nmos", "PDFN5X6")
    # CIs
    for n in (8, 14, 16):
        add(dual(f"SOIC{n}", n, 1.27, 5.2, 1.6, 0.6), "ci", f"SOIC-{n}, passo 1,27", "ic", *(("SOIC",) if n == 8 else ()))
    for n in (8, 14, 16, 20, 24):
        add(dual(f"TSSOP{n}", n, 0.65, 5.7, 1.5, 0.4), "ci", f"TSSOP-{n}, passo 0,65", "ic")
    add(dual("MSOP8", 8, 0.65, 4.2, 1.2, 0.4), "ci", "MSOP-8, passo 0,65", "ic")
    add(dual("DFN8-3x3", 8, 0.65, 2.9, 0.85, 0.35, ep=(1.6, 2.4)), "ci", "DFN-8 3x3, pad térmico EP", "ic")
    add(quad("QFN16-3x3", 4, 0.5, 3.1, 0.8, 0.3, ep=1.7), "ci", "QFN-16 3x3, passo 0,5, pad térmico EP", "ic")
    add(quad("QFN24-4x4", 6, 0.5, 4.1, 0.8, 0.3, ep=2.6), "ci", "QFN-24 4x4, passo 0,5, pad térmico EP", "ic")
    add(quad("QFN32-5x5", 8, 0.5, 5.1, 0.8, 0.3, ep=3.5), "ci", "QFN-32 5x5, passo 0,5, pad térmico EP", "ic")
    add(quad("LQFP48", 12, 0.5, 8.4, 1.5, 0.3), "ci", "LQFP-48 7x7, passo 0,5", "ic")
    return L


_ENTRIES = _build()
BY_NAME = {e.name: e for e in _ENTRIES}
for _e in _ENTRIES:
    for _a in _e.aliases:
        BY_NAME.setdefault(_a, _e)


def entries() -> list[LibEntry]:
    return list(_ENTRIES)


def get(name: str) -> LibEntry | None:
    return BY_NAME.get(name)


def footprints() -> dict[str, Footprint]:
    """nome -> Footprint, só nomes canônicos (aliases resolvem via `get`)."""
    return {e.name: e.fp for e in _ENTRIES}
