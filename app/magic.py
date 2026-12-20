"""“Botão mágico” do esquemático: completa SIMETRIAS que o engenheiro esqueceu.

Ideia (parecida com repetir canais/rooms do Altium ou o Replicate Layout do KiCad, mas aplicada à NETLIST editada):
1. Na placa ORIGINAL acha componentes **gêmeos** (mesmo footprint e mesma vizinhança de sinal — ex.: Q1/Q2, RG1/RG2, ou as 3 fases
   do inversor), por refinamento de cores (Weisfeiler–Lehman, 2 rodadas). Pinos de potência/plano são ignorados na comparação
   (Q1 liga em VIN/SW, Q2 em SW/GND, e mesmo assim são gêmeos).
2. Os componentes NOVOS (ou religados) da edição formam grupos ligados entre si por redes de sinal. Para cada grupo acha as
   âncoras (componentes antigos nas mesmas redes de sinal) e constrói o mapa de redes φ entre cada âncora e seu gêmeo
   (GHQ→GLQ, SW→GND ...).
3. Se o espelho do grupo (mesmo footprint, redes φ) ainda NÃO existe, sugere adicioná-lo. Redes internas ao grupo ganham
   nome novo; redes globais (plano/potência) sem mapa ficam iguais. Na dúvida (redes ambíguas), não sugere: só propõe o que é seguro.
Nunca altera nada sozinho: devolve sugestões; a interface aplica as escolhidas como edição normal de netlist."""
from __future__ import annotations

import itertools

from engine.model import Board

MAX_TWINS = 7
SYM_FP = "RCL"      # footprints de 2 pads simétricos (pads podem estar trocados no espelho)


def _is_local(board: Board, net) -> bool:
    return (not net.plane) and net.cls == board.rules.default_class


def twin_groups(board: Board) -> dict[str, list[str]]:
    """ref -> refs gêmeos (sem ele mesmo), pela cor WL de vizinhança de sinal."""
    nets = {n.name: n for n in board.nets}
    pin_net = {(r, p): n.name for n in board.nets for r, p in n.pins}
    intern: dict = {}

    def cid(x):
        return intern.setdefault(x, len(intern))

    ncol = {n: cid(("S" if _is_local(board, nets[n]) else "P")) for n in nets}
    ccol = {c.ref: cid(c.fp.name) for c in board.components}
    for _ in range(2):
        new_n = {}
        for n in board.nets:
            new_n[n.name] = cid((ncol[n.name], tuple(sorted(ccol[r] for r, _ in n.pins))))
        new_c = {}
        for c in board.components:
            sig = []
            for pd in c.fp.pads:
                nn = pin_net.get((c.ref, pd.name))
                if nn is None:
                    sig.append((pd.name, -1))
                elif _is_local(board, nets[nn]):
                    sig.append((pd.name, ncol[nn]))
                else:
                    sig.append((pd.name, -2))
            new_c[c.ref] = cid((c.fp.name, tuple(sorted(sig))))
        ncol, ccol = new_n, new_c
    by: dict[int, list[str]] = {}
    for r, col in ccol.items():
        by.setdefault(col, []).append(r)
    out = {}
    for refs in by.values():
        if 2 <= len(refs) <= MAX_TWINS + 1:
            for r in refs:
                out[r] = [x for x in refs if x != r]
    return out


def _new_ref(y: str, a: str, a2: str, used: set[str]) -> str:
    p = 0
    while p < min(len(a), len(a2)) and a[p] == a2[p]:
        p += 1
    sa, sb = a[p:], a2[p:]
    if sa and y.endswith(sa) and y[: -len(sa)] + sb not in used:
        return y[: -len(sa)] + sb
    stem = y.rstrip("0123456789") or y
    k = 1
    while f"{stem}{k}" in used:
        k += 1
    return f"{stem}{k}"


