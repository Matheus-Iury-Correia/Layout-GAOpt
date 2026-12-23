#!/usr/bin/env python3
"""Grava no ai-memory a ata de uma tarefa concluída (ADR-009). Ferramenta de desenvolvimento, não do produto.

Uso:
    python tools/memoria.py gravar T-xxx [--project P] [--workspace W]   # página semântica tarefas/T-xxx.md
    python tools/memoria.py episodio T-xxx [--project P] [--workspace W] # evento episódico via POST /hook/batch (ADR-010)
    python tools/memoria.py reenviar             # tenta de novo a fila pendente (páginas e episódios)
    python tools/memoria.py pendentes            # checklist: atas sem página/episódio registrados (derivado das atas)
    python tools/memoria.py marcar T-xxx ...     # marca como gravado (tarefas antigas, já conferidas no servidor)
    python tools/memoria.py status               # o binário e o servidor respondem?

Saídas: 0 gravado | 2 ata ou contrato ausente | 3 servidor indisponível (fila local) | 4 segredo detectado (nada enviado).
O binário é achado por AI_MEMORY_BIN, depois pelo PATH, depois na pasta padrão de instalação no Windows.
O token do servidor é lido de <data_dir>/auth-token e nunca é impresso nem gravado.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import ROOT, parse_mini_yaml, state_dir  # noqa: E402

WORKSPACE_DEFAULT = "default"
QUEUE_NAME = "memoria_pendente.jsonl"
MARKER_DIR = "memory/memoria"       # marcadores versionados: provam o que já foi para o ai-memory (checklist)
TIMEOUT_S = 60
EPISODE_AGENT = "other"             # D-008 do ADR-007: chamadas diretas usam o agente genérico `other`
DEFAULT_SERVER = "http://127.0.0.1:49374"
SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{20,}"),                       # chaves no formato sk-...
    re.compile(r"(?i)(api[_-]?key|token|senha|password|secret)\s*[=:]\s*['\"]?[^\s'\"]{8,}"),
    re.compile(r"MINHA_CHAVE_API\s*=\s*\S+"),
]


def ata_sha(task_id: str, root: Path | None = None) -> str:
    """Hash do conteúdo da ata (o marcador só vale para esta versão da ata)."""
    root = root or ROOT
    ata = root / "memory" / "atas" / f"{task_id}.md"
    return hashlib.sha256(ata.read_bytes()).hexdigest()[:16] if ata.exists() else ""


def read_marker(task_id: str, root: Path | None = None) -> dict:
    p = (root or ROOT) / MARKER_DIR / f"{task_id}.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def write_marker(task_id: str, kind: str, sha: str, root: Path | None = None, origem: str = "enviado") -> Path:
    """Registra no repositório que `kind` (pagina|episodio) desta ata foi gravado. Sem segredos, sem conteúdo da ata."""
    root = root or ROOT
    p = root / MARKER_DIR / f"{task_id}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    m = read_marker(task_id, root)
    m[kind] = {"ata_sha": sha, "origem": origem}
    p.write_text(json.dumps(m, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return p


def faltando(root: Path | None = None) -> list[tuple[str, list[str]]]:
    """Checklist derivado das atas (e não da fila local): [(tarefa, [itens que faltam])].
    Falta `pagina`/`episodio` se não há marcador ou se a ata mudou depois de gravada."""
    root = root or ROOT
    out = []
    for ata in sorted((root / "memory" / "atas").glob("T-*.md")):
        t = ata.stem
        m, sha = read_marker(t, root), ata_sha(t, root)
        miss = [k for k in ("pagina", "episodio") if m.get(k, {}).get("ata_sha") != sha]
        if miss:
            out.append((t, miss))
    return out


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
    falhou = re.search(r'"isError"\s*:\s*true|^\s*(error|erro)\b', out, flags=re.I | re.M)   # código 0 com erro no texto
    return p.returncode == 0 and not falhou, out[-300:]


def queue_pending(payload: dict, state: Path) -> Path:
    state.mkdir(parents=True, exist_ok=True)
    path = state / QUEUE_NAME
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False) + "\n")
    return path


def data_dir() -> Path:
    env = os.environ.get("AI_MEMORY_DATA_DIR")
    if env:
        return Path(env)
    cands = []
    if os.environ.get("LOCALAPPDATA"):
        cands.append(Path(os.environ["LOCALAPPDATA"]) / "ai-memory")
    cands += [Path.home() / "AppData" / "Local" / "ai-memory", Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "ai-memory",
              Path.home() / "Library" / "Application Support" / "ai-memory"]
    return next((c for c in cands if (c / "auth-token").exists()), cands[0])


def read_token(directory: Path | None = None) -> str:
    """Lê o token do servidor. O valor nunca é impresso nem gravado em arquivo do repositório."""
    path = (directory or data_dir()) / "auth-token"
    if not path.exists():
        raise FileNotFoundError(f"token do servidor ausente: {path} (defina AI_MEMORY_DATA_DIR com a pasta que contém auth-token)")
    token = path.read_text(encoding="utf-8").strip()
    if not token:
        raise FileNotFoundError(f"token do servidor vazio: {path}")
    return token


def server_url() -> str:
    return os.environ.get("AI_MEMORY_SERVER_URL", DEFAULT_SERVER).rstrip("/")


def build_episode(task_id: str, root: Path, project: str, workspace: str, session_id: str) -> dict:
    """Um item de POST /hook/batch: {url, body}. A URL leva event, agent, session_id, workspace e project;
    sem session_id o servidor descarta o item, e sem workspace/project o evento cai no projeto `scratch`."""
    contract = root / "tasks" / f"{task_id}.yaml"
    ata = root / "memory" / "atas" / f"{task_id}.md"
    if not contract.exists():
        raise FileNotFoundError(f"contrato ausente: {contract}")
    if not ata.exists():
        raise FileNotFoundError(f"ata ausente: {ata} (escreva a ata antes de registrar o episódio)")
    task = parse_mini_yaml(contract.read_text(encoding="utf-8"))
    ata_text = ata.read_text(encoding="utf-8")
    m = re.search(r"Resultado:\s*(.+)", ata_text)
    event_body = {
        "hook_event_name": "Stop",
        "session_id": session_id,
        "cwd": root.as_posix(),
        "task_id": task_id,
        "task_title": str(task.get("title", task_id)).strip(),
        "task_goal": str(task.get("goal", "")).strip(),
        "result": m.group(1).strip() if m else "não informado na ata",
        "commit": latest_commit(root, task_id),
    }
    url = (f"/hook?event=stop&agent={EPISODE_AGENT}&session_id={session_id}"
           f"&workspace={workspace}&project={project}")
    return {"url": url, "body": json.dumps(event_body, ensure_ascii=False)}


def send_batch(items: list, base_url: str, token: str) -> tuple[bool, str]:
    """POST /hook/batch com uma lista de {url, body}. Sucesso só com outcome `stored` em todos os itens.
    O token vai no cabeçalho e não aparece na mensagem devolvida."""
    full = []
    for it in items:
        url = it["url"] if it["url"].startswith("http") else base_url + it["url"]
        full.append({"url": url, "body": it["body"]})
    req = urllib.request.Request(f"{base_url}/hook/batch", json.dumps(full).encode("utf-8"),
                                 {"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            raw = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return False, f"HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')[:200]}"
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        return False, f"servidor inacessível: {exc.__class__.__name__}"
    try:
        results = json.loads(raw).get("results", [])
    except (ValueError, AttributeError):
        return False, f"resposta inesperada: {raw[:200]}"
    outcomes = [r.get("outcome") for r in results]
    if len(outcomes) == len(items) and all(o == "stored" for o in outcomes):
        return True, "stored"
    return False, f"outcomes: {outcomes}"


def cmd_episodio(args) -> int:
    project = args.project or project_from_remote(ROOT)
    session_id = f"task-{args.task}"
    try:
        item = build_episode(args.task, ROOT, project, args.workspace, session_id)
    except FileNotFoundError as exc:
        print(f"[ERRO] {exc}")
        return 2
    ata_text = (ROOT / "memory" / "atas" / f"{args.task}.md").read_text(encoding="utf-8")
    leak = find_secret(item["body"] + "\n" + ata_text)     # a ata inteira também é checada, mesmo fora do evento
    if leak:
        print(f"[RECUSADO] possível segredo no episódio ou na ata ({leak}); nada foi enviado.")
        return 4
    try:
        token = read_token()
    except FileNotFoundError as exc:
        print(f"[PENDENTE] {exc}")
        queued = queue_pending({"kind": "episodio", "task": args.task, "ata_sha": ata_sha(args.task), "item": item}, state_dir())
        print(f"           guardado na fila local {queued}.")
        return 3
    sha = ata_sha(args.task)
    ok, detail = send_batch([item], server_url(), token)
    if ok:
        write_marker(args.task, "episodio", sha)
        print(f"[ok] episódio gravado (sessão {session_id}, projeto {project}, workspace {args.workspace}); marcador em {MARKER_DIR}/ — faça commit dele")
        return 0
    queued = queue_pending({"kind": "episodio", "task": args.task, "ata_sha": sha, "item": item}, state_dir())
    print(f"[PENDENTE] {detail}")
    print(f"           guardado na fila local {queued}; rode 'python tools/memoria.py reenviar' depois.")
    return 3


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
    sha = ata_sha(args.task)
    if "sem commit com este id" in payload["body"]:
        print(f"[aviso] nenhum commit começa com '{args.task}:' — a página sai sem o commit; use mensagens '{args.task}: ...'")
    ok, out = send(payload)
    if ok:
        write_marker(args.task, "pagina", sha)
        print(f"[ok] gravado: {payload['path']} (projeto {project}, workspace {args.workspace}); marcador em {MARKER_DIR}/ — faça commit dele")
        return 0
    queued = queue_pending({"kind": "pagina", "task": args.task, "ata_sha": sha, "payload": payload}, state_dir())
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
    for entry in items:
        if entry.get("kind") == "episodio":                 # item de /hook/batch (ADR-010)
            try:
                token = read_token()
            except FileNotFoundError as exc:
                keep.append(entry)
                print(f"[PENDENTE] episódio {entry['item']['url'][:60]}: {exc}")
                continue
            ok, out = send_batch([entry["item"]], server_url(), token)   # sempre o endereço atual do servidor
            label = "episódio"
        else:                                               # página do memory_write_page (ADR-009)
            payload = entry.get("payload", entry)           # formato antigo: a própria página
            ok, out = send(payload)
            label = payload.get("path", "página")
        if ok:
            if entry.get("task") and entry.get("ata_sha"):
                write_marker(entry["task"], "episodio" if entry.get("kind") == "episodio" else "pagina", entry["ata_sha"])
            print(f"[ok] reenviado: {label}")
        else:
            keep.append(entry)
            print(f"[PENDENTE] {label}: {out}")
    if keep:
        path.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in keep), encoding="utf-8")
        return 3
    path.unlink(missing_ok=True)
    return 0


def cmd_pendentes(_args) -> int:
    """Checklist: atas cuja página ou episódio ainda não têm marcador válido (independe da fila local)."""
    path = state_dir() / QUEUE_NAME
    fila = len([ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]) if path.exists() else 0
    miss = faltando()
    for t, itens in miss:
        print(f"  {t}: falta {' e '.join(itens)}")
    print(f"{len(miss)} tarefa(s) sem registro completo no ai-memory; {fila} item(ns) na fila local desta cópia")
    return 3 if miss else 0


def cmd_marcar(args) -> int:
    """Marca como já gravado (por quem verificou no servidor), p.ex. tarefas antigas: marcar T-008 T-009 --origem declarado."""
    for t in args.tasks:
        if not (ROOT / "memory" / "atas" / f"{t}.md").exists():
            print(f"[ERRO] ata ausente: {t}")
            return 2
        for k in ("pagina", "episodio"):
            write_marker(t, k, ata_sha(t), origem=args.origem)
        print(f"[ok] {t} marcada ({args.origem})")
    return 0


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
    e = sub.add_parser("episodio")
    e.add_argument("task", help="ID da tarefa, ex.: T-019")
    e.add_argument("--project", default=None)
    e.add_argument("--workspace", default=WORKSPACE_DEFAULT)
    sub.add_parser("reenviar")
    sub.add_parser("pendentes")
    m = sub.add_parser("marcar")
    m.add_argument("tasks", nargs="+")
    m.add_argument("--origem", default="declarado")
    sub.add_parser("status")
    args = ap.parse_args()
    handlers = {"gravar": cmd_gravar, "episodio": cmd_episodio, "reenviar": cmd_reenviar,
                "pendentes": cmd_pendentes, "marcar": cmd_marcar, "status": cmd_status}
    return handlers[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
