#!/usr/bin/env python3
"""Verificador do repositório. Saída CURTA, pensada para economizar tokens de agentes.

Uso:
    python tools/verify.py                       # lint + suíte completa (em blocos paralelos)
    python tools/verify.py --task T-001          # + escopo do contrato + comandos de aceitação
    python tools/verify.py --task T-001 --quick  # sem a suíte completa
    python tools/verify.py --jobs 1              # suíte em sequência (mesma cobertura)
    python tools/verify.py --fail-fast           # para na primeira etapa falha e não roda a suíte
    python tools/verify.py --max-lines 60        # mais detalhe nas falhas

Saída final: "VERIFY: PASS" (exit 0) ou "VERIFY: FAIL" (exit 1).
A saída completa da última falha fica em .agent_state/last_failure.txt (usada pelo breaker).

Notas:
- A suíte é dividida em blocos (`suite_shards`) rodados em processos separados. O bloco "resto"
  pega todo arquivo de teste novo, então nada deixa de rodar por esquecimento.
- Comandos de aceitação que apontam só para `tests/` (ou o próprio ruff) já estão cobertos pela
  suíte/lint completos e não são executados de novo.
"""
from __future__ import annotations

import argparse
import re
import shlex
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from fnmatch import fnmatch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import ROOT, load_task, state_dir, tail  # noqa: E402

ALWAYS_ALLOWED = ("memory/atas/*", "memory/ESCALONAMENTOS.md", "memory/memoria/*")

# Blocos da suíte: os testes mais longos ficam isolados para o paralelismo ser equilibrado.
# Medido com 16 CPUs: ~335 s em série; com estes blocos o tempo de parede cai para a duração do maior.
BIG_CASE = "tests/test_cases.py::test_case[nl-inversor-remove-fase]"
HEAVY_FILES = ("tests/test_cases.py", "tests/test_app.py", "tests/test_engine.py", "tests/test_diag.py")
RUFF_CMD = ["python", "-m", "ruff", "check", "."]


def run(cmd: list[str], timeout: int = 900) -> tuple[int, str]:
    try:
        p = subprocess.run(
            cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout
        )
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired:
        return 124, f"TIMEOUT após {timeout}s: {' '.join(cmd)}"
    except FileNotFoundError as exc:
        return 127, f"comando não encontrado: {exc}"


def summarize_pytest(out: str, max_lines: int) -> str:
    """Resumo curto: linhas FAILED/ERROR, linhas 'E ' (causa) e a linha final."""
    lines = out.splitlines()
    picked: list[str] = []
    for ln in lines:
        if ln.startswith(("FAILED", "ERROR")) or ln.startswith("E  "):
            if not picked or picked[-1] != ln.rstrip():  # evita linhas repetidas seguidas
                picked.append(ln.rstrip())
    final = next(
        (ln for ln in reversed(lines) if " passed" in ln or " failed" in ln or "error" in ln.lower()),
        "",
    )
    body = picked[: max(max_lines - 1, 1)]
    if len(picked) > len(body):
        body.append(f"... (+{len(picked) - len(body)} linhas; veja .agent_state/last_failure.txt)")
    if final:
        body.append(final.strip("= ").strip())
    return "\n".join("   " + b for b in body)


def changed_files(base: str) -> tuple[list[str] | None, str]:
    """Arquivos alterados em relação a `base` (commits + working tree + não rastreados)."""
    code, _ = run(["git", "rev-parse", "--is-inside-work-tree"], 30)
    if code != 0:
        return None, "não é repositório git"
    names: set[str] = set()
    cmds = [
        ["git", "diff", "--name-only", "HEAD"],
        ["git", "ls-files", "--others", "--exclude-standard"],
    ]
    has_base, _ = run(["git", "rev-parse", "--verify", "--quiet", base], 30)
    if has_base == 0:
        cmds.append(["git", "diff", "--name-only", f"{base}...HEAD"])
    for c in cmds:
        code, out = run(c, 60)
        if code == 0:
            # `run` mistura stderr; avisos do git (ex.: "warning: LF will be replaced by CRLF") não são arquivos
            names.update(x.strip() for x in out.splitlines() if x.strip() and not x.startswith("warning:"))
    return sorted(names), ("base=" + base if has_base == 0 else "sem branch base; só working tree")


