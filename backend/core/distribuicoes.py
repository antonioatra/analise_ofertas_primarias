"""Funções estatísticas puras para o scoring v2.

Sem I/O. Todas operam sobre listas/arrays já materializados — quem busca os
dados é o caller (em produção, agregador sobre R160 com cache 90d; em testes,
fixtures inline). Mantém scoring.py auditável: nenhuma fórmula esconde
fetch de rede.

Decisão D12: confiança calculada a partir de (amostra, janela_dias). Anomalias
em critérios `confianca: baixa` são rotuladas indicativas (não acionáveis) pelo
opportunity.py.
"""
from __future__ import annotations

import math
from typing import Literal, Sequence

ConfiancaScore = Literal["baixa", "media", "alta"]


def percentile_rank(valor: float, dist: Sequence[float]) -> float:
    """Posição relativa de `valor` na distribuição, em [0, 1].

    Empate conta meio peso (definição padrão de Hazen). Distribuição vazia
    retorna 0.5 (neutro) — quem chama deve checar `len(dist)` antes de inferir
    qualquer coisa sobre confiança.
    """
    n = len(dist)
    if n == 0:
        return 0.5
    abaixo = sum(1 for x in dist if x < valor)
    iguais = sum(1 for x in dist if x == valor)
    return (abaixo + 0.5 * iguais) / n


def media(dist: Sequence[float]) -> float:
    if not dist:
        return 0.0
    return sum(dist) / len(dist)


def desvio_padrao(dist: Sequence[float]) -> float:
    """Desvio padrão amostral (ddof=1). Retorna 0 para N<2."""
    n = len(dist)
    if n < 2:
        return 0.0
    m = media(dist)
    var = sum((x - m) ** 2 for x in dist) / (n - 1)
    return math.sqrt(var)


def z_score(valor: float, dist: Sequence[float]) -> float | None:
    """z = (valor - mean) / std. None se std==0 ou N<2."""
    std = desvio_padrao(dist)
    if std == 0:
        return None
    return (valor - media(dist)) / std


def confianca_de(amostra: int, janela_dias: int) -> ConfiancaScore:
    """Regra do manual §1: baixa se N<5 OU janela<90d; media se 5≤N<20; alta se N≥20."""
    if amostra < 5 or janela_dias < 90:
        return "baixa"
    if amostra < 20:
        return "media"
    return "alta"


def score_1_5_de_percentil(p: float) -> float:
    """Map [0,1] → [1,5] linear. p=0 → 1, p=1 → 5, p=0.5 → 3."""
    return 1.0 + 4.0 * max(0.0, min(1.0, p))


def score_1_5_sigmoide(valor: float, centro: float = 0.0, escala: float = 1.0) -> float:
    """Sigmoide centrada em `centro` mapeada para [1, 5].

    score(centro) = 3 (neutro). Quanto maior `valor - centro`, mais perto de 5.
    `escala` controla a inclinação: valores em |valor-centro| ~ 2*escala saturam.
    """
    z = (valor - centro) / escala
    s = 1.0 / (1.0 + math.exp(-z))  # [0, 1]
    return 1.0 + 4.0 * s


def score_por_bandas(valor: float, bandas: list[tuple[float, float, float]], default: float) -> float:
    """Mapeia `valor` para um score discreto via bandas [low, high, score).

    Usa intervalo semi-aberto [low, high). A primeira banda cuja janela contém
    `valor` define o score. Se nenhuma bate, retorna `default`.
    """
    for low, high, score in bandas:
        if low <= valor < high:
            return score
    return default


def magnitude_anomalia(z: float) -> Literal["moderada", "forte", "extrema"]:
    """Decisão D13.5: |z|∈[2,3) moderada, [3,4) forte, ≥4 extrema."""
    abs_z = abs(z)
    if abs_z >= 4:
        return "extrema"
    if abs_z >= 3:
        return "forte"
    return "moderada"
