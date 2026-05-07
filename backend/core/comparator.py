"""Diferencial 7 — Comparador de ofertas primárias.

Recebe 2 `Oferta` e devolve `ComparacaoOfertas` com:
- decomposição critério a critério (taxa, rating, lastro, prêmio, urgência, score, ...)
- vencedor por critério com explicação curta
- score ponderado A vs B (0–100)
- vencedor geral
- síntese determinística (substituível pelo LLM em v1)
- recomendações por perfil (conservador / arrojado)
"""
from __future__ import annotations

from .math_engine import to_tea
from .models import (
    ComparacaoOfertas,
    CriterioComparacao,
    Oferta,
    VencedorCriterio,
)

# Pesos de cada critério (somam ~1.0). Critérios "n/a" são removidos do
# denominador automaticamente pra não distorcer o score.
PESO_TEA = 0.30
PESO_SCORE_OPORTUNIDADE = 0.20
PESO_RATING = 0.15
PESO_LASTRO = 0.10
PESO_PREMIO_PRIMARIO_SECUNDARIO = 0.10
PESO_URGENCIA = 0.05
PESO_VALOR_MINIMO = 0.05
PESO_INCENTIVO_FISCAL = 0.05

# Ordem de rating: índice menor = melhor
RATING_ORDER = {
    "AAA": 0, "AA+": 1, "AA": 2, "AA-": 3,
    "A+": 4, "A": 5, "A-": 6,
    "BBB+": 7, "BBB": 8, "BBB-": 9,
    "BB+": 10, "BB": 11, "BB-": 12,
    "B": 13,
}


# ============================================================
# Helpers
# ============================================================

def _vencedor(a_melhor: bool | None) -> VencedorCriterio:
    """Mapeia bool tri-state → vencedor."""
    if a_melhor is None:
        return "empate"
    return "A" if a_melhor else "B"


def _rating_idx(r: str) -> int:
    return RATING_ORDER.get(r.upper(), 99)


def _bps(x: float) -> str:
    sinal = "+" if x >= 0 else ""
    return f"{sinal}{x:.0f} bps"


# ============================================================
# Critérios individuais
# ============================================================

def _criterio_tea(a: Oferta, b: Oferta, cdi_anual: float, ipca_anual: float) -> CriterioComparacao:
    tea_a = to_tea(a.indexador, a.taxa, cdi_anual=cdi_anual, ipca_anual=ipca_anual)
    tea_b = to_tea(b.indexador, b.taxa, cdi_anual=cdi_anual, ipca_anual=ipca_anual)
    diff = tea_a - tea_b
    if abs(diff) < 0.05:
        v: VencedorCriterio = "empate"
        explic = f"TEA praticamente idênticas ({_bps(diff*100)})."
    else:
        v = _vencedor(tea_a > tea_b)
        winner = "A" if tea_a > tea_b else "B"
        explic = f"TEA da oferta {winner} é {abs(diff):.2f} pp maior, sob mesmas hipóteses macro."
    return CriterioComparacao(
        criterio="Taxa Efetiva Anual (TEA)",
        valor_a=f"{tea_a:.2f}% a.a.",
        valor_b=f"{tea_b:.2f}% a.a.",
        vencedor=v,
        explicacao=explic,
        peso=PESO_TEA,
    )


def _criterio_score(a: Oferta, b: Oferta) -> CriterioComparacao:
    diff = a.score_oportunidade - b.score_oportunidade
    if abs(diff) < 3:
        v: VencedorCriterio = "empate"
        explic = "Scores estatisticamente equivalentes."
    else:
        v = _vencedor(a.score_oportunidade > b.score_oportunidade)
        explic = (
            f"Score (modelo de oportunidade) favorece "
            f"{'A' if a.score_oportunidade > b.score_oportunidade else 'B'} "
            f"em {abs(diff):.0f} pontos."
        )
    return CriterioComparacao(
        criterio="Score de Oportunidade",
        valor_a=f"{a.score_oportunidade:.0f}/100",
        valor_b=f"{b.score_oportunidade:.0f}/100",
        vencedor=v,
        explicacao=explic,
        peso=PESO_SCORE_OPORTUNIDADE,
    )


