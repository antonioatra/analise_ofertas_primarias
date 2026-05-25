"""Camada 2 — Detecção de anomalias estatísticas em ofertas RF.

Decisão D12: regras estatísticas simples + thresholds auditáveis. Sem ML
supervisionado, sem promessa de sofisticação que o prazo do projeto não comporta.
Anomalias em critérios `confianca: baixa` são marcadas indicativas (não
acionáveis) pelo `opportunity.py` (D14.5) — overfitting narrativo bloqueado
por construção.

Detectores (manual §5):
1. **Residual XAI anômalo** — z(residual_emissor) contra distribuição de
   residuais do mesmo rating. Threshold |z| ≥ 2.
2. **Spread vs média por tipo** — z(spread_vs_media) contra distribuição do
   mesmo tipo (CRI, CRA, Debênture, NC, LF). Threshold |z| ≥ 2.
3. **Prêmio sobre secundário top decil** — flag categórico quando o prêmio
   da oferta está no top 10% da distribuição ANBIMA secundária.

Em produção, as distribuições vêm do agregador R160 (rating) + screener
ANBIMA (tipo). Em testes, fixtures inline.
"""
from __future__ import annotations

from typing import Mapping, Sequence

from .distribuicoes import confianca_de, magnitude_anomalia, z_score
from .models import AnomalyFlag, Oferta, XAIDriver

# Fator emitido por `ml/xai_explainer.explain_oferta_rf` para o residual.
FATOR_RESIDUAL = "Spread emissor-específico (residual)"
THRESHOLD_Z_DEFAULT = 2.0
N_MINIMO_PARA_Z = 5         # abaixo disso z não é confiável → suprime flag
JANELA_PADRAO_DIAS = 365    # 12m: padrão pra confiança em ambos os detectores


def _extrair_residual_signed(drivers: Sequence[XAIDriver]) -> float | None:
    """Recupera o valor com sinal do driver de residual.

    `XAIDriver.impacto` é sempre positivo; o sinal vive em `tipo`
    ('adicao' = +, 'subtracao' = −, 'base' = +). Devolve None se o driver
    não está na lista (decomposição ausente).
    """
    for d in drivers:
        if d.fator == FATOR_RESIDUAL:
            return d.impacto if d.tipo != "subtracao" else -d.impacto
    return None


def _detector_residual_xai(
    oferta: Oferta,
    drivers_xai: Sequence[XAIDriver],
    dist_por_rating: Mapping[str, Sequence[float]],
    threshold_z: float,
) -> AnomalyFlag | None:
    """Detector 1 (manual §5.1). Retorna flag se |z| ≥ threshold, senão None."""
    residual = _extrair_residual_signed(drivers_xai)
    if residual is None:
        return None
    dist = list(dist_por_rating.get(oferta.rating, []))
    if len(dist) < N_MINIMO_PARA_Z:
        return None
    z = z_score(residual, dist)
    if z is None or abs(z) < threshold_z:
        return None
    direcao = "acima" if residual > 0 else "abaixo"
    return AnomalyFlag(
        criterio=f"residual_emissor::{oferta.rating}",
        valor=round(residual, 3),
        z_score=round(z, 2),
        magnitude=magnitude_anomalia(z),
        confianca=confianca_de(len(dist), JANELA_PADRAO_DIAS),
        explicacao=(
            f"Residual emissor {residual:+.2f}pp para rating {oferta.rating} "
            f"está {abs(z):.1f}σ {direcao} da média histórica (N={len(dist)}). "
            "Drivers curva DI + prêmio prazo + prêmio crédito + sentiment "
            f"não explicam a TEA — possível {'mispricing favorável' if residual > 0 else 'informação privada negativa'}."
        ),
    )


