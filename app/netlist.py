"""Edição da netlist por cenário (tabela/esquemático na interface). Regra R-06 revisada (R-11): a netlist não muda
DURANTE uma execução; o cenário pode carregar uma edição explícita (remover/adicionar componentes, religar pinos,
travar/destravar), registrada junto com o hash antes/depois, e cada edição gera uma nova otimização.

Formato da edição (JSON):
  {"remove": ["C1"],
   "add": [{"ref": "R9", "footprint": "0603", "pins": {"1": "VIN", "2": "SW"}}],
   "connect": [{"ref": "R1", "pad": "1", "net": "NOVA"}],      # net "" desconecta o pino
   "lock": ["U1"], "unlock": ["J1"],
   "place": [{"ref": "C9", "x": 12.5, "y": 8.0, "rot": 90}],       # posição inicial (mm) escolhida arrastando no layout
   "symbols": {"Q1": "nmos"}}                                      # só apresentação do esquemático (não entra no hash)
Ordem de aplicação: remove → add → connect → unlock → place → lock (posicionar e travar na mesma edição).
`notes` {ref: motivo} é só apresentação (≤300 caracteres; fora do hash). `values` {ref: valor} e `mpn` {ref: código do fabricante}
também são só apresentação (≤60 caracteres; fora do hash e de `is_empty`). Nunca altera o objeto recebido."""
from __future__ import annotations

import dataclasses

from app import symbols as SYM
from engine import library
from engine.model import Board, Component, Net, Placement, mm, netlist_hash, validate_board

EDIT_KEYS = ("remove", "add", "connect", "lock", "unlock", "place")


def is_empty(edit: dict | None) -> bool:
    return not edit or not any(edit.get(k) for k in EDIT_KEYS)


def footprints(board: Board) -> dict:
    """Footprints disponíveis: os da própria placa (têm prioridade) + biblioteca SMT padrão."""
    lib = dict(library.footprints())
    lib.update({c.fp.name: c.fp for c in board.components})
    for e in library.entries():                       # aliases (ex.: R0603 → 0603) resolvem para o canônico
        for a in e.aliases:
            lib.setdefault(a, e.fp)
    return lib