def _criterio_rating(a: Oferta, b: Oferta) -> CriterioComparacao:
    ra, rb = _rating_idx(a.rating), _rating_idx(b.rating)
    if ra == rb:
        v: VencedorCriterio = "empate"
        explic = f"Mesmo rating ({a.rating}); risco de crédito comparável."
    else:
        v = _vencedor(ra < rb)  # menor índice = melhor rating
        winner = "A" if ra < rb else "B"
        explic = f"Rating de {winner} é superior — menor risco de crédito."
    return CriterioComparacao(
        criterio="Rating de Crédito",
        valor_a=a.rating,
        valor_b=b.rating,
        vencedor=v,
        explicacao=explic,
        peso=PESO_RATING,
    )


def _criterio_lastro(a: Oferta, b: Oferta) -> CriterioComparacao:
    """Diferencial 1 entrando como dimensão da comparação."""
    if a.lastro is None and b.lastro is None:
        return CriterioComparacao(
            criterio="Qualidade do Lastro",
            valor_a="n/a",
            valor_b="n/a",
            vencedor="n/a",
            explicacao="Nenhuma das ofertas é CRI/CRA.",
            peso=PESO_LASTRO,
        )
    if a.lastro is None or b.lastro is None:
        v: VencedorCriterio = "B" if a.lastro is None else "A"
        ofert_estrut = "B" if v == "B" else "A"
        return CriterioComparacao(
            criterio="Qualidade do Lastro",
            valor_a=f"{a.lastro.quality_score:.0f}/100" if a.lastro else "sem lastro",
            valor_b=f"{b.lastro.quality_score:.0f}/100" if b.lastro else "sem lastro",
            vencedor=v,
            explicacao=f"Apenas a oferta {ofert_estrut} tem lastro estruturado (CRI/CRA).",
            peso=PESO_LASTRO,
        )
    diff = a.lastro.quality_score - b.lastro.quality_score
    if abs(diff) < 5:
        v = "empate"
        explic = "Qualidade de lastro equivalente."
    else:
        v = _vencedor(a.lastro.quality_score > b.lastro.quality_score)
        winner = "A" if a.lastro.quality_score > b.lastro.quality_score else "B"
        explic = (
            f"Lastro de {winner} tem score {abs(diff):.0f} pts superior — "
            f"setor {a.lastro.setor if winner == 'A' else b.lastro.setor}."
        )
    return CriterioComparacao(
        criterio="Qualidade do Lastro",
        valor_a=f"{a.lastro.quality_score:.0f}/100 ({a.lastro.setor})",
        valor_b=f"{b.lastro.quality_score:.0f}/100 ({b.lastro.setor})",
        vencedor=v,
        explicacao=explic,
        peso=PESO_LASTRO,
    )


def _criterio_premio(a: Oferta, b: Oferta) -> CriterioComparacao:
    """Diferencial 2 entrando como dimensão da comparação.

    Maior `premio_bps` positivo = primária paga mais que secundário (melhor pro investidor).
    """
    if a.premio_bps is None and b.premio_bps is None:
        return CriterioComparacao(
            criterio="Prêmio Primário ↔ Secundário",
            valor_a="n/a",
            valor_b="n/a",
            vencedor="n/a",
            explicacao="Nenhuma das ofertas tem referência no secundário.",
            peso=PESO_PREMIO_PRIMARIO_SECUNDARIO,
        )
    pa = a.premio_bps if a.premio_bps is not None else -9999
    pb = b.premio_bps if b.premio_bps is not None else -9999
    diff = pa - pb
    if abs(diff) < 10:
        v: VencedorCriterio = "empate"
        explic = "Prêmios sobre o secundário equivalentes."
    else:
        v = _vencedor(pa > pb)
        winner = "A" if pa > pb else "B"
        explic = (
            f"{winner} oferece {abs(diff):.0f} bps a mais sobre o mercado secundário — "
            "vantagem direta para o investidor."
        )
    return CriterioComparacao(
        criterio="Prêmio Primário ↔ Secundário",
        valor_a=_bps(a.premio_bps) if a.premio_bps is not None else "n/a",
        valor_b=_bps(b.premio_bps) if b.premio_bps is not None else "n/a",
        vencedor=v,
        explicacao=explic,
        peso=PESO_PREMIO_PRIMARIO_SECUNDARIO,
    )