def check_scope(task: dict, base: str) -> tuple[bool, str, str]:
    files, note = changed_files(base)
    if files is None:
        return True, f"escopo: SKIP ({note})", ""
    allowed = list(task["files_allowed"]) + list(ALWAYS_ALLOWED)
    forbidden = list(task["forbidden"])
    bad = []
    for f in files:
        if any(fnmatch(f, pat) for pat in forbidden) or not any(fnmatch(f, pat) for pat in allowed):
            bad.append(f)
    if bad:
        detail = "\n".join(f"   fora do escopo: {b}" for b in bad[:20])
        return False, f"escopo: {len(bad)} arquivo(s) fora de files_allowed ({note})", detail
    return True, f"escopo: {len(files)} arquivo(s) alterado(s), todos permitidos ({note})", ""


def acceptance_cmd(entry: str) -> list[str] | None:
    parts = shlex.split(entry)
    if not parts:
        return None
    if parts[0] == "pytest":
        return [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *parts[1:]]
    if parts[0] == "python":
        return [sys.executable, *parts[1:]]
    return None


def covered_by_stage(entry: str, suite_will_run: bool, lint_ran: bool) -> str | None:
    """Motivo pelo qual o comando de aceitação já é garantido por outra etapa, ou None.

    - `python -m ruff check .` é idêntico ao lint: roda uma vez só.
    - `pytest <caminhos em tests/>` é um subconjunto da suíte completa: se a suíte roda, não repete.
    """
    parts = shlex.split(entry)
    if lint_ran and parts == RUFF_CMD:
        return "coberta pelo lint"
    if parts[:3] == ["python", "-m", "pytest"]:
        pytest_args = parts[3:]
    elif parts and parts[0] == "pytest":
        pytest_args = parts[1:]
    else:
        return None
    if suite_will_run:
        paths = [t for t in pytest_args if not t.startswith("-") and (t.endswith(".py") or "/" in t or t == "tests")]
        if paths and all(p.startswith("tests") for p in paths):
            return "coberta pela suíte completa"
    return None


def suite_shards() -> list[list[str]]:
    """Argumentos de pytest de cada bloco. Juntos cobrem `tests/` sem sobreposição relevante."""
    return [
        [BIG_CASE],
        ["tests/test_cases.py", f"--deselect={BIG_CASE}"],
        ["tests/test_app.py"],
        ["tests/test_engine.py", "tests/test_diag.py"],
        ["tests", *[f"--ignore={f}" for f in HEAVY_FILES]],  # resto: qualquer arquivo novo cai aqui
    ]


def run_suite(jobs: int, fail_fast: bool, max_lines: int) -> tuple[bool, str, list[str]]:
    """Roda os blocos da suíte (até `jobs` ao mesmo tempo). Devolve (ok, mensagem, falhas)."""
    shards = suite_shards()
    cmds = [[sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *(["-x"] if fail_fast else []), *s]
            for s in shards]
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=max(1, jobs)) as ex:
        outs = list(ex.map(lambda c: run(c), cmds))
    wall = time.time() - t0

    raw: list[str] = []
    passed = 0
    failed_shards: list[int] = []
    for i, (code, out) in enumerate(outs):
        if code != 0:
            failed_shards.append(i)
            raw.append(f"== suíte, bloco {i + 1}/{len(shards)} ({' '.join(shards[i])}) ==\n" + out)
            continue
        m = re.findall(r"(\d+) passed", out)
        passed += int(m[-1]) if m else 0

    if not failed_shards:
        return True, f"suíte completa ({len(shards)} blocos, {wall:.0f}s): {passed} passed", []

    print(f"[FAIL] suíte completa ({len(failed_shards)}/{len(shards)} bloco(s) com falha)")
    for i in failed_shards:
        code, out = outs[i]
        if "No module named pytest" in out:
            print("   pytest não instalado (pip install -e .[dev])")
            break
        if code == 5:
            print(f"   bloco {i + 1}: nenhum teste coletado")
            continue
        print(f"   bloco {i + 1}: {' '.join(shards[i])}")
        print(summarize_pytest(out, max_lines))
    return False, "suíte completa", raw


