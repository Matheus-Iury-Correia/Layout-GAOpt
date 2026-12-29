"""Legalização com busca ampla (T-067): placas com folgas grandes entre classes ficam legais; placas folgadas não mudam."""
from __future__ import annotations

from dataclasses import replace

import numpy as np

from app import boards
from engine.ga import Problem
from engine.model import Rect, mm


def _conf(p: Problem, n: int, seed: int = 0) -> list[int]:
    rng = np.random.default_rng(seed)
    return [p.conflicts(p.legalize(p.random_ind(rng), rng)) for _ in range(n)]


def test_a_uart_isolada_sorteios_ficam_legais():
    b, _ = boards.load("uart_isolada")
    assert _conf(Problem(b), 20) == [0] * 20


def test_b_placa_folgada_nao_muda(monkeypatch):
    b, _ = boards.load("chain6")
    p = Problem(b)
    novo = []
    rng = np.random.default_rng(3)
    for _ in range(15):
        novo.append(p.legalize(p.random_ind(rng), rng).pos.copy())
    monkeypatch.setattr(Problem, "_far_slot", lambda *a, **k: None)   # comportamento anterior à T-067
    rng = np.random.default_rng(3)
    for i in range(15):
        assert (p.legalize(p.random_ind(rng), rng).pos == novo[i]).all()


def test_c_regiao_pequena_termina_e_deixa_conflitos():
    b, _ = boards.load("uart_isolada")
    b = replace(b, region=Rect(-mm(8), -mm(8), mm(8), mm(8)))
    c = _conf(Problem(b), 3)
    assert all(x > 0 for x in c)
