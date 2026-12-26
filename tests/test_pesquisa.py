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


def test_brief_novo_exige_decisoes_e_casos(tmp_path):
    base = EX.read_text(encoding="utf-8")
    f = tmp_path / "P-50-novo.md"
    f.write_text(base, encoding="utf-8")                        # sem as seções novas
    assert any("Decisões fechadas" in e for e in pc.checar(f))
    f.write_text(base.replace("## Fontes", "## Decisões fechadas para o implementador\n- Use X (A)\n\n## Casos de referência\n- 1 → 2\n\n## Fontes"), encoding="utf-8")
    assert pc.checar(f) == []
    f.write_text(base.replace("## Fontes", "## Decisões fechadas para o implementador\n- Use X (A)\n\n## Casos de referência\n- sem seta\n\n## Fontes"), encoding="utf-8")
    assert any("Casos de referência" in e for e in pc.checar(f))
