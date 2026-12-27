"""Catálogo de placas disponíveis na interface (sintéticas + importadas do KiCad)."""
from __future__ import annotations

from pathlib import Path

from engine.model import Board, Placement
from engine.synth import make_chain, make_halfbridge, make_inverter, make_shunt_diferencial, make_uart_isolada

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "runs"          # ignorado pelo git
UPLOADS = RUNS / "uploads"

_BUILTIN = {
    "halfbridge": ("Meia-ponte (10 peças)", make_halfbridge),
    "inverter": ("Inversor trifásico (35 peças)", make_inverter),
    "chain6": ("Cadeia de 6 (teste)", lambda: make_chain(6)),
    "chain20": ("Cadeia de 20 (estresse)", lambda: make_chain(20)),
    "uart_isolada": ("UART isolada SELV com 2 optos (16 peças)", make_uart_isolada),
    "shunt_diferencial": ("Shunt 0R com amp-op diferencial (9 peças)", make_shunt_diferencial),
}


def listing() -> list[dict]:
    out = [{"id": k, "name": v[0], "source": "sintética"} for k, v in _BUILTIN.items()]
    if UPLOADS.exists():
        for f in sorted(UPLOADS.glob("*.kicad_pcb")):
            out.append({"id": f"kicad:{f.name}", "name": f.stem, "source": "KiCad"})
    return out


def load(board_id: str) -> tuple[Board, dict[str, Placement]]:
    if board_id in _BUILTIN:
        return _BUILTIN[board_id][1]()
    if board_id.startswith("kicad:"):
        from engine.fenolite_io import load_kicad_board
        name = Path(board_id[6:]).name
        imp = load_kicad_board(UPLOADS / name)
        return imp.board, imp.initial
    raise KeyError(board_id)
