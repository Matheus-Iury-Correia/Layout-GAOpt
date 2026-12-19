"""Cache de execuções e registro de experimentos (ADR-006): nada roda duas vezes por engano."""
from __future__ import annotations

import hashlib
import json
import subprocess
import time
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "experiments" / "cache"
REGISTRO = ROOT / "experiments" / "registro.jsonl"


def engine_hash() -> str:
    h = hashlib.sha1()
    for p in sorted((ROOT / "engine").glob("*.py")):
        h.update(p.read_bytes())
    return h.hexdigest()[:10]


def commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    except Exception:
        return "?"


def run_key(board: str, cfg) -> str:
    from engine import RESULT_COMPAT
    d = asdict(cfg)
    d.pop("eval_workers", None)          # não altera resultados
    if not d.get("diag"):
        d.pop("diag", None)               # campo novo: desligado não muda a chave das execuções antigas
    d.pop("max_seconds", None)           # só encerra mais cedo; execuções interrompidas não vão para o cache
    blob = json.dumps({"board": board, "cfg": d, "compat": RESULT_COMPAT}, sort_keys=True)
    return hashlib.sha1(blob.encode()).hexdigest()[:16]


def load(key: str):
    f = CACHE / f"{key}.json"
    return json.loads(f.read_text()) if f.exists() else None


def store(key: str, result: dict, origem: str = "executado") -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    result = dict(result, _meta=dict(origem=origem, data=time.strftime("%Y-%m-%d"), commit=commit(), engine=engine_hash()))
    (CACHE / f"{key}.json").write_text(json.dumps(result))


def registrar(entry: dict) -> None:
    REGISTRO.parent.mkdir(parents=True, exist_ok=True)
    entry = dict(entry, data=time.strftime("%Y-%m-%d %H:%M"), commit=commit(), engine=engine_hash())
    with REGISTRO.open("a") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
