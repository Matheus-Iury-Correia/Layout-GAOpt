"""Banco de símbolos de esquemático. A geometria vive em `data/symbols/<tipo>.json` (um arquivo por símbolo);
este módulo carrega, valida e mapeia pads do footprint → papéis do símbolo. O desenho é feito por web/js/symbols.js
a partir dos dados (sem código por símbolo). Unidades de geometria: 1 u = 10 mil (grade do esquemático = 10 u = 100 mil, ver P-13).

Formato do JSON: {kind,label,roles,canon,w,h,pins:[{role,x,y,side}],ref_anchor,val_anchor,prims:{ansi:[...],iec:[...]}}
primitivas: line p=[x1,y1,x2,y2] · rect p=[x,y,w,h] fill · circle p=[cx,cy,r] fill · poly p=[x1,y1,...] closed fill ·
path d=SVG · text p=[x,y] s size. `generic` marca caixas cujos pinos vêm da lista de pads (CI, conector)."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from engine import library

DATA = Path(__file__).resolve().parent.parent / "data" / "symbols"
SIDES = ("left", "right", "top", "bottom")
PRIM_KEYS = {"line": 4, "rect": 4, "circle": 3, "text": 2}
STYLES = {"caixa": "Caixas (genérico)", "ansi": "Símbolos ANSI/IEEE", "iec": "Símbolos IEC"}
_PREFIX = {"R": "resistor", "C": "capacitor", "L": "inductor", "D": "diode", "Q": "nmos", "U": "ic", "T": "nmos", "J": "connector", "P": "connector"}


def validate(d: dict) -> list[str]:
    """Lista de problemas da definição (vazia = ok). Usada ao carregar e nos testes."""
    er: list[str] = []
    for k in ("kind", "label", "roles", "canon", "w", "h", "pins", "prims"):
        if k not in d:
            er.append(f"falta '{k}'")
    if er:
        return er
    roles = [p.get("role") for p in d["pins"]]
    if len(set(roles)) != len(roles):
        er.append("papéis de pino repetidos")
    if sorted(map(str, roles)) != sorted(map(str, d["roles"])):
        er.append("roles diferente dos pinos")
    if sorted(map(str, d["canon"])) != sorted(map(str, d["roles"])):
        er.append("canon deve ser permutação de roles")
    for p in d["pins"]:
        if p.get("side") not in SIDES:
            er.append(f"pino {p.get('role')}: lado inválido")
        if not (0 <= p["x"] <= d["w"] and 0 <= p["y"] <= d["h"]):
            er.append(f"pino {p['role']} fora da caixa")
        if p["x"] % 5 or p["y"] % 5:
            er.append(f"pino {p['role']} fora da grade de 50 mil")
    if "ansi" not in d["prims"]:
        er.append("falta estilo ansi")
    for st, prims in d["prims"].items():
        if st not in ("ansi", "iec"):
            er.append(f"estilo desconhecido {st}")
        for pr in prims:
            t = pr.get("t")
            if t in ("poly",):
                if len(pr["p"]) < 4 or len(pr["p"]) % 2:
                    er.append(f"{st}: poly inválido")
            elif t == "path":
                if not pr.get("d"):
                    er.append(f"{st}: path vazio")
            elif t in PRIM_KEYS:
                if len(pr.get("p", [])) != PRIM_KEYS[t]:
                    er.append(f"{st}: {t} com número errado de coordenadas")
            else:
                er.append(f"{st}: primitiva desconhecida {t}")
    return er


@lru_cache(maxsize=1)
def _load() -> dict:
    out: dict = {}
    for f in sorted(DATA.glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        bad = validate(d)
        if bad or d["kind"] != f.stem:
            raise ValueError(f"símbolo {f.name} inválido: {bad or 'kind != nome do arquivo'}")
        out[d["kind"]] = d
    return out


SYMBOLS = {k: {"label": v["label"], "roles": list(v["roles"])} for k, v in _load().items()}


def get(kind: str) -> dict | None:
    return _load().get(kind)


def _ordered(pad_names: list[str]) -> list[str]:
    def key(s: str):
        return (0, int(s), "") if s.isdigit() else (1, 0, s)
    return sorted(pad_names, key=key)


def pin_map(kind: str, pad_names: list[str]) -> dict | None:
    """{papel: pad}. Por nome quando todos os papéis existem entre os pads (G/S/D…); senão pela ordem numérica dos pads na
    ordem canônica do símbolo (diodo 1=K; MOSFET 1,2,3=G,S,D; BJT 1,2,3=B,E,C). None se faltam pads."""
    d = get(kind)
    if d is None or d.get("generic"):
        return None
    roles = d["roles"]
    if all(r in pad_names for r in roles):
        return {r: r for r in roles}
    ordp = _ordered(pad_names)
    if len(ordp) < len(roles):
        return None
    return {r: ordp[i] for i, r in enumerate(d["canon"])}


def generic_def(kind: str, pad_names: list[str]) -> dict:
    """Caixa de CI/conector cujo tamanho cresce com o número de pinos (pinos a cada 100 mil, caixa em múltiplos da grade)."""
    base = get(kind)
    g = base["generic"]
    ordp = _ordered(pad_names)
    n = len(ordp)
    pl = g["pin_len"]
    if g["layout"] == "right":
        h = n * 10 + 10
        w = g["min_w"] + pl
        pins = [{"role": s, "pad": s, "x": w, "y": 10 + 10 * i, "side": "right"} for i, s in enumerate(ordp)]
        prims = [{"t": "rect", "p": [0, 0, g["min_w"], h], "fill": False}]
        return {**_head(base), "w": w, "h": h, "pins": pins, "prims": {"ansi": prims}, "ref_anchor": [w / 2, -6], "val_anchor": [w / 2, h + 8]}
    half = (n + 1) // 2
    h = half * 10 + 20
    w = g["min_w"]
    pins = [{"role": s, "pad": s, "x": 0 if i < half else w, "y": 15 + 10 * (i if i < half else i - half), "side": "left" if i < half else "right"}
            for i, s in enumerate(ordp)]
    prims = [{"t": "rect", "p": [pl // 2, 0, w - pl, h], "fill": False}]
    return {**_head(base), "w": w, "h": h, "pins": pins, "prims": {"ansi": prims}, "ref_anchor": [w / 2, -6], "val_anchor": [w / 2, h + 8]}


def _head(d: dict) -> dict:
    return {"kind": d["kind"], "label": d["label"], "roles": [], "canon": []}


def geometry(kind: str, pad_names: list[str]) -> dict | None:
    """Definição pronta para desenhar, com cada pino ligado a um pad (`pad`). None se não há símbolo para estes pads."""
    d = get(kind)
    if d is None:
        return None
    if d.get("generic"):
        return generic_def(kind, pad_names) if pad_names else None
    m = pin_map(kind, pad_names)
    if m is None:
        return None
    inv = {r: p for r, p in m.items()}
    return {k: d[k] for k in ("kind", "label", "w", "h", "prims", "ref_anchor", "val_anchor")} | {
        "pins": [{**p, "pad": inv[p["role"]]} for p in d["pins"]]}


def default_symbol(ref: str, fp_name: str, pad_names: list[str]) -> str:
    """Prioridade: prefixo da referência (R, C, L, D, Q, U, J) → símbolo sugerido da biblioteca → caixa."""
    kind = _PREFIX.get(ref[:1].upper())
    e = library.get(fp_name)
    if kind is None and e is not None:
        kind = e.symbol
    if kind in ("nmos", "pmos") and set(pad_names) >= {"B", "E", "C"}:
        kind = "npn"
    if kind == "ic" and set(pad_names) >= {"IN+", "IN-", "OUT"}:
        kind = "opamp"
    if kind in ("resistor", "capacitor", "inductor", "diode", "led") and len(pad_names) != 2:
        kind = "ic"
    if kind in ("nmos", "pmos", "npn", "pnp") and len(pad_names) != 3 and not (len(pad_names) == 4 and "D" in pad_names):
        kind = "ic"
    return kind or "ic"
