"""Consolida em memory/DECISOES.md as decisões declaradas nas atas, sem gastar tokens de nenhum agente.

O operário escreve UMA linha na própria ata (memory/atas/T-xxx.md):
    - Decisão: <ID> | <o que foi decidido> | <evidência>
Este script (determinístico, sem LLM) acrescenta a linha à tabela de DECISOES.md se o ID ainda não existir.
Uso: python tools/decisao.py consolidar     (idempotente; também roda dentro de tools/atualizar.py)
O operário nunca edita DECISOES.md (arquivo compartilhado: edições paralelas conflitariam e quebram o escopo).
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PADRAO = re.compile(r"^- Decisão:\s*([A-Za-z]+-\d+)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*$")


def pendentes(atas: Path, decisoes: Path) -> list[str]:
    """Linhas de tabela a acrescentar (ID ainda ausente em DECISOES.md)."""
    texto = decisoes.read_text(encoding="utf-8")
    existentes = set(re.findall(r"^\|\s*([A-Za-z]+-\d+)\s*\|", texto, flags=re.M))
    novas: list[str] = []
    for ata in sorted(atas.glob("T-*.md")):
        for ln in ata.read_text(encoding="utf-8").splitlines():
            m = PADRAO.match(ln)
            if m and m[1] not in existentes:
                existentes.add(m[1])
                dec, ev = (x.replace("|", "/") for x in (m[2], m[3]))
                novas.append(f"| {m[1]} | {dec} | {ev} ({ata.stem}) |")
    return novas


def consolidar(raiz: Path = ROOT) -> int:
    dec = raiz / "memory" / "DECISOES.md"
    novas = pendentes(raiz / "memory" / "atas", dec)
    if novas:
        base = dec.read_text(encoding="utf-8")
        dec.write_text(base.rstrip("\n") + "\n" + "\n".join(novas) + "\n", encoding="utf-8")
    return len(novas)


if __name__ == "__main__":
    if sys.argv[1:] != ["consolidar"]:
        print(__doc__)
        sys.exit(2)
    print(f"{consolidar()} decisão(ões) consolidada(s)")