def _criterio_urgencia(a: Oferta, b: Oferta) -> CriterioComparacao:
    """Menor urgency = mais tempo de decisão = melhor pro investidor analisar."""
    diff = a.urgency_score - b.urgency_score
    if abs(diff) < 10:
        v: VencedorCriterio = "empate"
        explic = "Janelas de reserva com urgência similar."
    else:
        v = _vencedor(a.urgency_score < b.urgency_score)
        winner = "A" if a.urgency_score < b.urgency_score else "B"
        explic = f"{winner} tem mais tempo até fechamento — menos pressão para decidir."
    return CriterioComparacao(
        criterio="Janela de Reserva (urgência)",
        valor_a=f"{a.urgency_score:.0f}/100 (até {a.janela_fim.isoformat()})",
        valor_b=f"{b.urgency_score:.0f}/100 (até {b.janela_fim.isoformat()})",
        vencedor=v,
        explicacao=explic,
        peso=PESO_URGENCIA,
    )


def _criterio_valor_minimo(a: Oferta, b: Oferta) -> CriterioComparacao:
    if a.valor_minimo == b.valor_minimo:
        v: VencedorCriterio = "empate"
        explic = "Mesmo ticket mínimo."
    else:
        v = _vencedor(a.valor_minimo < b.valor_minimo)
        winner = "A" if a.valor_minimo < b.valor_minimo else "B"
        explic = f"{winner} tem ticket mínimo menor — mais acessível."
    return CriterioComparacao(
        criterio="Valor Mínimo",
        valor_a=f"R$ {a.valor_minimo:,.0f}".replace(",", "."),
        valor_b=f"R$ {b.valor_minimo:,.0f}".replace(",", "."),
        vencedor=v,
        explicacao=explic,
        peso=PESO_VALOR_MINIMO,
    )


def _criterio_incentivo_fiscal(a: Oferta, b: Oferta) -> CriterioComparacao:
    """Debêntures incentivadas (Lei 12.431) e LCI/LCA têm isenção de IR pra PF."""
    isentos = {"Debênture Incentivada", "LCI", "LCA"}
    a_isenta = a.tipo in isentos
    b_isenta = b.tipo in isentos
    if a_isenta == b_isenta:
        v: VencedorCriterio = "empate"
        if a_isenta:
            explic = "Ambas com isenção de IR para PF."
        else:
            explic = "Ambas sujeitas a IR (sem incentivo fiscal)."
    else:
        v = _vencedor(a_isenta)
        winner = "A" if a_isenta else "B"
        explic = (
            f"{winner} tem isenção de IR (Lei 12.431 ou LCI/LCA) — "
            "TEA líquida significativamente superior para PF."
        )
    return CriterioComparacao(
        criterio="Incentivo Fiscal (IR PF)",
        valor_a="isenta" if a_isenta else "tributada",
        valor_b="isenta" if b_isenta else "tributada",
        vencedor=v,
        explicacao=explic,
        peso=PESO_INCENTIVO_FISCAL,
    )


# ============================================================
# Síntese (substituível pelo LLM em v1)
# ============================================================

def _sintese_textual(
    a: Oferta,
    b: Oferta,
    criterios: list[CriterioComparacao],
    score_a: float,
    score_b: float,
    vencedor_geral: VencedorCriterio,
) -> str:
    pontos_a = [c.criterio for c in criterios if c.vencedor == "A"]
    pontos_b = [c.criterio for c in criterios if c.vencedor == "B"]

    if vencedor_geral == "empate":
        cabeca = (
            f"As ofertas {a.emissor} ({a.tipo}) e {b.emissor} ({b.tipo}) estão "
            f"estatisticamente empatadas no score ponderado ({score_a:.0f} vs {score_b:.0f})."
        )
    else:
        nome_v = a.emissor if vencedor_geral == "A" else b.emissor
        nome_p = b.emissor if vencedor_geral == "A" else a.emissor
        cabeca = (
            f"**{nome_v}** vence a comparação contra **{nome_p}** "
            f"({score_a:.0f} vs {score_b:.0f} no score ponderado)."
        )

    detalhe_a = f"A vence em: {', '.join(pontos_a)}." if pontos_a else "A não venceu nenhum critério decisivo."
    detalhe_b = f"B vence em: {', '.join(pontos_b)}." if pontos_b else "B não venceu nenhum critério decisivo."

    return f"{cabeca} {detalhe_a} {detalhe_b}"


