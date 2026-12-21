#!/usr/bin/env python3
"""Painel local de desenvolvimento (somente biblioteca padrão).

Salve como `tools/dev_dashboard.py` na raiz do Layout-GAOpt e rode:

    python tools/dev_dashboard.py            # abre o navegador em http://127.0.0.1:8766
    python tools/dev_dashboard.py --no-browser
    python tools/dev_dashboard.py --port 8770

Mostra em uma tela: Python/venv, estrutura do repo, git, dependências,
.env (sem revelar valores), ai-memory (binário, servidor, MCP, páginas),
checkpoint SQLite do LangGraph e contratos de tarefa. Tem botões para
rodar verificações e testes sob demanda. Não altera o produto PCB.
"""
from __future__ import annotations

import argparse
import importlib.metadata
import json
import os
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

_here = Path(__file__).resolve().parent
# Aceita o script na raiz do repo (AGENTS.md/pyproject.toml do lado) ou em tools/.
if (_here / "AGENTS.md").exists() or (_here / "pyproject.toml").exists():
    ROOT = _here
else:
    ROOT = _here.parent
STATE_DIR = Path(os.environ.get("AGENT_STATE_DIR", ROOT / ".agent_state"))
SERVER_URL = os.environ.get("AI_MEMORY_SERVER_URL", "http://127.0.0.1:49374").rstrip("/")
APP_PORT = 8765

CORE_DEPS = ("numpy",)
DEV_DEPS = ("pytest", "ruff")
AGENT_DEPS = (
    "langchain",
    "langgraph",
    "langchain-google-genai",
    "langgraph-checkpoint-sqlite",
    "langchain-mcp-adapters",
    "python-dotenv",
)


# ----------------------------------------------------------------- utilidades
def find_python() -> str:
    """Usa o Python do .venv do repositório quando existir."""
    for rel in (Path(".venv/Scripts/python.exe"), Path(".venv/bin/python")):
        p = ROOT / rel
        if p.exists():
            return str(p)
    return sys.executable


PY = find_python()


def run(cmd: list[str], timeout: int = 20, env: dict | None = None) -> tuple[int, str]:
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        p = subprocess.run(
            cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout,
            env=env, creationflags=flags,
        )
        return p.returncode, ((p.stdout or "") + (p.stderr or "")).strip()
    except subprocess.TimeoutExpired:
        return 124, f"tempo esgotado ({timeout}s): {' '.join(cmd)}"
    except FileNotFoundError as exc:
        return 127, f"comando não encontrado: {exc}"
    except OSError as exc:
        return 126, f"falha ao executar: {exc}"


def port_open(port: int, host: str = "127.0.0.1", timeout: float = 0.6) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def data_dir() -> Path:
    if os.environ.get("AI_MEMORY_DATA_DIR"):
        return Path(os.environ["AI_MEMORY_DATA_DIR"])
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "ai-memory"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "ai-memory"
    return Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share"))) / "ai-memory"


def _read_env_values() -> dict[str, str]:
    out: dict[str, str] = {}
    path = ROOT / ".env"
    if not path.exists():
        return out
    try:
        # utf-8-sig remove o BOM que o PowerShell 5.1 grava na primeira linha.
        for raw in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            line = raw.strip().lstrip("\ufeff")
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip().lstrip("\ufeff").replace("export ", "")
            out[key] = val.strip().strip('"').strip("'")
    except OSError:
        pass
    return out


def read_env_file() -> set[str]:
    """Expõe somente os nomes das variáveis definidas no .env."""
    return set(_read_env_values())


def _secret_values() -> set[str]:
    values = {
        value
        for name, value in _read_env_values().items()
        if any(marker in name.upper() for marker in ("KEY", "TOKEN", "SECRET", "PASSWORD"))
        and value
    }
    values.update(
        value
        for name, value in os.environ.items()
        if any(marker in name.upper() for marker in ("KEY", "TOKEN", "SECRET", "PASSWORD"))
        and value
    )
    token = read_memory_token()
    if token:
        values.add(token)
    return values


def _redact_text(value: object) -> str:
    text = str(value)
    for secret in sorted(_secret_values(), key=len, reverse=True):
        text = text.replace(secret, "[redacted]")
    return text


