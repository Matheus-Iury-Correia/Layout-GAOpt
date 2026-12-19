"""Tabela de espaçamento condutor-condutor da IPC-2221 (Tabela 6-1), usada como PLACEHOLDER de referência até
existirem as regras reais do projeto. Valores em mm, tensão em V (DC ou pico AC) entre os condutores.

Fonte (consultada em 2026-12-18): tabela reproduzida em https://docs.rs/crate/pcb-toolkit/latest/source/src/spacing.rs
(conferida contra IPC-2221C pelo autor da crate) e coerente com
https://www.ema-eda.com/ema-resources/blog/pcb-clearance-and-creepage-distance-table/ (IPC-2221B).
É um mínimo de PROJETO para clearance (ar/superfície genérico); NÃO é certificação de segurança nem substitui
IEC 60664-1 / 62368-1 (creepage, grupo de material, grau de poluição, categoria de sobretensão).
"""
from __future__ import annotations

COLS = (15, 30, 50, 100, 150, 170, 250, 300, 500)

CATEGORIES = {
    "B1": ("Interna", (0.05, 0.05, 0.10, 0.10, 0.20, 0.20, 0.20, 0.20, 0.25), 0.0025),
    "B2": ("Externa sem cobertura, até 3050 m", (0.10, 0.10, 0.64, 0.64, 0.64, 1.25, 1.25, 1.25, 2.50), 0.005),
    "B3": ("Externa sem cobertura, acima de 3050 m / vácuo", (0.10, 0.10, 0.64, 1.50, 3.20, 3.20, 6.40, 12.50, 12.50), 0.025),
    "B4": ("Externa com máscara de solda", (0.075, 0.075, 0.30, 0.30, 0.80, 0.80, 0.80, 0.80, 1.60), 0.00305),
    "B5": ("Externa com cobertura conformal", (0.075, 0.075, 0.13, 0.13, 0.40, 0.40, 0.40, 0.40, 0.80), 0.00305),
    "A6": ("Terminal de componente, coberto", (0.13, 0.13, 0.13, 0.13, 0.40, 0.40, 0.40, 0.40, 0.80), 0.00305),
    "A7": ("Terminal de componente, sem cobertura, até 3050 m", (0.13, 0.25, 0.40, 0.50, 0.80, 0.80, 0.80, 0.80, 1.50), 0.00305),
    "A8": ("Terminal de componente, sem cobertura, acima de 3050 m", (0.13, 0.25, 0.80, 1.00, 1.60, 1.60, 1.60, 1.60, 3.00), 0.0061),
}


def spacing_nm(category: str, volts: float) -> int:
    """Espaçamento mínimo (nm) para `volts` entre condutores. 0 se a categoria for vazia."""
    if not category:
        return 0
    if category not in CATEGORIES:
        raise ValueError(f"categoria IPC-2221 desconhecida: {category}")
    _, vals, slope = CATEGORIES[category]
    v = abs(float(volts))
    for lim, mm in zip(COLS, vals):
        if v <= lim:
            return int(round(mm * 1e6))
    return int(round((vals[-1] + (v - 500.0) * slope) * 1e6))
