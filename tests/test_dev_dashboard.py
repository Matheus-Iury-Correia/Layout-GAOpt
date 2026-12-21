import ast
import contextlib
import http.server
import json
import runpy
import shutil
import sys
import threading
import urllib.request
from pathlib import Path

import pytest

from tools import dev_dashboard as dashboard


@contextlib.contextmanager
def serve_dashboard():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), dashboard.make_handler())
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def test_uses_only_standard_library():
    source = Path(dashboard.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported = {
        node.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for node in node.names
    }
    imported.update(
        node.module.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module
    )
    assert imported <= sys.stdlib_module_names


def test_detects_repository_root_when_script_is_at_root_or_in_tools(tmp_path):
    shutil.copyfile(dashboard.__file__, tmp_path / "dev_dashboard.py")
    (tmp_path / "AGENTS.md").write_text("", encoding="utf-8")
    root_namespace = runpy.run_path(str(tmp_path / "dev_dashboard.py"), run_name="dashboard_at_root")
    assert root_namespace["ROOT"] == tmp_path

    tools = tmp_path / "tools"
    tools.mkdir()
    shutil.copyfile(dashboard.__file__, tools / "dev_dashboard.py")
    tools_namespace = runpy.run_path(str(tools / "dev_dashboard.py"), run_name="dashboard_in_tools")
    assert tools_namespace["ROOT"] == tmp_path


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("", True),
        ("short", True),
        ("your_example_api_key_123456", True),
        ("AIzaSyA-real-looking-key-123456789", False),
        ("sk-ant-real-looking-key-123456", False),
    ],
)
def test_placeholder_detection(value, expected):
    assert dashboard.looks_placeholder(value) is expected


def test_read_env_file_exposes_names_not_values(monkeypatch, tmp_path):
    secret = "AIzaSyA-test-secret-value-123456"
    (tmp_path / ".env").write_text(
        f"GOOGLE_API_KEY={secret}\nGEMINI_MODEL=gemini-flash-latest\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(dashboard, "ROOT", tmp_path)

    names = dashboard.read_env_file()

    assert names == {"GOOGLE_API_KEY", "GEMINI_MODEL"}
    assert secret not in repr(names)


def test_status_payload_returns_cards_and_summary_when_checks_fail(monkeypatch):
    def broken_check():
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(dashboard, "QUICK_CHECKS", (broken_check,))

    payload = dashboard.status_payload()

    assert payload["cards"][0]["status"] == "fail"
    assert payload["summary"] == {"level": "fail", "fails": 1, "warns": 0}


def test_status_endpoint_does_not_expose_env_values(monkeypatch, tmp_path):
    secret = "AIzaSyA-status-secret-value-123456"
    (tmp_path / ".env").write_text(f"GOOGLE_API_KEY={secret}\n", encoding="utf-8")
    monkeypatch.setattr(dashboard, "ROOT", tmp_path)
    monkeypatch.setattr(dashboard, "run", lambda *args, **kwargs: (0, ""))
    monkeypatch.setattr(dashboard, "QUICK_CHECKS", (dashboard.check_env,))

    with serve_dashboard() as base_url:
        with urllib.request.urlopen(base_url + "/api/status") as response:
            body = response.read().decode("utf-8")

    assert response.status == 200
    assert secret not in body
    assert "GOOGLE_API_KEY" in body


def test_action_endpoint_redacts_action_output_and_does_not_log_secrets(monkeypatch, tmp_path, capsys):
    secret = "AIzaSyA-http-secret-value-123456"
    (tmp_path / ".env").write_text(f"GOOGLE_API_KEY={secret}\n", encoding="utf-8")
    monkeypatch.setattr(dashboard, "ROOT", tmp_path)
    monkeypatch.setitem(dashboard.ACTIONS, "verify", lambda: {"output": f"failure: {secret}"})

    with serve_dashboard() as base_url:
        request = urllib.request.Request(
            base_url + "/api/action?name=verify",
            data=b"",
            method="POST",
        )
        with urllib.request.urlopen(request) as response:
            body = response.read().decode("utf-8")

    assert secret not in body
    assert capsys.readouterr() == ("", "")


def test_unknown_action_does_not_echo_secret(monkeypatch, tmp_path):
    secret = "AIzaSyA-query-secret-value-123456"
    (tmp_path / ".env").write_text(f"GOOGLE_API_KEY={secret}\n", encoding="utf-8")
    monkeypatch.setattr(dashboard, "ROOT", tmp_path)

    with serve_dashboard() as base_url:
        request = urllib.request.Request(
            base_url + "/api/action?name=" + secret,
            data=b"",
            method="POST",
        )
        with urllib.request.urlopen(request) as response:
            body = response.read().decode("utf-8")

    assert secret not in body


def test_gemini_action_redacts_secret_from_subprocess_output(monkeypatch, tmp_path):
    secret = "AIzaSyA-action-secret-value-123456"
    (tmp_path / ".env").write_text(f"GOOGLE_API_KEY={secret}\n", encoding="utf-8")
    monkeypatch.setattr(dashboard, "ROOT", tmp_path)
    calls = iter([(0, "connector ready"), (1, f"request failed for {secret}")])
    monkeypatch.setattr(dashboard, "run", lambda *args, **kwargs: next(calls))

    result = dashboard.action_gemini()

    assert secret not in json.dumps(result)


def test_mcp_action_redacts_token_from_error(monkeypatch):
    token = "synthetic-memory-token-123456789"
    monkeypatch.setattr(dashboard, "port_open", lambda *args, **kwargs: True)
    monkeypatch.setattr(dashboard, "read_memory_token", lambda: token)

    def fail_rpc(*args, **kwargs):
        raise RuntimeError(f"request failed with Bearer {token}")

    monkeypatch.setattr(dashboard, "mcp_rpc", fail_rpc)

    result = dashboard.action_mcp()

    assert token not in json.dumps(result)


def test_main_binds_only_loopback_on_default_port(monkeypatch):
    captured = {}

    class FakeServer:
        def __init__(self, address, handler):
            captured["address"] = address

        def serve_forever(self):
            raise KeyboardInterrupt

        def server_close(self):
            pass

    monkeypatch.setattr(http.server, "ThreadingHTTPServer", FakeServer)
    monkeypatch.setattr(sys, "argv", ["dev_dashboard.py", "--no-browser"])

    assert dashboard.main() == 0
    assert captured["address"] == ("127.0.0.1", 8766)