def _redact_value(value: object) -> object:
    if isinstance(value, str):
        return _redact_text(value)
    if isinstance(value, dict):
        return _redact_payload(value)
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_redact_value(item) for item in value)
    return value


def _redact_payload(value: dict) -> dict:
    return {_redact_text(key): _redact_value(item) for key, item in value.items()}


def looks_placeholder(value: str) -> bool:
    """Detecta valores de exemplo sem nunca mostrar o valor na tela."""
    low = value.strip().lower()
    if len(low) < 16:  # chave real do Gemini tem ~39 caracteres
        return True
    marks = ("sua_chave", "sua chave", "cole_sua", "coloque", "exemplo", "example", "your_",
             "<chave>", "insira_")
    return any(m in low for m in marks)


def read_memory_token() -> str:
    for name in ("default",):
        tok = data_dir() / "auth-tokens" / name
        try:
            if tok.exists():
                return tok.read_text(encoding="utf-8").strip()
        except OSError:
            pass
    return ""


def mcp_rpc(method: str, params: dict | None = None, timeout: float = 4.0):
    """Chamada JSON-RPC ao MCP do ai-memory. Aceita resposta JSON ou SSE."""
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    token = read_memory_token()
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(
        SERVER_URL + "/mcp", data=json.dumps(body).encode("utf-8"), headers=headers, method="POST"
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", "replace")
    if raw.lstrip().startswith("{"):
        return json.loads(raw)
    data = None
    for line in raw.splitlines():
        if line.startswith("data:"):
            try:
                data = json.loads(line[5:].strip())
            except ValueError:
                continue
    return data


def card(cid: str, title: str, ok: bool | None, detail: str, hint: str = "", level: str | None = None) -> dict:
    if level is None:
        level = "ok" if ok else ("warn" if ok is None else "fail")
    return {"id": cid, "title": title, "status": level, "detail": detail, "hint": hint}


# ----------------------------------------------------------------- verificações
def check_python() -> dict:
    ver = sys.version_info
    py_ver = f"{ver.major}.{ver.minor}.{ver.micro}"
    if (ver.major, ver.minor) < (3, 10):
        return card("python", "Python", False, f"Python {py_ver} na pasta do repo ({PY})",
                    "Instale Python 3.10 ou mais novo. Se o .venv existir, recrie: rmdir /s .venv & python -m venv .venv")
    in_venv = sys.prefix != getattr(sys, "base_prefix", sys.prefix)
    detail = f"Python {py_ver}. "
    detail += "Ambiente virtual ativo." if in_venv else "Sem .venv (usando Python global)."
    hint = "" if in_venv else "Crie o ambiente: python -m venv .venv; .\\.venv\\Scripts\\Activate.ps1"
    return card("python", "Python / ambiente", True if in_venv else None, detail, hint)


def check_repo() -> dict:
    need = ["AGENTS.md", "README.md", "tasks", "memory", "tools/verify.py", "pyproject.toml"]
    miss = [n for n in need if not (ROOT / n).exists()]
    if miss:
        return card("repo", "Repositório", False, "Faltam: " + ", ".join(miss),
                    "O painel precisa ficar em <repo>/tools/dev_dashboard.py. Confira se você está na pasta do Layout-GAOpt.")
    return card("repo", "Repositório", True, f"Estrutura ok em {ROOT}")


def check_git() -> dict:
    code, _ = run(["git", "rev-parse", "--is-inside-work-tree"], 5)
    if code != 0:
        return card("git", "Git", None, "Pasta não é um repositório git (ou git não está instalado).", "")
    _, branch = run(["git", "rev-parse", "--abbrev-ref", "HEAD"], 5)
    _, dirty = run(["git", "status", "--porcelain"], 5)
    n = len([ln for ln in dirty.splitlines() if ln.strip()])
    _, last = run(["git", "log", "-1", "--pretty=%h %s"], 5)
    detail = f"Branch {branch or '?'}. {n} arquivo(s) não commitado(s). Último: {last[:90]}"
    hint = "Há mudanças locais: faça commit na branch agent/T-xxx antes do merge." if n else ""
    return card("git", "Git", True, detail, hint)


def check_deps() -> dict:
    missing_core, missing_dev, missing_agent, found = [], [], [], []
    for group, names, bucket in (
        ("core", CORE_DEPS, missing_core),
        ("dev", DEV_DEPS, missing_dev),
        ("agent", AGENT_DEPS, missing_agent),
    ):
        for dist in names:
            try:
                ver = importlib.metadata.version(dist)
                found.append(f"{dist} {ver}")
            except importlib.metadata.PackageNotFoundError:
                bucket.append(dist)
    if missing_core:
        return card("deps", "Dependências do projeto", False, "Faltam: " + ", ".join(missing_core),
                    'Instale: pip install -e ".[dev]"')
    if missing_dev:
        return card("deps", "Dependências do projeto", None,
                    "Base ok. Faltam as de desenvolvimento: " + ", ".join(missing_dev),
                    'Instale: pip install -e ".[dev]"')
    if missing_agent:
        return card("deps", "Dependências do projeto", None,
                    "Projeto e dev ok. Faltam as de agentes: " + ", ".join(missing_agent),
                    "Instale no .venv (numa tarefa nova, como extra de desenvolvimento): "
                    "pip install " + " ".join(missing_agent))
    return card("deps", "Dependências", True, f"{len(found)} pacotes: " + ", ".join(found[:6]) + " ...")


def check_env() -> dict:
    path = ROOT / ".env"
    if not path.exists():
        return card("env", "Arquivo .env", False, "Arquivo .env não encontrado.",
                    'Crie na raiz: GOOGLE_API_KEY=sua_chave e GEMINI_MODEL=gemini-flash-latest. '
                    'PowerShell: @\"\nGOOGLE_API_KEY=...\n\"@ | Set-Content -Encoding UTF8 .env')
    env = _read_env_values()
    key_name = next((k for k in ("GOOGLE_API_KEY", "GEMINI_API_KEY") if env.get(k)), "")
    model = env.get("GEMINI_MODEL", "")
    code, ign = run(["git", "check-ignore", "-q", ".env"], 5)
    problems, hints = [], []
    if not key_name:
        names = ", ".join(sorted(env.keys())) or "arquivo vazio ou sem linhas KEY=VALOR"
        problems.append("sem GOOGLE_API_KEY (ou GEMINI_API_KEY). Nomes achados no .env: " + names)
        hints.append("Renomeie a linha da chave para GOOGLE_API_KEY=sua_chave (ou copie o valor para essa linha) "
                     "e clique em Atualizar. Para ver se há BOM: salve de novo com o painel atualizado.")
    elif looks_placeholder(env.get(key_name, "")):
        problems.append(f"{key_name} parece ser o texto de exemplo, não a chave real")
        hints.append("Abra o .env e troque o valor pelo da sua chave do Google AI Studio (começa com AIza...). "
                     "O painel mostra só os nomes, nunca o valor.")
    if code != 0:
        problems.append(".env NÃO está ignorado pelo git")
        hints.append("Adicione .env ao .gitignore antes de qualquer commit")
    if problems:
        return card("env", "Arquivo .env", False, "Problemas: " + "; ".join(problems), " | ".join(hints))
    detail = f".env ok e ignorado pelo git. Chave definida ({key_name}, valor oculto)."
    detail += f" Modelo: {model}." if model else " GEMINI_MODEL não definido (use o padrão do teste)."
    return card("env", "Arquivo .env", True, detail, "" if model else "Defina GEMINI_MODEL no .env.")


def check_memory() -> dict:
    code, out = run(["ai-memory", "--version"], 6)
    if code != 0:
        return card("memory", "ai-memory", False, "Binário ai-memory não encontrado no PATH.",
                    "Instale no PowerShell: irm https://github.com/akitaonrails/ai-memory/releases/latest/download/install.ps1 | iex; "
                    "ai-memory setup; abra um terminal novo.")
    version = (out.splitlines() or ["ai-memory"])[-1].strip()
    up = port_open(49374)
    wiki = data_dir() / "wiki"
    pages = len(list(wiki.rglob("*.md"))) if wiki.exists() else 0
    if not up:
        return card("memory", "ai-memory", False,
                    f"{version} instalado, mas o servidor em 127.0.0.1:49374 não responde. "
                    f"Dados em {data_dir()} ({pages} página(s)).",
                    "Inicie pelo menu Iniciar do Windows ou rode: ai-memory setup (reinstala a inicialização no logon). "
                    "Para ver o erro: ai-memory serve --transport http")
    return card("memory", "ai-memory", True,
                f"{version} ativo em 127.0.0.1:49374. {pages} página(s) Markdown na wiki. Dados: {data_dir()}")


def check_mcp() -> dict:
    if not port_open(49374):
        return card("mcp", "MCP do ai-memory", False, "Servidor fora do ar; não deu para testar o MCP.",
                    "Resolva o cartão ai-memory primeiro.")
    try:
        data = mcp_rpc("initialize", {
            "protocolVersion": "2024-11-05", "capabilities": {},
            "clientInfo": {"name": "dev-dashboard", "version": "1.0"},
        }, timeout=4)
    except Exception as exc:  # noqa: BLE001 - diagnóstico na tela
        return card("mcp", "MCP do ai-memory", False, f"Falha ao falar com /mcp: {_redact_text(exc)}",
                    "Confira ai-memory doctor. Se o servidor exigir token, verifique auth-tokens/default na pasta de dados.")
    if not isinstance(data, dict) or "error" in data:
        msg = data.get("error") if isinstance(data, dict) else "resposta inválida"
        return card("mcp", "MCP do ai-memory", False, f"/mcp respondeu erro: {msg}",
                    "Rode ai-memory doctor e veja o log do servidor.")
    info = (data.get("result") or {}).get("serverInfo") or {}
    name = info.get("name", "ai-memory")
    ver = info.get("version", "")
    token = "com token" if read_memory_token() else "sem token local"
    return card("mcp", "MCP do ai-memory", True, f"Handshake ok com {name} {ver} ({token}).")


def check_checkpoint() -> dict:
    db = STATE_DIR / "agent.sqlite"
    if not db.exists():
        return card("checkpoint", "Checkpoint do LangGraph", None,
                    f"Ainda não existe {db.relative_to(ROOT)} (é criado no primeiro uso do agente).",
                    "Rode o teste do agente (tools/agent_smoke.py) ou use o botão Testar Gemini para validar a API.")
    try:
        size = db.stat().st_size
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
            threads = con.execute("SELECT COUNT(DISTINCT thread_id) FROM checkpoints").fetchone()[0] if "checkpoints" in tables else 0
            points = con.execute("SELECT COUNT(*) FROM checkpoints").fetchone()[0] if "checkpoints" in tables else 0
        finally:
            con.close()
        return card("checkpoint", "Checkpoint do LangGraph", True,
                    f"Banco {db.relative_to(ROOT)} com {size} bytes. {threads} conversa(s), {points} checkpoint(s).")
    except Exception as exc:  # noqa: BLE001
        return card("checkpoint", "Checkpoint do LangGraph", False, f"Não consegui ler o SQLite: {exc}",
                    "Apague o arquivo se ele estiver corrompido (é só histórico de teste).")


def check_tasks() -> dict:
    tdir = ROOT / "tasks"
    if not tdir.exists():
        return card("tasks", "Tarefas (contratos)", None, "Pasta tasks/ não encontrada.", "")
    items = []
    for p in sorted(tdir.glob("T-*.yaml")):
        tid = p.stem
        planned = (ROOT / "memory" / "atas" / f"{tid}.md").exists()
        items.append((tid, planned))
    if not items:
        return card("tasks", "Tarefas (contratos)", None, "Nenhum contrato T-xxx.yaml encontrado.", "")
    done = [t for t, d in items if d]
    todo = [t for t, d in items if not d]
    detail = f"{len(done)} com ata registrada. Sem ata: " + (", ".join(todo) if todo else "nenhuma")
    return card("tasks", "Tarefas (contratos)", True if not todo else None, detail,
                "Contratos sem ata podem estar em andamento ou aguardando fechamento." if todo else "")


QUICK_CHECKS = (check_python, check_repo, check_git, check_deps, check_env, check_memory, check_mcp,
                check_checkpoint, check_tasks)


def status_payload() -> dict:
    cards = []
    for fn in QUICK_CHECKS:
        try:
            cards.append(fn())
        except Exception as exc:  # noqa: BLE001
            cards.append(card(fn.__name__, fn.__name__, False, f"erro interno: {exc}", ""))
    order = {"fail": 0, "warn": 1, "ok": 2}
    worst = sorted(cards, key=lambda c: order[c["status"]])[0]["status"] if cards else "warn"
    fails = sum(1 for c in cards if c["status"] == "fail")
    warns = sum(1 for c in cards if c["status"] == "warn")
    payload = {"cards": cards, "summary": {"level": worst, "fails": fails, "warns": warns},
               "updated": time.strftime("%H:%M:%S"), "root": str(ROOT), "python": PY}
    return _redact_payload(payload)


# ----------------------------------------------------------------- ações
def action_verify() -> dict:
    code, out = run([PY, "tools/verify.py"], timeout=600)
    tail = "\n".join(out.splitlines()[-25:])
    ok = code == 0 and "VERIFY: PASS" in out
    return {"ok": ok, "title": "verify (lint + suíte completa)", "output": tail or out,
            "hint": "" if ok else "Veja .agent_state/last_failure.txt e o cartão correspondente na tela."}


def action_lint() -> dict:
    code, out = run([PY, "-m", "ruff", "check", "."], timeout=180)
    return {"ok": code == 0, "title": "ruff check .", "output": out or "sem avisos",
            "hint": "" if code == 0 else "Corrija os avisos acima ou rode em uma tarefa T-xxx."}


def action_gemini() -> dict:
    env = dict(os.environ)
    parsed = _read_env_values()
    env.update({k: v for k, v in parsed.items() if v})
    if not (env.get("GOOGLE_API_KEY") or env.get("GEMINI_API_KEY")):
        return {"ok": False, "title": "Teste da API Gemini",
                "output": "GOOGLE_API_KEY (ou GEMINI_API_KEY) não está definida no .env.",
                "hint": "Adicione a chave ao arquivo .env na raiz do repositório."}
    key_val = env.get("GOOGLE_API_KEY") or env.get("GEMINI_API_KEY", "")
    if looks_placeholder(key_val):
        return {"ok": False, "title": "Teste da API Gemini",
                "output": "A chave no .env ainda é o texto de exemplo (ou está vazia).",
                "hint": "Troque o valor de GOOGLE_API_KEY no .env pela chave real do Google AI Studio (começa com AIza...)."}
    model = env.get("GEMINI_MODEL", "gemini-flash-latest")
    # 1) O conector precisa estar instalado no Python que roda o teste.
    probe = run([PY, "-c", "import langchain_google_genai as g; print(getattr(g, '__version__', 'ok'))"], 30, env=env)
    if probe[0] != 0:
        return {"ok": False, "title": f"Teste da API Gemini (modelo {model})",
                "output": _redact_text(
                    f"Python usado: {PY}\nConector langchain-google-genai não instalado ou com erro:\n{probe[1][-1200:]}"
                ),
                "hint": f'Instale no mesmo Python do painel: & "{PY}" -m pip install langchain-google-genai python-dotenv'}
    code = (
        "from langchain_google_genai import ChatGoogleGenerativeAI\n"
        f"m = ChatGoogleGenerativeAI(model={model!r})\n"
        "r = m.invoke('Responda apenas: OK')\n"
        "print('RESPOSTA:', r.content)\n"
    )
    code_run, out = run([PY, "-c", code], timeout=90, env=env)
    ok = code_run == 0
    hint = ""
    if not ok:
        low = out.lower()
        if "api_key_invalid" in low or "api key not valid" in low or "api key" in low or "permission" in low \
                or "401" in low or "403" in low:
            hint = "A chave foi lida do .env, mas a API recusou. Confira se copiou a chave inteira e se ela está ativa no Google AI Studio."
        elif "not found" in low or "404" in low:
            hint = f"Modelo '{model}' não existe na sua conta. Ajuste GEMINI_MODEL no .env para um modelo disponível."
        elif "quota" in low or "429" in low:
            hint = "Limite de uso atingido. Espere ou troque o modelo no .env."
        elif "timed out" in low or "timeout" in low or "connection" in low or "network" in low:
            hint = "Falha de rede/proxy. Teste se o navegador abre generativelanguage.googleapis.com e confira proxy/VPN."
        elif "no module named" in low:
            hint = "Instale o conector no mesmo Python do painel: pip install langchain-google-genai"
        else:
            hint = "Leia a saída acima. Primeiro erro em vermelho costuma dizer a causa."
    return _redact_payload({"ok": ok, "title": f"Teste da API Gemini (modelo {model})",
                            "output": out[-3000:] if out else "sem saída", "hint": hint})


def action_mcp() -> dict:
    if not port_open(49374):
        return {"ok": False, "title": "Teste do MCP ai-memory",
                "output": "Servidor 127.0.0.1:49374 não responde.",
                "hint": "Inicie o ai-memory: ai-memory setup (ou pelo atalho de logon)."}
    try:
        init = mcp_rpc("initialize", {
            "protocolVersion": "2024-11-05", "capabilities": {},
            "clientInfo": {"name": "dev-dashboard", "version": "1.0"},
        }, timeout=6)
        tools = mcp_rpc("tools/list", {}, timeout=6)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "title": "Teste do MCP ai-memory", "output": _redact_text(exc),
                "hint": "Rode ai-memory doctor."}
    lines = []
    ok = True
    if isinstance(init, dict) and init.get("error"):
        ok = False
        lines.append("initialize: " + json.dumps(init["error"], ensure_ascii=False))
    else:
        info = ((init or {}).get("result") or {}).get("serverInfo") or {}
        lines.append(f"initialize: ok ({info.get('name', '?')} {info.get('version', '')})")
    names: list[str] = []
    if isinstance(tools, dict) and tools.get("error"):
        ok = False
        lines.append("tools/list: " + json.dumps(tools["error"], ensure_ascii=False))
    else:
        tlist = ((tools or {}).get("result") or {}).get("tools") or []
        names = [t.get("name", "?") for t in tlist]
        lines.append(f"tools/list: {len(names)} ferramenta(s)")
        lines.append("  " + ", ".join(names))
    return _redact_payload({"ok": ok, "title": "Teste do MCP ai-memory", "output": "\n".join(lines),
                            "hint": "" if ok else "Confira token e logs do ai-memory; rode ai-memory doctor."})


