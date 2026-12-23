"""Testes de tools/memoria.py (ADR-009). Usa um binário falso: não depende do servidor ai-memory."""
import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from tools import memoria as M

TOKEN = "token-de-teste-nao-real-123456"
RECEIVED: list = []   # itens recebidos pelo servidor de mentira


class _Batch(BaseHTTPRequestHandler):
    def log_message(self, *a):  # silencia o log do http.server
        pass

    def do_POST(self):
        if self.path != "/hook/batch":
            self.send_response(404); self.end_headers(); return
        if self.headers.get("Authorization") != f"Bearer {TOKEN}":
            self.send_response(401); self.end_headers(); self.wfile.write(b"auth required"); return
        items = json.loads(self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8"))
        RECEIVED.extend(items)
        body = json.dumps({"accepted": len(items), "results": [
            {"index": i, "outcome": "stored"} for i in range(len(items))]}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def batch_server(tmp_path, monkeypatch):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Batch)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    data = tmp_path / "ai-memory-data"
    data.mkdir()
    (data / "auth-token").write_text(TOKEN + "\n", encoding="utf-8")
    monkeypatch.setenv("AI_MEMORY_DATA_DIR", str(data))
    monkeypatch.setenv("AI_MEMORY_SERVER_URL", f"http://127.0.0.1:{srv.server_address[1]}")
    monkeypatch.setenv("AGENT_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("AI_MEMORY_BIN", str(tmp_path / "sem_binario.exe"))  # não usa o CLI real
    RECEIVED.clear()
    yield srv
    srv.shutdown()
    srv.server_close()

STUB = '''
import json, os, sys
out = os.environ.get("STUB_OUT")
if out:
    with open(out, "a", encoding="utf-8") as fh:
        fh.write(sys.argv[-1] + "\\n")
sys.exit(int(os.environ.get("STUB_RC", "0")))
'''


def make_repo(root: Path, task_id: str = "T-999", ata: str = "# T-999 — teste\n\n- Resultado: PASS\n") -> Path:
    (root / "tasks").mkdir(parents=True)
    (root / "memory" / "atas").mkdir(parents=True)
    (root / "tasks" / f"{task_id}.yaml").write_text(
        f'id: {task_id}\ntitle: "Tarefa de teste"\ntier: simple\ngoal: "Objetivo de teste."\n', encoding="utf-8")
    (root / "memory" / "atas" / f"{task_id}.md").write_text(ata, encoding="utf-8")
    return root


@pytest.fixture
def stub(tmp_path, monkeypatch):
    script = tmp_path / "stub_ai_memory.py"
    script.write_text(STUB, encoding="utf-8")
    out = tmp_path / "received.txt"
    monkeypatch.setenv("STUB_OUT", str(out))
    monkeypatch.setenv("AI_MEMORY_BIN", str(script))
    monkeypatch.setenv("AGENT_STATE_DIR", str(tmp_path / "state"))
    return script, out


def test_build_payload_has_contract_ata_and_pointer(tmp_path):
    root = make_repo(tmp_path)
    p = M.build_payload("T-999", root, project="dono-repo", workspace="default")
    assert p["path"] == "tarefas/T-999.md" and p["tier"] == "semantic" and p["project"] == "dono-repo"
    assert "Objetivo de teste." in p["body"] and "Resultado: PASS" in p["body"]
    assert "sem commit com este id" in p["body"]          # repo sem git: aponta, não quebra


def test_build_payload_requires_ata_and_contract(tmp_path):
    root = make_repo(tmp_path)
    (root / "memory" / "atas" / "T-999.md").unlink()
    with pytest.raises(FileNotFoundError, match="ata ausente"):
        M.build_payload("T-999", root, "p", "default")
    with pytest.raises(FileNotFoundError, match="contrato ausente"):
        M.build_payload("T-000", root, "p", "default")


def test_secret_detection_refuses_key_like_text_only():
    assert M.find_secret("chave sk-ant-api03-ABCDEFGHIJKLMNOPQRSTUV") is not None
    assert M.find_secret("MINHA_CHAVE_API=valor_real_aqui") is not None
    assert M.find_secret("tokens: 30000, max_tokens: 20000, pop 6") is None


def test_gravar_success_sends_page(tmp_path, stub, monkeypatch):
    root = make_repo(tmp_path)
    monkeypatch.setattr(M, "ROOT", root)
    rc = M.cmd_gravar(type("A", (), {"task": "T-999", "project": "dono-repo", "workspace": "default"})())
    assert rc == 0
    sent = json.loads(stub[1].read_text(encoding="utf-8").strip())
    assert sent["path"] == "tarefas/T-999.md" and sent["project"] == "dono-repo"
    assert not (tmp_path / "state" / M.QUEUE_NAME).exists()


def test_gravar_offline_queues_and_reenviar_flushes(tmp_path, stub, monkeypatch):
    root = make_repo(tmp_path)
    monkeypatch.setattr(M, "ROOT", root)
    args = type("A", (), {"task": "T-999", "project": "dono-repo", "workspace": "default"})()
    monkeypatch.setenv("STUB_RC", "1")
    assert M.cmd_gravar(args) == 3
    queue = tmp_path / "state" / M.QUEUE_NAME
    assert queue.exists() and len(queue.read_text(encoding="utf-8").splitlines()) == 1
    assert M.cmd_pendentes(None) == 3
    monkeypatch.setenv("STUB_RC", "0")
    assert M.cmd_reenviar(None) == 0
    assert not queue.exists()
    assert M.faltando(root) == [("T-999", ["episodio"])]      # a página saiu e ganhou marcador; o episódio ainda falta


def test_reenviar_keeps_items_that_still_fail(tmp_path, stub, monkeypatch):
    root = make_repo(tmp_path)
    monkeypatch.setattr(M, "ROOT", root)
    args = type("A", (), {"task": "T-999", "project": "dono-repo", "workspace": "default"})()
    monkeypatch.setenv("STUB_RC", "1")
    M.cmd_gravar(args)
    assert M.cmd_reenviar(None) == 3                      # continua offline: fila preservada
    assert M.cmd_pendentes(None) == 3


def test_gravar_refuses_secret_and_sends_nothing(tmp_path, stub, monkeypatch):
    root = make_repo(tmp_path, ata="# T-999\n\nchave sk-ant-api03-ABCDEFGHIJKLMNOPQRSTUV\n")
    monkeypatch.setattr(M, "ROOT", root)
    args = type("A", (), {"task": "T-999", "project": "dono-repo", "workspace": "default"})()
    assert M.cmd_gravar(args) == 4
    assert not stub[1].exists()
    assert not (tmp_path / "state" / M.QUEUE_NAME).exists()


def test_missing_ata_exits_2(tmp_path, stub, monkeypatch):
    root = make_repo(tmp_path)
    (root / "memory" / "atas" / "T-999.md").unlink()
    monkeypatch.setattr(M, "ROOT", root)
    args = type("A", (), {"task": "T-999", "project": "dono-repo", "workspace": "default"})()
    assert M.cmd_gravar(args) == 2


def test_project_name_from_git_remote(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "remote", "add", "origin",
                    "https://github.com/Dono-Exemplo/Meu-Repo.git"], check=True)
    assert M.project_from_remote(tmp_path) == "dono-exemplo-meu-repo"


def test_missing_binary_is_reported_not_crashing(tmp_path, monkeypatch):
    monkeypatch.setenv("AI_MEMORY_BIN", str(tmp_path / "nao_existe.exe"))
    ok, out = M.send({"path": "x"}, binary=str(tmp_path / "nao_existe.exe"))
    assert ok is False and out


def _episode_args(task="T-999"):
    return type("A", (), {"task": task, "project": "dono-repo", "workspace": "default"})()


def test_build_episode_has_routing_and_result(tmp_path):
    root = make_repo(tmp_path, ata="# T-999\n\n- Resultado: PASS\n")
    item = M.build_episode("T-999", root, "dono-repo", "default", "task-T-999")
    assert item["url"].startswith("/hook?event=stop&agent=other&session_id=task-T-999")
    assert "workspace=default" in item["url"] and "project=dono-repo" in item["url"]
    body = json.loads(item["body"])
    assert body["task_id"] == "T-999" and body["result"] == "PASS" and body["hook_event_name"] == "Stop"


def test_episodio_sends_batch_with_token_and_never_echoes_it(batch_server, tmp_path, monkeypatch):
    root = make_repo(tmp_path)
    monkeypatch.setattr(M, "ROOT", root)
    assert M.cmd_episodio(_episode_args()) == 0
    assert len(RECEIVED) == 1
    assert RECEIVED[0]["url"].startswith(M.server_url() + "/hook?event=stop")
    assert "session_id=task-T-999" in RECEIVED[0]["url"]


def test_send_batch_refuses_wrong_token_without_leaking(batch_server, tmp_path):
    item = M.build_episode("T-999", make_repo(tmp_path), "dono-repo", "default", "task-T-999")
    ok, detail = M.send_batch([item], M.server_url(), "token-errado")
    assert ok is False and "401" in detail and "token-errado" not in detail and TOKEN not in detail


def test_episodio_offline_queues_and_reenviar_flushes(batch_server, tmp_path, monkeypatch):
    root = make_repo(tmp_path)
    monkeypatch.setattr(M, "ROOT", root)
    monkeypatch.setenv("AI_MEMORY_SERVER_URL", "http://127.0.0.1:9")   # porta fechada: servidor fora
    assert M.cmd_episodio(_episode_args()) == 3
    queue = tmp_path / "state" / M.QUEUE_NAME
    entry = json.loads(queue.read_text(encoding="utf-8").splitlines()[0])
    assert entry["kind"] == "episodio" and TOKEN not in queue.read_text(encoding="utf-8")
    monkeypatch.setenv("AI_MEMORY_SERVER_URL", f"http://127.0.0.1:{batch_server.server_address[1]}")
    assert M.cmd_reenviar(None) == 0
    assert not queue.exists() and len(RECEIVED) == 1


def test_episodio_refuses_secret_and_queues_nothing(batch_server, tmp_path, monkeypatch):
    root = make_repo(tmp_path, ata="# T-999\n\n- Resultado: PASS\nchave sk-ant-api03-ABCDEFGHIJKLMNOPQRSTUV\n")
    monkeypatch.setattr(M, "ROOT", root)
    assert M.cmd_episodio(_episode_args()) == 4
    assert RECEIVED == [] and not (tmp_path / "state" / M.QUEUE_NAME).exists()


def test_missing_token_is_reported_and_queued(tmp_path, monkeypatch):
    root = make_repo(tmp_path)
    monkeypatch.setattr(M, "ROOT", root)
    monkeypatch.setenv("AI_MEMORY_DATA_DIR", str(tmp_path / "vazio"))
    monkeypatch.setenv("AGENT_STATE_DIR", str(tmp_path / "state"))
    with pytest.raises(FileNotFoundError, match="token do servidor ausente"):
        M.read_token(tmp_path / "vazio")
    assert M.cmd_episodio(_episode_args()) == 3
    assert (tmp_path / "state" / M.QUEUE_NAME).exists()


# --- checklist derivado das atas (marcadores versionados) ---------------------------------------------------------

def test_checklist_sem_marcador_e_marcador_invalidado_por_ata_nova(tmp_path):
    root = make_repo(tmp_path)
    assert M.faltando(root) == [("T-999", ["pagina", "episodio"])]
    sha = M.ata_sha("T-999", root)
    M.write_marker("T-999", "pagina", sha, root)
    M.write_marker("T-999", "episodio", sha, root)
    assert M.faltando(root) == []
    ata = root / "memory" / "atas" / "T-999.md"
    ata.write_text(ata.read_text(encoding="utf-8") + "\n- ajuste depois de gravar\n", encoding="utf-8")
    assert M.faltando(root) == [("T-999", ["pagina", "episodio"])]       # ata mudou: precisa gravar de novo


def test_gravar_ok_escreve_marcador_e_falha_nao(tmp_path, stub, monkeypatch):
    root = make_repo(tmp_path)
    monkeypatch.setattr(M, "ROOT", root)
    assert M.cmd_gravar(type("A", (), {"task": "T-999", "project": "p", "workspace": "default"})()) == 0
    assert "pagina" in M.read_marker("T-999", root) and "episodio" not in M.read_marker("T-999", root)


def test_falha_na_fila_nao_gera_marcador(tmp_path, monkeypatch):
    root = make_repo(tmp_path)
    monkeypatch.setattr(M, "ROOT", root)
    monkeypatch.setenv("AI_MEMORY_BIN", str(tmp_path / "nao-existe"))
    assert M.cmd_gravar(type("A", (), {"task": "T-999", "project": "p", "workspace": "default"})()) == 3
    assert M.read_marker("T-999", root) == {}


def test_codigo_zero_com_erro_no_texto_e_falha(tmp_path):
    bin_ = tmp_path / "fake.py"
    bin_.write_text('import sys\nprint(\'{"isError": true, "content": "boom"}\')\n', encoding="utf-8")
    ok, _ = M.send({"path": "x"}, str(bin_))
    assert not ok