def _detector_spread_vs_tipo(
    oferta: Oferta,
    dist_por_tipo: Mapping[str, Sequence[float]],
    threshold_z: float,
) -> AnomalyFlag | None:
    """Detector 2 (manual §5.2). Retorna flag se |z| ≥ threshold, senão None."""
    dist = list(dist_por_tipo.get(oferta.tipo, []))
    if len(dist) < N_MINIMO_PARA_Z:
        return None
    spread = oferta.spread_vs_media
    z = z_score(spread, dist)
    if z is None or abs(z) < threshold_z:
        return None
    direcao = "acima" if spread > 0 else "abaixo"
    return AnomalyFlag(
        criterio=f"spread_vs_tipo::{oferta.tipo}",
        valor=round(spread, 3),
        z_score=round(z, 2),
        magnitude=magnitude_anomalia(z),
        confianca=confianca_de(len(dist), JANELA_PADRAO_DIAS),
        explicacao=(
            f"Spread {spread:+.2f}pp da oferta {oferta.tipo} está {abs(z):.1f}σ "
            f"{direcao} da média do mesmo tipo (N={len(dist)})."
        ),
    )


def _detector_premio_secundario_top_decil(
    oferta: Oferta,
    dist_premio_bps: Sequence[float],
) -> AnomalyFlag | None:
    """Detector 3 (manual §5.3). Flag categórico — top 10% da distribuição.

    Só emite se houver pelo menos 10 observações (decil exige amostra).
    """
    if oferta.premio_bps is None:
        return None
    n = len(dist_premio_bps)
    if n < 10:
        return None
    ordenada = sorted(dist_premio_bps)
    idx_p90 = int(n * 0.9)
    p90 = ordenada[idx_p90] if idx_p90 < n else ordenada[-1]
    if oferta.premio_bps < p90:
        return None
    z = z_score(float(oferta.premio_bps), dist_premio_bps) or 2.0
    return AnomalyFlag(
        criterio="premio_secundario_top_decil",
        valor=float(oferta.premio_bps),
        z_score=round(z, 2),
        magnitude=magnitude_anomalia(z),
        confianca=confianca_de(n, JANELA_PADRAO_DIAS),
        explicacao=(
            f"Prêmio {oferta.premio_bps:+d}bps sobre secundário está no top decil "
            f"da distribuição ANBIMA (P90={p90:.0f}bps, N={n}). "
            "Oferta pagando substancialmente mais que pares líquidos no secundário."
        ),
    )


def detectar_anomalias(
    oferta: Oferta,
    drivers_xai: Sequence[XAIDriver],
    *,
    distribuicoes: Mapping[str, object] | None = None,
    threshold_z: float = THRESHOLD_Z_DEFAULT,
) -> list[AnomalyFlag]:
    """Roda os 3 detectores e retorna flags emitidas.

    Args:
        oferta: oferta RF analisada.
        drivers_xai: saída de `ml/xai_explainer.explain_oferta_rf` para
            extrair o residual. Pode ser lista vazia — detector 1 só não emite.
        distribuicoes: dicionário com as séries históricas. Chaves esperadas:
            - `residual_por_rating: dict[rating, list[float]]`
            - `spread_por_tipo: dict[tipo, list[float]]`
            - `premio_secundario_dist: list[float]` (opcional)
            Em produção, vem do agregador R160 + ANBIMA secundário.
        threshold_z: corte para detectores baseados em z-score. Padrão |z|≥2.

    Returns:
        Lista de `AnomalyFlag` na ordem dos detectores. Lista vazia quando
        nenhum detector emite (ofertas "normais" / dados insuficientes).
    """
    distribuicoes = distribuicoes or {}
    dist_rating: Mapping[str, Sequence[float]] = (
        distribuicoes.get("residual_por_rating") or {}  # type: ignore[assignment]
    )
    dist_tipo: Mapping[str, Sequence[float]] = (
        distribuicoes.get("spread_por_tipo") or {}  # type: ignore[assignment]
    )
    dist_premio: Sequence[float] = (
        distribuicoes.get("premio_secundario_dist") or []  # type: ignore[assignment]
    )

    flags: list[AnomalyFlag] = []
    f1 = _detector_residual_xai(oferta, drivers_xai, dist_rating, threshold_z)
    if f1 is not None:
        flags.append(f1)
    f2 = _detector_spread_vs_tipo(oferta, dist_tipo, threshold_z)
    if f2 is not None:
        flags.append(f2)
    f3 = _detector_premio_secundario_top_decil(oferta, dist_premio)
    if f3 is not None:
        flags.append(f3)
    return flags