def action_start_app() -> dict:
    if port_open(APP_PORT):
        return {"ok": True, "title": "App da PCB", "output": f"Já está rodando em http://127.0.0.1:{APP_PORT}",
                "hint": "", "url": f"http://127.0.0.1:{APP_PORT}"}
    log = STATE_DIR / "app.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    try:
        f = open(log, "a", encoding="utf-8")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        subprocess.Popen([PY, "-m", "app", "--port", str(APP_PORT), "--no-browser"],
                         cwd=ROOT, stdout=f, stderr=subprocess.STDOUT, creationflags=flags)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "title": "App da PCB", "output": str(exc), "hint": "Rode manualmente: python -m app"}
    for _ in range(20):
        time.sleep(0.4)
        if port_open(APP_PORT):
            return {"ok": True, "title": "App da PCB",
                    "output": f"Iniciado em http://127.0.0.1:{APP_PORT} (log em {log.relative_to(ROOT)}).",
                    "hint": "", "url": f"http://127.0.0.1:{APP_PORT}"}
    tail = ""
    try:
        tail = "\n".join(log.read_text(encoding="utf-8", errors="replace").splitlines()[-15:])
    except OSError:
        pass
    return {"ok": False, "title": "App da PCB",
            "output": "Não abriu a porta 8765 em 8 s.\n" + tail,
            "hint": 'Confira dependências (pip install -e ".[dev]") e a porta ocupada; rode python -m app na mão.'}


