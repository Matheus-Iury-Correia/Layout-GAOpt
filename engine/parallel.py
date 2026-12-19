"""Contexto de multiprocessamento portátil: `fork` onde existe (Linux/macOS), `spawn` no Windows.
Força um modo com a variável de ambiente PCBC_MP=fork|spawn (usado nos testes)."""
from __future__ import annotations

import multiprocessing as mp
import os


def context():
    m = os.environ.get("PCBC_MP") or ("fork" if "fork" in mp.get_all_start_methods() else "spawn")
    return mp.get_context(m)