def suggest(base: Board, edited: Board) -> list[dict]:
    twins_all = twin_groups(base)
    exist = {c.ref for c in edited.components}
    twins = {r: [t for t in ts if t in exist] for r, ts in twins_all.items() if r in exist}
    twins = {r: ts for r, ts in twins.items() if ts}
    old = {c.ref: (c.fp.name, tuple(sorted((p.name, n) for p in c.fp.pads for n in [next((x.name for x in base.nets if (c.ref, p.name) in x.pins), None)]))) for c in base.components}
    nets = {n.name: n for n in edited.nets}
    pin_net = {(r, p): n.name for n in edited.nets for r, p in n.pins}
    comp = {c.ref: c for c in edited.components}

    def sig(c):
        return (c.fp.name, tuple(sorted((p.name, pin_net.get((c.ref, p.name))) for p in c.fp.pads)))

    cand = {c.ref for c in edited.components if c.ref not in old or old[c.ref] != sig(c)}
    # só componentes sem gêmeo são candidatos (os que têm gêmeo já são pares)
    cand = {r for r in cand if r not in twins}
    if not cand:
        return []
    comps_on = {n.name: sorted({r for r, _ in n.pins}) for n in edited.nets}
    # grupos de candidatos ligados por redes locais de sinal
    parent = {r: r for r in cand}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for n in edited.nets:
        if _is_local(edited, n):
            cs = [r for r in comps_on[n.name] if r in cand]
            for a, b in zip(cs, cs[1:]):
                parent[find(a)] = find(b)
    groups: dict[str, list[str]] = {}
    for r in sorted(cand):
        groups.setdefault(find(r), []).append(r)

    out: list[dict] = []
    used = set(exist)
    for gi, members in enumerate(groups.values()):
        gset = set(members)
        gnets = {pin_net[(r, p.name)] for r in members for p in comp[r].fp.pads if (r, p.name) in pin_net}
        sig_nets = [n for n in gnets if _is_local(edited, nets[n])]
        share: dict[str, int] = {}
        for n in sig_nets:
            for r in comps_on[n]:
                if r not in gset and r in twins:
                    share[r] = share.get(r, 0) + 1
        if not share:
            continue
        anchors = sorted(share, key=lambda r: (-share[r], r))
        prim = anchors[0]
        for a2 in twins[prim][:MAX_TWINS]:
            phi: dict[str, str] = {}
            bad: set[str] = set()
            for anc in anchors:
                tw = [t for t in twins[anc] if t == a2 or set(_nets_of(edited, pin_net, t)) & set(_nets_of(edited, pin_net, a2)) or anc == prim and t == a2]
                if anc != prim:
                    tw = [t for t in twins[anc] if set(_nets_of(edited, pin_net, t)) & set(_nets_of(edited, pin_net, a2))]
                    if len(tw) != 1:
                        continue
                else:
                    tw = [a2]
                b2 = tw[0]
                for pd in comp[anc].fp.pads:
                    n1, n2 = pin_net.get((anc, pd.name)), pin_net.get((b2, pd.name))
                    if n1 and n2:
                        if phi.get(n1, n2) != n2:
                            bad.add(n1)
                        phi[n1] = n2
            internal: dict[str, str] = {}
            ok, adds, why_nets, ipins = True, [], [], {}
            for y in members:
                pins = {}
                for pd in comp[y].fp.pads:
                    n = pin_net.get((y, pd.name))
                    if n is None:
                        continue
                    if n in bad:
                        ok = False
                    elif n in phi:
                        pins[pd.name] = phi[n]
                    elif not _is_local(edited, nets[n]):
                        pins[pd.name] = n
                    elif all(r in gset for r, _ in nets[n].pins):
                        pins[pd.name] = internal.setdefault(n, f"{n}_{a2}")
                        ipins.setdefault(y, {})[pd.name] = (n, len(nets[n].pins))
                    else:
                        ok = False     # rede de sinal sem correspondente: ambíguo
                adds.append((y, pins))
            if not ok:
                continue
            changed = [(y, pins) for y, pins in adds
                       if not all(pins.get(p.name) == pin_net.get((y, p.name)) for p in comp[y].fp.pads)]
            if not changed or _group_exists(edited, nets, pin_net, comp, changed, ipins, gset):
                continue
            fresh = changed
            refmap = {}
            for y, _ in fresh:
                refmap[y] = _new_ref(y, prim, a2, used)
                used.add(refmap[y])
            out.append({
                "id": f"mirror:{'+'.join(members)}>{a2}",
                "title": f"Espelhar {', '.join(y for y, _ in fresh)} em {a2}",
                "why": f"{', '.join(members)} liga {prim}, e {prim}↔{a2} são gêmeos (mesmo footprint e vizinhança); "
                       f"mapa de redes: " + ", ".join(f"{k}→{v}" for k, v in phi.items() if k in gnets and k != v) + ".",
                "anchors": [prim, a2],
                "add": [{"ref": refmap[y], "footprint": comp[y].fp.name, "pins": pins} for y, pins in fresh],
            })
    return out


def _nets_of(board, pin_net, ref):
    return {n for (r, _), n in pin_net.items() if r == ref}


def _options(board, nets, pin_net, fp, pins, internal, exclude):
    """Componentes existentes que já fazem o papel do espelho: [(ref, {rede_interna_original: rede_encontrada})]."""
    names = [p.name for p in fp.pads]
    swaps = [dict(zip(names, names))]
    if fp.name[:1] in SYM_FP and len(names) == 2:
        swaps.append({names[0]: names[1], names[1]: names[0]})
    out = []
    for c in board.components:
        if c.ref in exclude or c.fp.name != fp.name:
            continue
        for sw in swaps:
            bind, ok = {}, True
            for p in names:
                got = pin_net.get((c.ref, sw[p]))
                if p not in pins:
                    ok &= got is None
                elif p in internal:                       # rede interna: só a forma importa (local, mesmo grau)
                    ok &= got is not None and _is_local(board, nets[got]) and len(nets[got].pins) == internal[p][1]
                    if ok and bind.setdefault(internal[p][0], got) != got:
                        ok = False
                else:
                    ok &= got == pins[p]
            if ok:
                out.append((c.ref, bind))
    return out


def _group_exists(board, nets, pin_net, comp, changed, ipins, gset) -> bool:
    opts = [_options(board, nets, pin_net, comp[y].fp, pins, ipins.get(y, {}), gset) for y, pins in changed]
    if any(not o for o in opts):
        return False
    for combo in itertools.product(*opts):
        if len({z for z, _ in combo}) < len(combo):
            continue
        bind: dict = {}
        if all(bind.setdefault(k, v) == v for _, bd in combo for k, v in bd.items()):
            return True
    return False


def _pin_ok(board, nets, got, want, ideg):
    if ideg is None:                       # rede nomeada: precisa ser a mesma
        return got == want
    return got is not None and _is_local(board, nets[got]) and len(nets[got].pins) == ideg   # rede interna: só a forma importa


__all__ = ["suggest", "twin_groups", "itertools"]
