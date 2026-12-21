from pathlib import Path

import pytest

try:
    import tomllib
except ModuleNotFoundError:
    pytest.skip("tomllib está disponível na biblioteca padrão a partir do Python 3.11", allow_module_level=True)


ROOT = Path(__file__).resolve().parent.parent


def project_metadata():
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def test_runtime_dependencies_remain_numpy_only():
    metadata = project_metadata()["project"]

    assert metadata["dependencies"] == ["numpy"]


def test_agent_dependencies_are_in_their_own_optional_group():
    optional = project_metadata()["project"]["optional-dependencies"]
    agents = {requirement.split(">=")[0] for requirement in optional["dev-agents"]}
    development = {requirement.split(">=")[0] for requirement in optional["dev"]}
    expected = {
        "langchain",
        "langgraph",
        "langchain-google-genai",
        "langchain-mcp-adapters",
        "langgraph-checkpoint-sqlite",
        "python-dotenv",
    }

    assert agents == expected
    assert development == {"pytest", "ruff"}
    assert development.isdisjoint(agents)
    assert "langchain-anthropic" not in {
        requirement.split(">=")[0]
        for group in optional.values()
        for requirement in group
    }
