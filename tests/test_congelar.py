"""Congelar componentes: posicionar+travar na mesma edição, comentário de motivo, GA não move peça travada."""
from app import boards as B
from app import netlist as NL
from engine.ga import GAConfig, run
from engine.model import all_placements


def test_place_e_lock_mesma_edicao():
    board, initial = B.load("halfbridge")
    b2, init2, rep = NL.apply_netlist(board, initial, {"place": [{"ref": "Q1", "x": 0, "y": 0, "rot": 90}], "lock": ["Q1"],
                                                       "notes": {"Q1": "furo do parafuso de dissipação"}})
    q1 = next(c for c in b2.components if c.ref == "Q1")
    assert q1.fixed is not None and (q1.fixed.x, q1.fixed.y, q1.fixed.rot) == (0, 0, 90)
    assert rep["frozen"] == [{"ref": "Q1", "note": "furo do parafuso de dissipação"}]
    assert rep["hash_before"] == rep["hash_after"]        # netlist (ligações) intacta


def test_note_so_apresentacao_e_limite():
    board, initial = B.load("halfbridge")
    _, _, rep = NL.apply_netlist(board, initial, {"lock": ["Q1"], "notes": {"Q1": "x" * 500, "ZZ": "ref inexistente"}})
    assert len(rep["frozen"][0]["note"]) == 300


def test_ga_nao_move_peca_travada():
    board, initial = B.load("halfbridge")
    b2, init2, _ = NL.apply_netlist(board, initial, {"place": [{"ref": "Q1", "x": 0, "y": 0, "rot": 0}], "lock": ["Q1"]})
    P, H = run(b2, GAConfig(pop=6, max_evals=20, seed=1, max_seconds=120), init2)
    assert H.rows
    for a in H.archive:
        assert "Q1" not in a[3].ev.placements          # peça travada não é variável do GA
        q = all_placements(b2, a[3].ev.placements)["Q1"]
        assert (q.x, q.y, q.rot) == (0, 0, 0)
