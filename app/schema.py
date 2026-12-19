"""Parâmetros expostos na interface (o front-end monta o formulário a partir deste esquema) e presets."""
from __future__ import annotations

from dataclasses import fields

from engine.ga import GAConfig

PARAMS = [
    # Orçamento
    dict(key="max_evals", label="Avaliações (orçamento)", type="int", min=20, max=20000, group="Orçamento", help="Cada avaliação posiciona e roteia um layout."),
    dict(key="max_seconds", label="Parada forçada (s)", type="float", min=5, max=3600, group="Orçamento", help="Encerra por relógio mantendo o que já foi achado. Máx. 3600 s."),
    dict(key="pop", label="População", type="int", min=6, max=200, group="Orçamento"),
    dict(key="seed", label="Semente", type="int", min=0, max=10**6, group="Orçamento"),
    dict(key="eval_workers", label="Processos de avaliação", type="int", min=1, max=8, group="Orçamento"),
    # Seleção
    dict(key="mode", label="Modo de seleção", type="enum", options=["penalized", "deb"], group="Seleção", help="penalized: área penalizada por pinos abertos; deb: regras de dominância com restrição."),
    dict(key="alpha", label="α penalidade de área", type="float", min=0, max=10, group="Seleção"),
    dict(key="beta", label="β penalidade de comprimento", type="float", min=0, max=10, group="Seleção"),
    dict(key="rescue_k", label="Resgate (indivíduos/geração)", type="int", min=0, max=10, group="Seleção"),
    dict(key="rescue_steps", label="Resgate: passos", type="int", min=1, max=20, group="Seleção"),
    dict(key="rescue_growth", label="Resgate: crescimento", type="float", min=0, max=0.5, group="Seleção"),
    dict(key="rescue_cap", label="Resgate: fração aberta máx.", type="float", min=0, max=1, group="Seleção"),
    # Evolução
    dict(key="islands", label="Ilhas", type="int", min=1, max=8, group="Evolução"),
    dict(key="migrate_every", label="Migração (gerações)", type="int", min=1, max=50, group="Evolução"),
    dict(key="stagnation", label="Reinício por estagnação (gerações; 0 = off)", type="int", min=0, max=50, group="Evolução"),
    dict(key="restart_frac", label="Fração reiniciada", type="float", min=0, max=1, group="Evolução"),
    dict(key="adaptive_sigma", label="σ adaptativo", type="bool", group="Evolução"),
    dict(key="sigma_mm", label="σ da mutação (mm)", type="float", min=0.1, max=20, group="Evolução"),
    dict(key="p_attract", label="Prob. de atração (netlist)", type="float", min=0, max=1, group="Evolução"),
    dict(key="p_compact", label="Prob. de compactação na mutação", type="float", min=0, max=1, group="Evolução"),
    dict(key="qd_frac", label="Fração de pais por nicho (QD)", type="float", min=0, max=1, group="Evolução"),
    dict(key="random_search", label="Baseline: busca aleatória + compactação", type="bool", group="Evolução"),
    # Sementes e filtros
    dict(key="seed_mode", label="Sementes", type="enum", options=["mixed", "random"], group="Sementes"),
    dict(key="analytic_frac", label="Fração de sementes analíticas", type="float", min=0, max=1, group="Sementes"),
    dict(key="order_seeds", label="Fração de sementes com ordem heurística", type="float", min=0, max=1, group="Sementes"),
    dict(key="compact_frac", label="Fração com compactação local", type="float", min=0, max=1, group="Sementes"),
    dict(key="prescreen", label="Pré-triagem", type="enum", options=["area_hpwl", "rudy"], group="Sementes"),
    dict(key="oversample", label="Sobreamostragem da pré-triagem", type="int", min=1, max=6, group="Sementes"),
    # Roteador
    dict(key="diag", label="Trilhas a 45° (além de 90°)", type="bool", group="Roteador", help="Passos diagonais na mesma grade de 0,25 mm. ≈2× mais lento por avaliação; trilhas ~10% mais curtas, ~10% mais vias (ver docs)."),
    dict(key="ripup", label="Rip-up (tentativas; 0 = guloso)", type="int", min=0, max=300, group="Roteador"),
    dict(key="polish", label="Passadas de polimento", type="int", min=0, max=4, group="Roteador"),
    dict(key="max_expand", label="Expansões máx. por conexão (A*)", type="int", min=2000, max=400000, group="Roteador"),
    dict(key="wrong", label="Penalidade contra a direção preferida", type="int", min=0, max=10, group="Roteador", help="Usa H/V/H por camada quando > 0."),
    dict(key="order_k", label="Busca de ordem por geração", type="int", min=0, max=10, group="Roteador"),
    dict(key="order_budget", label="Busca de ordem: roteamentos por indivíduo", type="int", min=1, max=40, group="Roteador"),
]
_ALLOWED = {p["key"]: p for p in PARAMS}

PRESETS = {
    "recomendado": dict(GAConfig.recommended().__dict__, max_evals=600, max_seconds=900.0),
    "rapido": dict(GAConfig.recommended().__dict__, max_evals=120, pop=12, max_seconds=120.0),
    "com_45graus": dict(GAConfig.recommended(diag=True).__dict__, max_evals=600, max_seconds=900.0),
    "sem_ripup": dict(GAConfig.recommended(ripup=0).__dict__, max_evals=600, max_seconds=900.0),
    "baseline_aleatorio": dict(GAConfig.recommended(random_search=True).__dict__, max_evals=600, max_seconds=900.0),
}
PRESET_LABELS = {"recomendado": "Recomendado (K: ilhas + compactação + rip-up)", "rapido": "Rápido (teste)", "com_45graus": "Recomendado + trilhas a 45°",
                 "sem_ripup": "Sem rip-up", "baseline_aleatorio": "Baseline aleatório + compactação"}


def schema() -> dict:
    keep = {p["key"] for p in PARAMS}
    pre = {k: {a: b for a, b in v.items() if a in keep} for k, v in PRESETS.items()}
    return {"params": PARAMS, "presets": pre, "preset_labels": PRESET_LABELS, "default_preset": "recomendado"}


def build_config(params: dict) -> GAConfig:
    """Valida e limita os parâmetros recebidos (nunca confia no cliente)."""
    base = dict(PRESETS["recomendado"])
    names = {f.name for f in fields(GAConfig)}
    for k, v in (params or {}).items():
        spec = _ALLOWED.get(k)
        if spec is None or k not in names:
            raise ValueError(f"parâmetro desconhecido: {k}")
        if k == "wrong":
            base["prefdir"] = ("H", "V", "H") if int(v) > 0 else ()
        t = spec["type"]
        if t == "int":
            v = int(v)
        elif t == "float":
            v = float(v)
        elif t == "bool":
            v = bool(v)
        elif t == "enum":
            if v not in spec["options"]:
                raise ValueError(f"{k}: valor inválido")
        if t in ("int", "float") and not (spec["min"] <= v <= spec["max"]):
            raise ValueError(f"{k} fora de [{spec['min']}, {spec['max']}]")
        base[k] = v
    base["max_seconds"] = min(float(base["max_seconds"]), 3600.0)   # R: hard stop de 1 h
    base["eval_workers"] = min(int(base["eval_workers"]), 8)
    return GAConfig(**base)
