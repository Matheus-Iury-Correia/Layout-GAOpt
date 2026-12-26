"""Valida o formato de um brief de pesquisa (docs/pesquisa/P-xx-*.md). Uso: python tools/pesquisa_check.py <arquivo>...

Objetivo: forçar briefs curtos e checáveis, para que os agentes seguintes leiam só o Digest (economia de tokens).
Só stdlib. Sai com código 1 se algum arquivo falhar.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

MAX_LINHAS = 160
MAX_DIGEST = 25
MIN_FONTES = 3
SECOES = ("## Digest", "## Parâmetros", "## Fontes", "## Lacunas")
LEGADO = ("P-00", "P-01", "P-13")   # briefs anteriores à regra "decisões fechadas + casos de referência"
SECOES_IMPL = ("## Decisões fechadas", "## Casos de referência")
MAX_DECISOES, MAX_CASOS = 12, 8
COLUNAS = 6   # nome | valor placeholder | unidade | fonte | confiança | campo sugerido


def secao(texto: str, titulo: str) -> list[str]:
    """Linhas não vazias da seção que começa com `titulo` até o próximo '## '."""
    out, dentro = [], False
    for ln in texto.splitlines():
        if ln.startswith("## "):
            dentro = ln.startswith(titulo)
            continue
        if dentro and ln.strip():
            out.append(ln)
    return out


def checar(path: Path) -> list[str]:
    erros: list[str] = []
    texto = path.read_text(encoding="utf-8")
    if len(texto.splitlines()) > MAX_LINHAS:
        erros.append(f"mais de {MAX_LINHAS} linhas (resuma; detalhes vão nas fontes)")
    for s in SECOES:
        if s not in texto:
            erros.append(f"falta a seção '{s}'")
    if not path.name.startswith(LEGADO):
        for t in SECOES_IMPL:
            if t not in texto:
                erros.append(f"falta a seção '{t}' (o implementador não pode ter de escolher o que a pesquisa devia fechar)")
    if erros:
        return erros
    if not path.name.startswith(LEGADO):
        if len(secao(texto, "## Decisões fechadas")) > MAX_DECISOES:
            erros.append(f"Decisões fechadas com mais de {MAX_DECISOES} linhas")
        casos = [ln for ln in secao(texto, "## Casos de referência") if re.search(r"→|->", ln)]
        if not casos:
            erros.append("Casos de referência sem nenhuma linha 'entrada → saída esperada'")
        if len(casos) > MAX_CASOS:
            erros.append(f"Casos de referência com mais de {MAX_CASOS} linhas")
    if len(secao(texto, "## Digest")) > MAX_DIGEST:
        erros.append(f"Digest com mais de {MAX_DIGEST} linhas")
    if len(re.findall(r"https?://\S+", "\n".join(secao(texto, "## Fontes")))) < MIN_FONTES:
        erros.append(f"menos de {MIN_FONTES} fontes com URL")
    linhas = [ln for ln in secao(texto, "## Parâmetros") if ln.strip().startswith("|")]
    dados = [ln for ln in linhas if not re.match(r"^\|[\s:\-|]+\|$", ln.strip())][1:]   # tira cabeçalho e separador
    if not dados:
        erros.append("tabela de parâmetros vazia")
    for ln in dados:
        cols = [c.strip() for c in ln.strip().strip("|").split("|")]
        if len(cols) != COLUNAS:
            erros.append(f"linha da tabela com {len(cols)} colunas (esperado {COLUNAS}): {ln[:50]}")
        elif not cols[2] or not cols[3] or cols[4] not in ("A", "B", "C"):
            erros.append(f"parâmetro sem unidade/fonte/confiança A|B|C: {cols[0][:40]}")
    return erros


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    rc = 0
    for a in argv:
        e = checar(Path(a))
        print(("OK   " if not e else "FALHA") + f" {a}")
        for x in e:
            print("   -", x)
        rc |= bool(e)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
