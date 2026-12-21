"""Testes de tools/memoria.py (ADR-009). Usa um binário falso: não depende do servidor ai-memory."""
import json
import subprocess
from pathlib import Path

import pytest

from tools import memoria as M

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
    assert M.cmd_pendentes(None) == 0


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