ACTIONS = {
    "verify": action_verify,
    "lint": action_lint,
    "gemini": action_gemini,
    "mcp": action_mcp,
    "start_app": action_start_app,
}


# ----------------------------------------------------------------- página
PAGE = r"""<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Painel de Dev — Layout-GAOpt</title>
<style>
  :root { --bg:#f4f6f8; --card:#fff; --ink:#1c2733; --muted:#5b6b7c; --line:#dde4ea;
          --ok:#1a7f4b; --okbg:#e6f4ec; --fail:#b42318; --failbg:#fdecea; --warn:#946200;
          --warnbg:#fff5d6; --accent:#1f5fbf; }
  * { box-sizing: border-box; }
  body { margin:0; font:15px/1.45 -apple-system, "Segoe UI", Roboto, sans-serif; background:var(--bg); color:var(--ink); }
  header { background:#fff; border-bottom:1px solid var(--line); padding:14px 22px; display:flex;
           flex-wrap:wrap; gap:12px; align-items:center; justify-content:space-between; position:sticky; top:0; z-index:5; }
  h1 { font-size:18px; margin:0; } h1 small { font-weight:400; color:var(--muted); font-size:13px; margin-left:8px; }
  .pill { padding:4px 10px; border-radius:999px; font-weight:600; font-size:13px; }
  .pill.ok { background:var(--okbg); color:var(--ok); } .pill.fail { background:var(--failbg); color:var(--fail); }
  .pill.warn { background:var(--warnbg); color:var(--warn); }
  .actions { display:flex; flex-wrap:wrap; gap:8px; padding:14px 22px 0; }
  button { font:inherit; border:1px solid var(--line); background:#fff; color:var(--ink); padding:8px 12px;
           border-radius:8px; cursor:pointer; font-weight:600; }
  button:hover { border-color:var(--accent); color:var(--accent); }
  button.primary { background:var(--accent); border-color:var(--accent); color:#fff; }
  button:disabled { opacity:.55; cursor:wait; }
  main { padding:14px 22px 28px; display:grid; gap:14px; }
  .grid { display:grid; grid-template-columns:repeat(auto-fill, minmax(300px, 1fr)); gap:12px; }
  .card { background:var(--card); border:1px solid var(--line); border-left:5px solid var(--line);
          border-radius:10px; padding:12px 14px; }
  .card.ok { border-left-color:var(--ok); } .card.fail { border-left-color:var(--fail); }
  .card.warn { border-left-color:var(--warn); }
  .card h2 { font-size:14px; margin:0 0 4px; display:flex; justify-content:space-between; align-items:center; gap:8px; }
  .badge { font-size:11px; text-transform:uppercase; letter-spacing:.04em; padding:2px 7px; border-radius:5px; font-weight:700; }
  .badge.ok { background:var(--okbg); color:var(--ok); } .badge.fail { background:var(--failbg); color:var(--fail); }
  .badge.warn { background:var(--warnbg); color:var(--warn); }
  .detail { color:var(--muted); font-size:13.5px; word-break:break-word; }
  .hint { margin-top:8px; background:#f7f9fb; border:1px dashed var(--line); border-radius:7px;
          padding:7px 9px; font-size:13px; white-space:pre-wrap; }
  .hint b { color:var(--ink); }
  #log { background:#0f1720; color:#d6e2ee; border-radius:10px; padding:12px 14px; font:13px/1.45 Consolas, monospace;
         white-space:pre-wrap; max-height:320px; overflow:auto; }
  #logHead { display:flex; justify-content:space-between; align-items:center; font-size:13px; color:var(--muted); }
  #logTitle { font-weight:700; } #logTitle.ok { color:var(--ok); } #logTitle.fail { color:var(--fail); }
  footer { padding:0 22px 24px; color:var(--muted); font-size:12.5px; }
</style>
</head>
<body>
<header>
  <h1>Painel de Dev <small id="root"></small></h1>
  <div><span id="summary" class="pill warn">carregando…</span></div>
</header>

<div class="actions">
  <button class="primary" onclick="act('verify', this)">Rodar verify</button>
  <button onclick="act('lint', this)">Rodar lint</button>
  <button onclick="act('gemini', this)">Testar API Gemini</button>
  <button onclick="act('mcp', this)">Testar MCP ai-memory</button>
  <button onclick="act('start_app', this)">Abrir app da PCB</button>
  <button onclick="refresh()">Atualizar</button>
</div>

<main>
  <div class="grid" id="cards"></div>
  <div>
    <div id="logHead"><span id="logTitle">Saída</span><span id="logWhen"></span></div>
    <pre id="log">Nenhuma ação rodada ainda nesta visita.</pre>
  </div>
</main>

<footer>
  Atualiza sozinho a cada 15 s. <span id="updated"></span> · Python do painel: <span id="py"></span>
</footer>

<script>
const LABEL = { ok: "ok", fail: "falha", warn: "atenção" };
const esc = s => String(s ?? "").replace(/[&<>]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));

async function refresh() {
  try {
    const r = await fetch("/api/status");
    const d = await r.json();
    document.getElementById("root").textContent = d.root;
    document.getElementById("py").textContent = d.python;
    document.getElementById("updated").textContent = "Última atualização: " + d.updated;
    const sum = document.getElementById("summary");
    if (d.summary.fails > 0) { sum.className = "pill fail"; sum.textContent = d.summary.fails + " problema(s) impedindo o dev"; }
    else if (d.summary.warns > 0) { sum.className = "pill warn"; sum.textContent = "Funciona, com " + d.summary.warns + " aviso(s)"; }
    else { sum.className = "pill ok"; sum.textContent = "Tudo pronto para desenvolver"; }
    document.getElementById("cards").innerHTML = d.cards.map(c => `
      <div class="card ${c.status}">
        <h2>${esc(c.title)} <span class="badge ${c.status}">${LABEL[c.status]}</span></h2>
        <div class="detail">${esc(c.detail)}</div>
        ${c.hint ? `<div class="hint"><b>Como resolver:</b> ${esc(c.hint)}</div>` : ""}
      </div>`).join("");
  } catch (e) {
    const sum = document.getElementById("summary");
    sum.className = "pill fail"; sum.textContent = "Painel sem resposta";
  }
}

async function act(name, btn) {
  const log = document.getElementById("log"), title = document.getElementById("logTitle");
  const old = btn.textContent; btn.disabled = true; btn.textContent = old + "…";
  title.className = ""; title.textContent = "Rodando " + old + "…";
  document.getElementById("logWhen").textContent = "";
  log.textContent = "Aguarde. O verify completo pode levar até 1 minuto.";
  try {
    const r = await fetch("/api/action?name=" + encodeURIComponent(name), { method: "POST" });
    const d = await r.json();
    title.textContent = (d.ok ? "✔ " : "✘ ") + (d.title || old);
    title.className = d.ok ? "ok" : "fail";
    let out = d.output || "";
    if (d.hint) out += "\n\nComo resolver: " + d.hint;
    log.textContent = out;
    document.getElementById("logWhen").textContent = new Date().toLocaleTimeString("pt-BR");
    if (d.url) window.open(d.url, "_blank", "noopener");
    await refresh();
  } catch (e) {
    title.textContent = "✘ " + old; title.className = "fail";
    log.textContent = String(e);
  } finally {
    btn.disabled = false; btn.textContent = old;
  }
}

refresh();
setInterval(() => { if (!document.querySelector("button:disabled")) refresh(); }, 15000);
</script>
</body>
</html>
"""


