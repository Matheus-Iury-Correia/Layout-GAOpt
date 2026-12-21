"""Monta o bloco de memória enxuto para um agente: só os Digests pedidos (docs/pesquisa) + decisões relacionadas.
Uso: python tools/memo.py P-01 P-03 [--termo palavra] [--max-tokens 3500]

Funciona offline (lê os arquivos versionados). É o fallback do `ai-memory`: as mesmas páginas existem lá como
OKF (ver docs/pesquisa/README.md). Estimativa de tokens: ~4 caracteres por token. Respeita o teto do ADR-007:
até 5 trechos, 3500 tokens; se estourar, corta o fim do último trecho.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
MAX_TRECHOS = 5


def digest(path: Path) -> str:
    out, dentro = [], False
    for ln in path.read_text(encoding="utf-8").splitlines():
        if ln.startswith("## "):
            dentro = ln.startswith("## Digest")
            continue
        if dentro and ln.strip():
            out.append(ln)
    return "\n".join(out)


def decisoes(termo: str, limite: int = 3) -> list[str]:
    f = RAIZ / "memory" / "DECISOES.md"
    if not termo or not f.exists():
        return []
    achou = [ln for ln in f.read_text(encoding="utf-8").splitlines() if termo.lower() in ln.lower() and ln.startswith("|")]
    return achou[:limite]


def montar(ids: list[str], termo: str = "", max_tokens: int = 3500) -> str:
    trechos: list[str] = []
    for i in ids:
        achados = sorted((RAIZ / "docs" / "pesquisa").glob(f"{i}-*.md"))
        if achados:
            trechos.append(f"[{i}] {achados[0].stem}\n{digest(achados[0])}")
        else:
            trechos.append(f"[{i}] (brief inexistente)")
    trechos += [f"[DECISOES] {d}" for d in decisoes(termo)]
    trechos = trechos[:MAX_TRECHOS]
    teto, out = max_tokens * 4, []
    for t in trechos:
        if sum(map(len, out)) + len(t) > teto:
            t = t[: max(0, teto - sum(map(len, out)))]
        if t:
            out.append(t)
    return "\n\n".join(out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--termo", default="")
    ap.add_argument("--max-tokens", type=int, default=3500)
    a = ap.parse_args()
    sys.stdout.write(montar(a.ids, a.termo, a.max_tokens) + "\n")