def apply_netlist(board: Board, initial: dict, edit: dict | None):
    """(nova placa, novo `initial`, relatório). Levanta ValueError com mensagem clara em edição inválida."""
    rep = {"removed": [], "added": [], "dropped_nets": [], "created_nets": [], "warnings": [], "frozen": [],
           "hash_before": netlist_hash(board), "hash_after": None}
    initial = dict(initial)
    if is_empty(edit):
        rep["hash_after"] = rep["hash_before"]
        return board, initial, rep
    comps = {c.ref: c for c in board.components}
    order = [c.ref for c in board.components]
    pins: dict[tuple[str, str], str] = {(r, p): n.name for n in board.nets for r, p in n.pins}
    for ref in edit.get("remove") or []:
        if ref not in comps:
            raise ValueError(f"remover: componente {ref} inexistente")
        del comps[ref]
        order.remove(ref)
        initial.pop(ref, None)
        for k in [k for k in pins if k[0] == ref]:
            del pins[k]
        rep["removed"].append(ref)

    lib = footprints(board)
    region = board.region
    for k, a in enumerate(edit.get("add") or []):
        ref, fpn = str(a.get("ref", "")).strip(), a.get("footprint")
        if not ref or ref in comps:
            raise ValueError(f"adicionar: ref '{ref}' vazio ou já existe")
        if fpn not in lib:
            raise ValueError(f"adicionar {ref}: footprint '{fpn}' não existe na biblioteca da placa ({', '.join(sorted(lib))})")
        fp = lib[fpn]
        if any(p.thru for p in fp.pads):
            raise ValueError(f"adicionar {ref}: footprint '{fpn}' tem pads passantes (só SMD no TOP pode ser movido pelo GA)")
        padn = {p.name for p in fp.pads}
        for pn, net in (a.get("pins") or {}).items():
            if pn not in padn:
                raise ValueError(f"adicionar {ref}: pad {pn} inexistente em {fpn}")
            if net:
                pins[(ref, pn)] = net
        comps[ref] = Component(ref, fp, None)
        order.append(ref)
        step = 3_000_000
        initial[ref] = Placement(region.x0 + step * (1 + k % 5), region.y0 + step * (1 + k // 5), 0, 0)
        rep["added"].append(ref)

    for cn in edit.get("connect") or []:
        ref, pad, net = cn.get("ref"), str(cn.get("pad")), cn.get("net", "")
        if ref not in comps:
            raise ValueError(f"religar: componente {ref} inexistente")
        if pad not in {p.name for p in comps[ref].fp.pads}:
            raise ValueError(f"religar: pad {ref}.{pad} inexistente")
        if net:
            pins[(ref, pad)] = net
        else:
            pins.pop((ref, pad), None)

    for ref in edit.get("unlock") or []:
        if ref not in comps:
            raise ValueError(f"destravar: componente {ref} inexistente")
        c = comps[ref]
        if c.fixed is not None:
            if c.fixed.layer != 0 or any(pd.thru for pd in c.fp.pads):
                raise ValueError(f"destravar {ref}: só SMD no TOP pode ser movido")
            initial[ref] = c.fixed
            comps[ref] = dataclasses.replace(c, fixed=None)

    for pl in edit.get("place") or []:
        ref = pl.get("ref")
        if ref not in comps:
            raise ValueError(f"posicionar: componente {ref} inexistente")
        if comps[ref].fixed is not None:
            raise ValueError(f"posicionar {ref}: componente travado (destrave antes)")
        rot = int(pl.get("rot", 0)) % 360
        if rot not in (0, 90, 180, 270):
            raise ValueError(f"posicionar {ref}: rotação {rot} inválida (use 0/90/180/270)")
        x, y = mm(float(pl["x"])), mm(float(pl["y"]))
        if not (region.x0 <= x <= region.x1 and region.y0 <= y <= region.y1):
            rep["warnings"].append(f"{ref} posicionado fora da região da placa; o GA vai movê-lo")
        initial[ref] = Placement(x, y, rot, 0)

    for ref in edit.get("lock") or []:
        if ref not in comps:
            raise ValueError(f"travar: componente {ref} inexistente")
        p = initial.get(ref)
        if comps[ref].fixed is None:
            if p is None:
                raise ValueError(f"travar {ref}: sem posição inicial para fixar")
            comps[ref] = dataclasses.replace(comps[ref], fixed=p)
    notes = {r: str(t)[:300] for r, t in (edit.get("notes") or {}).items() if r in comps and str(t).strip()}
    rep["frozen"] = [{"ref": r, "note": notes.get(r, "")} for r in order if comps[r].fixed is not None]

    # reconstrói as nets (mantém classe/plano das existentes; novas usam a classe padrão)
    by_net: dict[str, list[tuple[str, str]]] = {}
    for (r, p), n in pins.items():
        by_net.setdefault(n, []).append((r, p))
    new_nets = []
    for n in board.nets:                      # ordem original estável
        ps = tuple(sorted(by_net.pop(n.name, [])))
        if len(ps) == 0 or (len(ps) == 1 and not n.plane):
            if ps or n.pins:
                rep["dropped_nets"].append(n.name)
                if ps:
                    rep["warnings"].append(f"rede {n.name} ficou com 1 pino ({ps[0][0]}.{ps[0][1]}): removida")
            continue
        new_nets.append(Net(n.name, n.cls, ps, n.plane))
    for name in sorted(by_net):
        ps = tuple(sorted(by_net[name]))
        if len(ps) < 2:
            rep["warnings"].append(f"rede nova {name} com 1 pino: ignorada")
            continue
        new_nets.append(Net(name, board.rules.default_class, ps, False))
        rep["created_nets"].append(name)
    keep = {n.name for n in new_nets}
    out = dataclasses.replace(
        board, components=tuple(comps[r] for r in order), nets=tuple(new_nets),
        hot_nets=tuple(h for h in board.hot_nets if h in keep))
    if not out.movable:
        raise ValueError("nenhum componente móvel restou: não há o que otimizar")
    errs = validate_board(out)
    if errs:
        raise ValueError("; ".join(errs[:3]))
    rep["hash_after"] = netlist_hash(out)
    return out, {r: p for r, p in initial.items() if r in comps}, rep


def netlist_json(board: Board, symbols: dict | None = None, notes: dict | None = None,
                 values: dict | None = None, mpn: dict | None = None) -> dict:
    """Estado da netlist para a tabela e o esquemático (`symbols` = trocas de símbolo escolhidas pelo usuário;
    `values`/`mpn` = valor e código do fabricante, só apresentação)."""
    nm = {(r, p): n.name for n in board.nets for r, p in n.pins}
    symbols, values, mpn = symbols or {}, values or {}, mpn or {}
    comps = []
    for c in board.components:
        pads = [p.name for p in c.fp.pads]
        kind = symbols.get(c.ref) if symbols.get(c.ref) in SYM.SYMBOLS else SYM.default_symbol(c.ref, c.fp.name, pads)
        comps.append({"ref": c.ref, "fp": c.fp.name, "fixed": c.fixed is not None, "note": str((notes or {}).get(c.ref, ""))[:300],
                      "symbol": kind, "geom": SYM.geometry(kind, pads),
                      "value": str(values.get(c.ref, ""))[:60], "mpn": str(mpn.get(c.ref, ""))[:60],
                      "pins": [{"pad": p.name, "net": nm.get((c.ref, p.name), ""), "thru": p.thru} for p in c.fp.pads]})
    return {
        "components": comps,
        "symbol_kinds": {k: v["label"] for k, v in SYM.SYMBOLS.items()}, "symbol_styles": SYM.STYLES,
        "nets": [{"name": n.name, "cls": n.cls, "plane": bool(n.plane), "pins": [list(x) for x in n.pins]} for n in board.nets],
        "footprints": _fp_list(board),
    }


def _fp_list(board: Board) -> list[dict]:
    """Footprints para o formulário de adicionar: os da placa (primeiro) e a biblioteca SMT."""
    out: dict[str, dict] = {}
    for c in board.components:
        e = library.get(c.fp.name)
        out.setdefault(c.fp.name, {"name": c.fp.name, "pads": [p.name for p in c.fp.pads], "thru": any(p.thru for p in c.fp.pads),
                                   "family": e.family if e else "placa", "desc": e.desc if e else "footprint desta placa", "source": "placa"})
    for e in library.entries():
        out.setdefault(e.name, {"name": e.name, "pads": [p.name for p in e.fp.pads], "thru": False, "family": e.family,
                                "desc": e.desc, "source": "biblioteca"})
    return list(out.values())
