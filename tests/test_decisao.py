"""Consolidação de decisões das atas (sem LLM, idempotente)."""
from tools import decisao


def test_consolida_e_e_idempotente(tmp_path):
    (tmp_path / "memory" / "atas").mkdir(parents=True)
    (tmp_path / "memory" / "DECISOES.md").write_text("# x\n| R-01 | a | b |\n", encoding="utf-8")
    (tmp_path / "memory" / "atas" / "T-100.md").write_text(
        "- Resultado: PASS\n- Decisão: R-99 | usar X | teste | com barra\n- Decisão: R-01 | repetida | z\n", encoding="utf-8")
    assert decisao.consolidar(tmp_path) == 1
    out = (tmp_path / "memory" / "DECISOES.md").read_text(encoding="utf-8")
    assert "| R-99 | usar X | teste / com barra (T-100) |" in out and out.count("R-01") == 1
    assert decisao.consolidar(tmp_path) == 0