def _recomendacao_perfil(
    a: Oferta,
    b: Oferta,
    score_a: float,
    score_b: float,
) -> tuple[str, str]:
    """Conservador prioriza rating + lastro; arrojado prioriza TEA + score."""
    rating_idx_a, rating_idx_b = _rating_idx(a.rating), _rating_idx(b.rating)

    # Conservador: rating + lastro + valor mínimo + incentivo fiscal
    cons_a = (-rating_idx_a) * 2 + (a.lastro.quality_score if a.lastro else 50) * 0.3
    cons_b = (-rating_idx_b) * 2 + (b.lastro.quality_score if b.lastro else 50) * 0.3
    if abs(cons_a - cons_b) < 1:
        rec_cons = (
            f"Para perfil conservador: indiferente — ratings ({a.rating} vs {b.rating}) "
            f"e lastros equivalentes."
        )
    elif cons_a > cons_b:
        rec_cons = (
            f"Para perfil conservador: prefira **{a.emissor}** "
            f"(rating {a.rating}, lastro mais robusto)."
        )
    else:
        rec_cons = (
            f"Para perfil conservador: prefira **{b.emissor}** "
            f"(rating {b.rating}, lastro mais robusto)."
        )

    # Arrojado: TEA bruta + score + prêmio
    arr_a = score_a
    arr_b = score_b
    if abs(arr_a - arr_b) < 5:
        rec_arr = "Para perfil arrojado: ofertas equivalentes em retorno ajustado a risco."
    elif arr_a > arr_b:
        rec_arr = (
            f"Para perfil arrojado: prefira **{a.emissor}** — "
            f"score de oportunidade superior captura prêmio de risco."
        )
    else:
        rec_arr = (
            f"Para perfil arrojado: prefira **{b.emissor}** — "
            f"score de oportunidade superior captura prêmio de risco."
        )

    return rec_cons, rec_arr


# ============================================================
# API pública
# ============================================================

def comparar_ofertas(
    a: Oferta,
    b: Oferta,
    *,
    cdi_anual: float = 10.50,
    ipca_anual: float = 4.50,
) -> ComparacaoOfertas:
    """Comparação head-to-head entre duas ofertas primárias.

    Args:
        a, b: ofertas a comparar
        cdi_anual: usado para conversão CDI% → TEA
        ipca_anual: usado para conversão IPCA+ → TEA nominal

    Returns:
        ComparacaoOfertas com critérios, score ponderado, vencedor e síntese.
    """
    criterios: list[CriterioComparacao] = [
        _criterio_tea(a, b, cdi_anual, ipca_anual),
        _criterio_score(a, b),
        _criterio_rating(a, b),
        _criterio_lastro(a, b),
        _criterio_premio(a, b),
        _criterio_urgencia(a, b),
        _criterio_valor_minimo(a, b),
        _criterio_incentivo_fiscal(a, b),
    ]

    # Score ponderado (critérios n/a saem do denominador)
    peso_total = sum(c.peso for c in criterios if c.vencedor != "n/a")
    if peso_total == 0:
        score_a = score_b = 50.0
    else:
        peso_a = sum(c.peso for c in criterios if c.vencedor == "A")
        peso_b = sum(c.peso for c in criterios if c.vencedor == "B")
        peso_emp = sum(c.peso for c in criterios if c.vencedor == "empate")
        # empates dividem o peso meio a meio
        score_a = ((peso_a + 0.5 * peso_emp) / peso_total) * 100
        score_b = ((peso_b + 0.5 * peso_emp) / peso_total) * 100

    margem = abs(score_a - score_b)
    if margem < 5:
        vencedor_geral: VencedorCriterio = "empate"
    else:
        vencedor_geral = "A" if score_a > score_b else "B"

    sintese = _sintese_textual(a, b, criterios, score_a, score_b, vencedor_geral)
    rec_cons, rec_arr = _recomendacao_perfil(a, b, score_a, score_b)

    alerta = None
    if a.tipo != b.tipo:
        alerta = (
            f"Comparação entre tipos diferentes ({a.tipo} vs {b.tipo}): "
            "alguns critérios podem não ser diretamente comparáveis."
        )
    elif abs(a.prazo_meses - b.prazo_meses) > 24:
        alerta = (
            f"Prazos muito distintos ({a.prazo_meses}m vs {b.prazo_meses}m): "
            "compare ajustado pelo prêmio de prazo."
        )

    return ComparacaoOfertas(
        oferta_a_id=a.id,
        oferta_b_id=b.id,
        criterios=criterios,
        score_a=round(score_a, 1),
        score_b=round(score_b, 1),
        vencedor_geral=vencedor_geral,
        sintese=sintese,
        recomendacao_conservador=rec_cons,
        recomendacao_arrojado=rec_arr,
        alerta_compatibilidade=alerta,
    )
