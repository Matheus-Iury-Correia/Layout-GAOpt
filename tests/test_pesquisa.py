"""Formato dos briefs de pesquisa e bloco de memória enxuto."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import memo  # noqa: E402
import pesquisa_check as pc  # noqa: E402

EX = Path(__file__).resolve().parent.parent / "docs" / "pesquisa" / "P-00-exemplo.md"


def test_exemplo_valido():
    assert pc.checar(EX) == []


def test_brief_ruim_falha(tmp_path):
    f = tmp_path / "P-99.md"
    f.write_text("# x\n## Digest\n- a\n", encoding="utf-8")
    assert pc.checar(f)


def test_memo_respeita_teto():
    out = memo.montar(["P-00"], max_tokens=10)
    assert len(out) <= 40
