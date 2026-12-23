"""Resumo compacto do estado do projeto ("atualize-se do projeto"): ~60 linhas em vez de ler o repositório.
Uso: python tools/atualizar.py [--desde <commit>] [--base origin/develop]
Faz `git fetch` (se houver remoto), lista commits novos, tarefas e seus estados, atas recentes e escalonamentos.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import ROOT, load_task  # noqa: E402
from decisao import consolidar  # noqa: E402
from memoria import faltando  # noqa: E402


def sh(*cmd: str) -> str:
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    return (p.stdout or "").strip()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="origin/develop")
    ap.add_argument("--desde", default="HEAD")
    a = ap.parse_args()
    subprocess.run(["git", "fetch", "-q"], cwd=ROOT, capture_output=True)
    n = consolidar()
    if n:
        print(f"== {n} decisão(ões) das atas acrescentada(s) a memory/DECISOES.md (commitar junto)")
    print("== commits novos em", a.base, "desde", a.desde)
    print(sh("git", "log", "--oneline", f"{a.desde}..{a.base}", "-n", "25") or "(nenhum)")
    print("== tarefas (id | tier | estado pela ata | depende)")
    atas = {p.stem: p for p in (ROOT / "memory" / "atas").glob("T-*.md")}
    for f in sorted((ROOT / "tasks").glob("T-*.yaml")):
        try:
            t = load_task(f.stem)
        except Exception as e:  # contrato inválido também é informação
            print(f"{f.stem} | contrato inválido: {e}")
            continue
        res = "sem ata"
        if f.stem in atas:
            res = next((ln.split(":", 1)[1].strip() for ln in atas[f.stem].read_text(encoding="utf-8").splitlines() if ln.startswith("- Resultado")), "ata sem resultado")
        print(f"{f.stem} | {t.get('tier')} | {res[:40]} | {','.join(t.get('depends_on') or []) or '-'}")
    falta = faltando()
    print(f"== ai-memory: {len(falta)} ata(s) sem registro completo (python tools/memoria.py pendentes; reenviar/marcar)")
    if falta:
        print("   " + ", ".join(f"{t}[{'+'.join(i)}]" for t, i in falta[:20]) + (" ..." if len(falta) > 20 else ""))
    print("== escalonamentos recentes")
    print("\n".join(sh("tail", "-n", "5", str(ROOT / "memory" / "ESCALONAMENTOS.md")).splitlines()))
    print("== últimas decisões (DECISOES.md)")
    print("\n".join(ln[:140] for ln in sh("tail", "-n", "4", str(ROOT / "memory" / "DECISOES.md")).splitlines()))
    print("== leia a seguir: memory/INDEX.md, AGENTS.md (regras), atas novas listadas acima")
    return 0


if __name__ == "__main__":
    sys.exit(main())
