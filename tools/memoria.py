#!/usr/bin/env python3
"""Grava no ai-memory a ata de uma tarefa concluída (ADR-009). Ferramenta de desenvolvimento, não do produto.

Uso:
    python tools/memoria.py gravar T-xxx [--project P] [--workspace W]
    python tools/memoria.py reenviar             # tenta de novo a fila pendente
    python tools/memoria.py pendentes            # quantos itens estão na fila
    python tools/memoria.py status               # o binário e o servidor respondem?

Saídas: 0 gravado | 2 ata ou contrato ausente | 3 servidor indisponível (fila local) | 4 segredo detectado (nada enviado).
O binário é achado por AI_MEMORY_BIN, depois pelo PATH, depois na pasta padrão de instalação no Windows.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import ROOT, parse_mini_yaml, state_dir  # noqa: E402

WORKSPACE_DEFAULT = "default"
QUEUE_NAME = "memoria_pendente.jsonl"
TIMEOUT_S = 60
SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{20,}"),                       # chaves no formato sk-...
    re.compile(r"(?i)(api[_-]?key|token|senha|password|secret)\s*[=:]\s*['\"]?[^\s'\"]{8,}"),
    re.compile(r"MINHA_CHAVE_API\s*=\s*\S+"),
]


def default_binary() -> str | None:
    env = os.environ.get("AI_MEMORY_BIN")
    if env:
        return env
    found = shutil.which("ai-memory") or shutil.which("ai-memory.exe")
    if found:
        return found
    local = os.environ.get("LOCALAPPDATA")
    if local:
        cand = Path(local) / "Programs" / "ai-memory" / "ai-memory.exe"
        if cand.exists():
            return str(cand)
    return None


def project_from_remote(root: Path) -> str:
    """owner-repo em minúsculas, a partir do remoto git (o mesmo nome que o servidor usa)."""
    try:
        url = subprocess.run(["git", "-C", str(root), "config", "--get", "remote.origin.url"],
                             capture_output=True, text=True, timeout=20).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        url = ""
    m = re.search(r"[:/]([^/:]+)/([^/]+?)(?:\.git)?/?$", url)
    if m:
        return f"{m.group(1)}-{m.group(2)}".lower()
    return root.name.lower()


def latest_commit(root: Path, task_id: str) -> str:
    try:
        out = subprocess.run(["git", "-C", str(root), "log", "-n", "1", "--format=%h %s",
                              f"--grep=^{task_id}[: ]"], capture_output=True, text=True, timeout=20).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        out = ""
    return out or "sem commit com este id"


def find_secret(text: str) -> str | None:
    for pat in SECRET_PATTERNS:
        m = pat.search(text)
        if m:
            return m.group(0)[:12] + "..."
    return None


def build_payload(task_id: str, root: Path, project: str, workspace: str) -> dict:
    """Monta os argumentos de memory_write_page. Lança FileNotFoundError se faltar contrato ou ata."""
    contract = root / "tasks" / f"{task_id}.yaml"
    ata = root / "memory" / "atas" / f"{task_id}.md"
    if not contract.exists():
        raise FileNotFoundError(f"contrato ausente: {contract}")
    if not ata.exists():
        raise FileNotFoundError(f"ata ausente: {ata} (escreva a ata antes de gravar)")
    task = parse_mini_yaml(contract.read_text(encoding="utf-8"))
    title = str(task.get("title", task_id)).strip()
    goal = str(task.get("goal", "")).strip()
    ata_text = ata.read_text(encoding="utf-8").strip()
    body = (f"# {task_id} — {title}\n\n"
            f"Objetivo: {goal}\n\n"
            f"Contrato: tasks/{task_id}.yaml · Commit: {latest_commit(root, task_id)} · Ata: memory/atas/{task_id}.md\n\n"
            f"---\n\n{ata_text}\n")
    return {
        "workspace": workspace,
        "project": project,
        "path": f"tarefas/{task_id}.md",
        "title": f"{task_id} — {title}",
        "kind": "fact",
        "tier": "semantic",
        "tags": ["tarefa", task_id],
        "body": body,
    }


def send(payload: dict, binary: str | None = None) -> tuple[bool, str]:
    """Envia uma página ao servidor. Devolve (ok, saída resumida)."""
    binary = binary or default_binary()
    if not binary:
        return False, "binário ai-memory não encontrado (defina AI_MEMORY_BIN)"
    cmd = [binary, "call", "memory_write_page", json.dumps(payload, ensure_ascii=False)]
    if binary.endswith(".py"):
        cmd = [sys.executable, *cmd]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"falha ao chamar ai-memory: {exc}"
    out = ((p.stdout or "") + (p.stderr or "")).strip()
    return p.returncode == 0, out[-300:]


def queue_pending(payload: dict, state: Path) -> Path:
    state.mkdir(parents=True, exist_ok=True)
    path = state / QUEUE_NAME
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False) + "\n")
    return path


def cmd_gravar(args) -> int:
    project = args.project or project_from_remote(ROOT)
    try:
        payload = build_payload(args.task, ROOT, project, args.workspace)
    except FileNotFoundError as exc:
        print(f"[ERRO] {exc}")
        return 2
    leak = find_secret(payload["body"])
    if leak:
        print(f"[RECUSADO] possível segredo no conteúdo ({leak}); nada foi enviado. Remova da ata e tente de novo.")
        return 4
    ok, out = send(payload)
    if ok:
        print(f"[ok] gravado: {payload['path']} (projeto {project}, workspace {args.workspace})")
        return 0
    queued = queue_pending(payload, state_dir())
    print(f"[PENDENTE] ai-memory indisponível: {out}")
    print(f"           guardado na fila local {queued}; rode 'python tools/memoria.py reenviar' depois.")
    return 3


def cmd_reenviar(_args) -> int:
    path = state_dir() / QUEUE_NAME
    if not path.exists():
        print("[ok] fila vazia")
        return 0
    items = [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    keep = []
    for item in items:
        ok, out = send(item)
        if ok:
            print(f"[ok] reenviado: {item['path']}")
        else:
            keep.append(item)
            print(f"[PENDENTE] {item['path']}: {out}")
    if keep:
        path.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in keep), encoding="utf-8")
        return 3
    path.unlink(missing_ok=True)
    return 0


def cmd_pendentes(_args) -> int:
    path = state_dir() / QUEUE_NAME
    n = len([ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]) if path.exists() else 0
    print(f"{n} item(ns) pendente(s)")
    return 0 if n == 0 else 3


def cmd_status(_args) -> int:
    binary = default_binary()
    if not binary:
        print("[ERRO] binário ai-memory não encontrado")
        return 3
    try:
        p = subprocess.run([binary, "status"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(f"[ERRO] {exc}")
        return 3
    if p.returncode == 0 and "server:" in (p.stdout or ""):
        print(f"[ok] servidor respondendo ({binary})")
        return 0
    print(f"[ERRO] servidor não respondeu: {(p.stderr or p.stdout)[-200:]}")
    return 3


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gravar")
    g.add_argument("task", help="ID da tarefa, ex.: T-018")
    g.add_argument("--project", default=None)
    g.add_argument("--workspace", default=WORKSPACE_DEFAULT)
    sub.add_parser("reenviar")
    sub.add_parser("pendentes")
    sub.add_parser("status")
    args = ap.parse_args()
    return {"gravar": cmd_gravar, "reenviar": cmd_reenviar, "pendentes": cmd_pendentes, "status": cmd_status}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
