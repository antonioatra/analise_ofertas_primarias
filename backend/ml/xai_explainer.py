"""XAI numérico da Oferta — waterfall via `math_engine` + sentiment.

Política v4 (10/05/2026): drivers numéricos vêm de `core.math_engine`
sobre dados reais (BCB, ANBIMA, notícias). Texto explicativo curto é
**determinístico** — Ollama não produz valores. A síntese textual livre
do Raio-X (campo `sintetica_llm` da resposta) continua sendo o canal
do LLM e é tratada à parte no endpoint.

Substitui `mock_data.gerar_xai_drivers` (stub).

## Decomposição (aditiva)

A TEA da oferta é decomposta em:
    TEA = curva_di_base + premio_prazo + premio_credito
          + sentiment_30d + residual_emissor

Onde `residual_emissor` é o saldo que fecha a soma — captura o que os
drivers anteriores não explicaram (idiossincrasias do emissor,
condições da oferta primária, prêmio de escassez no canal, etc.).

O driver de **sentiment 30d** entra apenas se houver notícias do
emissor pontuáveis na janela; quando ausente, o residual absorve.
"""
from __future__ import annotations

import logging
from typing import Optional

from backend.core.math_engine import to_tea
from backend.core.models import Oferta, XAIDriver
from backend.ml.sentiment_analyzer import SentimentAgregado, sentiment_emissor_30d

logger = logging.getLogger(__name__)


# ============================================================
# Tabelas de calibração
# ============================================================

# Spread de crédito por rating (pp). Calibrado contra prêmios médios
# observados em emissões corporativas BR ao longo de 2024-2025. Não é
# preditivo; é uma tabela de mercado para a decomposição XAI ter alguma
# referência por categoria de rating.
_SPREAD_RATING_PP = {
    "AAA": 0.0,
    "AA+": 0.2, "AA": 0.3, "AA-": 0.5,
    "A+": 0.7, "A": 0.9, "A-": 1.2,
    "BBB+": 1.5, "BBB": 1.8, "BBB-": 2.3,
    "BB+": 3.0, "BB": 3.6, "BB-": 4.2,
    "B+": 5.0, "B": 6.0, "B-": 7.5,
}
_SPREAD_RATING_DEFAULT = 6.0  # ratings abaixo de B ou unrated

# Prêmio por prazo: heurística +0.025pp por mês acima de 6m, cap 3.5pp.
# Captura compensação por iliquidez/duração no canal primário.
_PRAZO_PP_POR_MES = 0.025
_PRAZO_BASE_MESES = 6
_PRAZO_CAP_PP = 3.5

# Conversão de sentiment qualitativo [-1, +1] em pp de ajuste.
# Sentiment negativo aumenta o prêmio exigido (mercado precifica risco);
# positivo reduz. Magnitude pequena por design — é diagnóstico, não
# preditor estrutural.
_SENTIMENT_MAX_PP = 0.30


# ============================================================
# Helpers numéricos
# ============================================================

def _spread_rating(rating: str) -> float:
    """Devolve prêmio de crédito em pp para o rating dado (ANBIMA/S&P)."""
    chave = rating.strip().upper()
    return _SPREAD_RATING_PP.get(chave, _SPREAD_RATING_DEFAULT)


def _premio_prazo(prazo_meses: int) -> float:
    """Heurística linear capada para o prêmio de prazo."""
    excedente = max(0, prazo_meses - _PRAZO_BASE_MESES)
    return min(_PRAZO_CAP_PP, excedente * _PRAZO_PP_POR_MES)


def _impacto_sentiment(media: float) -> float:
    """Converte sentiment qualitativo [-1,+1] em ajuste de pp.

    Sentiment positivo reduz o prêmio (impacto negativo);
    sentiment negativo aumenta (impacto positivo).
    """
    return -media * _SENTIMENT_MAX_PP


def _signed_driver(
    fator: str,
    signed_pp: float,
    explicacao: str,
    confianca: str | None = None,
) -> XAIDriver:
    """Converte valor com sinal em XAIDriver (impacto absoluto + tipo)."""
    if signed_pp >= 0:
        return XAIDriver(
            fator=fator,
            impacto=round(signed_pp, 2),
            tipo="adicao",
            explicacao=explicacao,
            confianca=confianca,  # type: ignore[arg-type]
        )
    return XAIDriver(
        fator=fator,
        impacto=round(-signed_pp, 2),
        tipo="subtracao",
        explicacao=explicacao,
        confianca=confianca,  # type: ignore[arg-type]
    )


# ============================================================
# API pública
# ============================================================

