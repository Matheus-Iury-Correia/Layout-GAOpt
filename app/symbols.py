"""Banco de símbolos de esquemático (metadados; o desenho vive em web/js/symbols.js).
Cada símbolo diz quais papéis de pino tem e em que ordem os pads do footprint são associados quando os nomes não coincidem."""
from __future__ import annotations

from engine import library

SYMBOLS = {
    "resistor":  {"label": "Resistor", "roles": ["1", "2"]},
    "capacitor": {"label": "Capacitor", "roles": ["1", "2"]},
    "inductor":  {"label": "Indutor", "roles": ["1", "2"]},
    "diode":     {"label": "Diodo (pino 1 = catodo)", "roles": ["K", "A"]},
    "led":       {"label": "LED (pino 1 = catodo)", "roles": ["K", "A"]},
    "nmos":      {"label": "MOSFET canal N", "roles": ["G", "S", "D"]},
    "pmos":      {"label": "MOSFET canal P", "roles": ["G", "S", "D"]},
    "npn":       {"label": "Transistor NPN", "roles": ["B", "E", "C"]},
    "pnp":       {"label": "Transistor PNP", "roles": ["B", "E", "C"]},
    "ic":        {"label": "CI / caixa genérica", "roles": []},
}
STYLES = {"caixa": "Caixas (genérico)", "ansi": "Símbolos ANSI/IEEE", "iec": "Símbolos IEC"}
_PREFIX = {"R": "resistor", "C": "capacitor", "L": "inductor", "D": "diode", "Q": "nmos", "U": "ic", "T": "nmos"}


def default_symbol(ref: str, fp_name: str, pad_names: list[str]) -> str:
    """Prioridade: prefixo da referência (R, C, L, D, Q, U) → símbolo sugerido da biblioteca → caixa."""
    pref = ref.rstrip("0123456789_").rstrip("_ABCDEFGHIJKLMNOPQRSTUVWXYZ")[:1] or ref[:1]
    kind = _PREFIX.get(ref[:1].upper())
    e = library.get(fp_name)
    if kind is None and e is not None:
        kind = e.symbol
    if kind in ("nmos", "pmos") and set(pad_names) >= {"B", "E", "C"}:
        kind = "npn"
    if kind in ("resistor", "capacitor", "inductor", "diode", "led") and len(pad_names) != 2:
        kind = "ic"
    if kind in ("nmos", "pmos", "npn", "pnp") and len(pad_names) != 3 and not (len(pad_names) == 4 and "D" in pad_names):
        kind = "ic"
    del pref
    return kind or "ic"