def make_handler():
    from http.server import BaseHTTPRequestHandler
    from urllib.parse import parse_qs, urlparse

    class _H(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # silencioso
            return

        def _send(self, code: int, body: bytes, ctype: str):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path in ("/", "/index.html"):
                self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
            elif parsed.path == "/api/status":
                body = json.dumps(_redact_payload(status_payload()), ensure_ascii=False).encode("utf-8")
                self._send(200, body, "application/json; charset=utf-8")
            else:
                self._send(404, b"not found", "text/plain; charset=utf-8")

        def do_POST(self):
            parsed = urlparse(self.path)
            if parsed.path != "/api/action":
                self._send(404, b"not found", "text/plain; charset=utf-8")
                return
            name = (parse_qs(parsed.query).get("name") or [""])[0]
            fn = ACTIONS.get(name)
            if fn is None:
                body = json.dumps({"ok": False, "title": "Ação desconhecida",
                                   "output": _redact_text(name)}, ensure_ascii=False)
            else:
                try:
                    body = json.dumps(_redact_payload(fn()), ensure_ascii=False)
                except Exception as exc:  # noqa: BLE001
                    body = json.dumps({"ok": False, "title": _redact_text(name),
                                       "output": f"erro interno: {_redact_text(exc)}",
                                       "hint": "Rode o comando manualmente para ver o erro completo."},
                                      ensure_ascii=False)
            self._send(200, body.encode("utf-8"), "application/json; charset=utf-8")

    return _H


def main() -> int:
    from http.server import ThreadingHTTPServer

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    url = f"http://127.0.0.1:{args.port}"
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler())
    except OSError as exc:
        print(f"Porta {args.port} ocupada ({exc}). Tente: python tools/dev_dashboard.py --port {args.port + 1}")
        return 1
    server.daemon_threads = True
    print(f"Painel de dev em {url}  (Ctrl+C para parar)")
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nPainel encerrado.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