def aviso_memoria(task_id: str) -> None:
    """Avisos (não reprovam) para não deixar a ata ou o registro no ai-memory passarem em silêncio."""
    if not (ROOT / "memory" / "atas" / f"{task_id}.md").exists():
        print(f">>> AVISO: falta a ata memory/atas/{task_id}.md (obrigatória ao concluir a tarefa)")
        return
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from memoria import faltando  # noqa: PLC0415
    miss = dict(faltando()).get(task_id)
    if miss:
        print(f">>> AVISO: ai-memory ainda sem {' e '.join(miss)} de {task_id}: rode `python tools/memoria.py gravar {task_id}` "
              f"e `python tools/memoria.py episodio {task_id}` e faça commit de memory/memoria/{task_id}.json. "
              "Se o servidor estiver indisponível, a tarefa continua no checklist (`python tools/memoria.py pendentes`).")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--task", help="ID do contrato, ex.: T-001")
    ap.add_argument("--base", default="develop", help="branch base para checar escopo")
    ap.add_argument("--quick", action="store_true", help="não roda a suíte completa")
    ap.add_argument("--jobs", type=int, default=len(suite_shards()),
                    help="blocos da suíte em paralelo (1 = em sequência)")
    ap.add_argument("--fail-fast", action="store_true",
                    help="para na primeira falha (pytest -x) e não roda a suíte se uma etapa anterior falhou")
    ap.add_argument("--max-lines", type=int, default=40)
    args = ap.parse_args()

    results: list[tuple[bool, str]] = []
    raw_failures: list[str] = []
    suite_will_run = not args.quick

    print(f"== verify {args.task or '(repositório)'} ==")

    # 1. lint
    code, out = run([sys.executable, "-m", "ruff", "--version"], 30)
    lint_ran = code == 0
    if lint_ran:
        code, out = run([sys.executable, "-m", "ruff", "check", "."], 300)
        ok = code == 0
        results.append((ok, "lint (ruff)"))
        if not ok:
            raw_failures.append("== ruff ==\n" + out)
            print("[FAIL] lint (ruff)")
            print(tail(out, min(args.max_lines, 15)))
        else:
            print("[ ok ] lint (ruff)")
    else:
        print("[skip] lint (ruff não instalado: pip install -e .[dev])")

    # 2. contrato
    if args.task:
        task = load_task(args.task)
        ok, msg, detail = check_scope(task, args.base)
        results.append((ok, "escopo"))
        print(("[ ok ] " if ok else "[FAIL] ") + msg)
        if detail:
            print(detail)
            raw_failures.append("== escopo ==\n" + msg + "\n" + detail)

        for entry in task["acceptance_commands"]:
            if args.fail_fast and any(not r[0] for r in results):
                print(f"[skip] aceitação: {entry} (--fail-fast)")
                continue
            why = covered_by_stage(str(entry), suite_will_run, lint_ran)
            if why:
                results.append((True, f"aceitação: {entry}"))
                print(f"[ ok ] aceitação: {entry} ({why})")
                continue
            cmd = acceptance_cmd(str(entry))
            if cmd is None:
                results.append((False, "aceitação"))
                print(f"[FAIL] aceitação: comando não permitido (use pytest/python): {entry}")
                raw_failures.append(f"== aceitação ==\ncomando não permitido: {entry}")
                continue
            code, out = run(cmd)
            ok = code == 0
            results.append((ok, f"aceitação: {entry}"))
            if ok:
                print(f"[ ok ] aceitação: {entry}")
            else:
                print(f"[FAIL] aceitação: {entry}")
                print(summarize_pytest(out, args.max_lines))
                raw_failures.append(f"== aceitação: {entry} ==\n" + out)

    # 3. suíte completa
    if suite_will_run and args.fail_fast and any(not r[0] for r in results):
        print("[skip] suíte completa (--fail-fast: etapa anterior falhou)")
    elif suite_will_run:
        ok, msg, raw = run_suite(args.jobs, args.fail_fast, args.max_lines)
        results.append((ok, msg))
        if ok:
            print(f"[ ok ] {msg}")
        raw_failures.extend(raw)

    failed = [r for r in results if not r[0]]
    sd = state_dir()
    sd.mkdir(parents=True, exist_ok=True)
    (sd / "last_failure.txt").write_text(
        "\n\n".join(raw_failures) if failed else "", encoding="utf-8"
    )
    if getattr(args, "task", None):
        aviso_memoria(args.task)
    print("VERIFY: FAIL" if failed else "VERIFY: PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