def explain_oferta_rf(
    oferta: Oferta,
    *,
    cdi_anual: float,
    ipca_anual: float,
    sentiment: Optional[SentimentAgregado] = None,
) -> list[XAIDriver]:
    """Decompõe a TEA da oferta em drivers numéricos.

    Args:
        oferta: oferta primária RF.
        cdi_anual: CDI anualizado (% a.a.) — usado como curva DI base.
            Vem do BCB SGS (`fetch_macro_snapshot`).
        ipca_anual: IPCA 12m em % a.a. — usado para normalizar TEA de
            papéis IPCA+. Também do BCB.
        sentiment: agregado 30d de notícias do emissor (opcional).
            Quando `None`, o driver de sentiment é omitido e o residual
            do emissor absorve a parcela.

    Returns:
        Lista de XAIDrivers em ordem de exibição no waterfall:
        base → prêmios → sentiment (se houver) → residual.
        A soma (com sinais) dá a TEA da oferta.
    """
    tea = to_tea(oferta.indexador, oferta.taxa, cdi_anual=cdi_anual, ipca_anual=ipca_anual)

    premio_prazo = _premio_prazo(oferta.prazo_meses)
    premio_credito = _spread_rating(oferta.rating)
    impacto_sent = _impacto_sentiment(sentiment.media) if sentiment is not None else 0.0

    residual = tea - cdi_anual - premio_prazo - premio_credito - impacto_sent

    drivers: list[XAIDriver] = [
        XAIDriver(
            fator="Curva DI base (vértice equivalente)",
            impacto=round(cdi_anual, 2),
            tipo="base",
            explicacao=(
                f"Taxa risk-free no vértice equivalente da curva DI futura "
                f"({cdi_anual:.2f}% a.a., fonte BCB SGS)."
            ),
            confianca="alta",  # D14 — fonte primária canônica
        ),
        _signed_driver(
            fator="Prêmio de prazo",
            signed_pp=premio_prazo,
            explicacao=(
                f"Compensação por prazo de {oferta.prazo_meses}m "
                f"acima de {_PRAZO_BASE_MESES}m (+{_PRAZO_PP_POR_MES:.3f}pp/mês, "
                f"cap {_PRAZO_CAP_PP:.1f}pp)."
            ),
            confianca="media",  # heurística linear capada, não calibrada
        ),
        _signed_driver(
            fator=f"Prêmio de crédito ({oferta.rating})",
            signed_pp=premio_credito,
            explicacao=(
                f"Spread tabelado para rating {oferta.rating}, calibrado "
                "contra prêmios médios observados no mercado corporativo BR."
            ),
            confianca="media",  # tabela calibrada, mas estática
        ),
    ]

    if sentiment is not None:
        direcao = "negativo" if sentiment.media < 0 else "positivo"
        # D14 — confiança = f(n_noticias). N<5 → baixa (ruidoso); 5-9 → media; ≥10 → alta.
        n = sentiment.n_noticias
        conf_sent = "alta" if n >= 10 else ("media" if n >= 5 else "baixa")
        drivers.append(
            _signed_driver(
                fator="Sentiment de mercado (30d)",
                signed_pp=impacto_sent,
                explicacao=(
                    f"Média ponderada de {n} notícia(s) "
                    f"do emissor em {sentiment.periodo_dias}d (score {sentiment.media:+.2f}, "
                    f"{direcao}). Sentiment {direcao} "
                    f"{'amplia' if direcao == 'negativo' else 'reduz'} o prêmio exigido."
                ),
                confianca=conf_sent,
            )
        )

    drivers.append(
        _signed_driver(
            fator="Spread emissor-específico (residual)",
            signed_pp=residual,
            explicacao=(
                "Saldo que fecha a decomposição: idiossincrasias do emissor, "
                "condições da oferta primária e prêmio de escassez no canal "
                "não capturados pelos drivers anteriores."
            ),
            confianca="baixa",  # D14 — residual é por construção o que o modelo não explica
        )
    )

    return drivers


def explain_oferta_rf_com_sentiment(
    oferta: Oferta,
    *,
    cdi_anual: float,
    ipca_anual: float,
) -> list[XAIDriver]:
    """Wrapper que busca sentiment 30d do emissor antes de explicar.

    Atalho conveniente para o endpoint `/xai`: faz o fetch de notícias
    + scoring best-effort e injeta no `explain_oferta_rf`. Se o Ollama
    estiver offline ou não houver notícias, o driver de sentiment é
    omitido (sem 503 daqui — best-effort).
    """
    sent: SentimentAgregado | None = None
    try:
        sent = sentiment_emissor_30d(oferta.emissor)
    except Exception as exc:  # noqa: BLE001
        logger.info(
            "xai_explainer: sentiment 30d falhou para %r (%s) — omitindo driver",
            oferta.emissor, exc,
        )

    return explain_oferta_rf(
        oferta,
        cdi_anual=cdi_anual,
        ipca_anual=ipca_anual,
        sentiment=sent,
    )
