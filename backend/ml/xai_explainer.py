"""XAI numérico da Oferta — waterfall via `math_engine` + sentiment.

Política v4 (10/05/2026): drivers numéricos vêm de `core.math_engine`
sobre dados reais (BCB, ANBIMA, notícias). Texto explicativo curto é
**determinístico** — Ollama não produz valores. A síntese textual livre
do Raio-X (campo `sintetica_llm` da resposta) continua sendo o canal
do LLM e é tratada à parte no endpoint.

Substitui `mock_data.gerar_xai_drivers` (stub).

## Decomposição RF (aditiva, em pp de TEA)

    TEA = curva_di_base + premio_prazo + premio_credito
          + sentiment_30d + residual_emissor

Onde `residual_emissor` é o saldo que fecha a soma — captura o que os
drivers anteriores não explicaram (idiossincrasias do emissor,
condições da oferta primária, prêmio de escassez no canal, etc.).

O driver de **sentiment 30d** entra apenas se houver notícias do
emissor pontuáveis na janela; quando ausente, o residual absorve.

## Decomposição RV (D15) — pontos de atratividade [0..100]

Para IPO/Follow-on não existe TEA. Decompomos o **score de atratividade**
partindo de 50 (mediano por construção) e somando deltas por critério:

    atratividade = 50
                 + delta_tamanho            (peso 0.10)
                 + delta_coordenador        (peso 0.20)
                 + delta_amplitude_faixa    (peso 0.15)
                 + delta_excess_return_setor(peso 0.20)
                 + delta_sentiment_30d      (peso conservador, fixo)
                 + residual_emissor         (fecha a soma)

Cada delta = `(score_1_5 - 3) × peso × ESCALA`. ESCALA traduz score 1-5
em "pontos de atratividade": 1 ponto a menos no score = ESCALA pontos a
menos no waterfall (escolhemos 20 → score 5 com peso 0.20 ⇒ +8 pontos).
"""
from __future__ import annotations

import logging
from typing import Optional

from backend.core.distribuicoes import (
    confianca_de,
    percentile_rank,
    score_1_5_de_percentil,
    score_por_bandas,
)
from backend.core.math_engine import to_tea
from backend.core.models import Oferta, OfertaRV, XAIDriver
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


# ============================================================
# Variante RV (D15) — atratividade 0-100 em vez de TEA
# ============================================================

# Atratividade base (mediana da escala). Cada critério desloca para cima/baixo.
_ATRATIVIDADE_BASE = 50.0

# Conversão score_1_5 → pontos de atratividade: delta = (s-3) × peso × ESCALA.
# Calibrado para que peso 0.20 com score extremo (1 ou 5) movimente ±8 pts.
_ESCALA_PONTOS = 20.0

# Pesos espelhados de scoring.PESOS_RV (mantidos locais para não acoplar imports).
# Sentiment 30d entra como driver auxiliar com peso conservador (não consta em
# scoring porque scoring é head-to-head, não solo). Soma dos pesos do waterfall
# ≠ 1.0 — aqui estamos construindo *narrativa explicativa*, não score normalizado.
_PESOS_RV_XAI = {
    "tamanho": 0.10,
    "coordenador": 0.20,
    "amplitude_faixa": 0.15,
    "excess_return_setor": 0.20,
    "sentiment": 0.10,
}


def _delta_pontos(score_1_5: float, peso: float) -> float:
    """Converte score 1-5 em pontos de atratividade vs midline 50."""
    return (score_1_5 - 3.0) * peso * _ESCALA_PONTOS


def _fmt_volume(v: float | None) -> str:
    if v is None:
        return "n/d"
    if v >= 1e9:
        return f"R$ {v/1e9:.2f} bi"
    if v >= 1e6:
        return f"R$ {v/1e6:.0f} mi"
    return f"R$ {v:.0f}"


def _driver_tamanho_rv(oferta: OfertaRV, dist_24m: list[float]) -> XAIDriver:
    """Tamanho normalizado por percentil (R160 24m)."""
    vol = oferta.valor_total_ofertado or 0.0
    n = len(dist_24m)
    if n == 0 or vol == 0.0:
        return _signed_driver(
            fator="Tamanho da oferta",
            signed_pp=0.0,
            explicacao=(
                f"Volume {_fmt_volume(oferta.valor_total_ofertado)} — "
                "sem distribuição histórica de R160 24m carregada (driver neutro)."
            ),
            confianca="baixa",
        )
    p = percentile_rank(vol, dist_24m)
    s = score_1_5_de_percentil(p)
    delta = _delta_pontos(s, _PESOS_RV_XAI["tamanho"])
    return _signed_driver(
        fator="Tamanho da oferta",
        signed_pp=delta,
        explicacao=(
            f"Volume {_fmt_volume(vol)} no percentil {p*100:.0f} do R160 24m "
            f"(N={n}). Tamanho percentilizado é proxy de demanda agregada e "
            "liquidez pós-listagem."
        ),
        confianca=confianca_de(n, 730),
    )


def _driver_coordenador_rv(
    oferta: OfertaRV, volumes_ytd: dict[str, float]
) -> XAIDriver:
    """Qualidade do coordenador líder via volume YTD do R160 12m."""
    chave = oferta.cnpj_coordenador_lider or oferta.coordenador_lider or ""
    volumes = list(volumes_ytd.values())
    n = len(volumes)
    if not chave or n < 2 or chave not in volumes_ytd:
        return _signed_driver(
            fator="Qualidade do coordenador",
            signed_pp=0.0,
            explicacao=(
                f"Líder {oferta.coordenador_lider or '?'} não pareou com o R160 12m "
                "(degradação consciente — score neutro)."
            ),
            confianca="baixa",
        )
    p = percentile_rank(volumes_ytd[chave], volumes)
    s = score_1_5_de_percentil(p)
    delta = _delta_pontos(s, _PESOS_RV_XAI["coordenador"])
    return _signed_driver(
        fator="Qualidade do coordenador",
        signed_pp=delta,
        explicacao=(
            f"{oferta.coordenador_lider} no percentil {p*100:.0f} de volume "
            f"coordenado no R160 12m (N={n}). Coordenadores recorrentes "
            "tendem a precificar com menos dispersão."
        ),
        confianca=confianca_de(n, 365),
    )


def _driver_amplitude_faixa(oferta: OfertaRV) -> XAIDriver:
    """Amplitude da faixa indicativa = (max-min)/midpoint."""
    pmin, pmax = oferta.preco_minimo, oferta.preco_maximo
    if pmin is None or pmax is None or pmin <= 0:
        return _signed_driver(
            fator="Amplitude da faixa de preço",
            signed_pp=0.0,
            explicacao="Faixa indicativa não publicada (driver neutro).",
            confianca="baixa",
        )
    midpoint = (pmin + pmax) / 2
    amp = (pmax - pmin) / midpoint if midpoint > 0 else 0.0
    s = score_por_bandas(amp, [(0.0, 0.10, 5.0), (0.10, 0.20, 3.0), (0.20, 1e9, 1.0)], 3.0)
    delta = _delta_pontos(s, _PESOS_RV_XAI["amplitude_faixa"])
    return _signed_driver(
        fator="Amplitude da faixa de preço",
        signed_pp=delta,
        explicacao=(
            f"Faixa R$ {pmin:.2f}–{pmax:.2f} (amplitude {amp*100:.1f}% do midpoint). "
            "Faixas estreitas (<10%) sinalizam pricing firme no bookbuilding."
        ),
        confianca="alta",  # fonte é o próprio prospecto
    )


def _driver_excess_return_setor(
    oferta: OfertaRV,
    excess_setor: dict[str, list[float]],
    excess_ibov: list[float],
) -> XAIDriver:
    """Excess return histórico do setor (mediana D+30) — fallback Ibov."""
    from math import exp

    setor = oferta.setor
    serie = excess_setor.get(setor) if setor else None
    usou_fb = False
    if not serie:
        serie = excess_ibov
        usou_fb = True
    if not serie:
        return _signed_driver(
            fator="Excess return histórico do setor",
            signed_pp=0.0,
            explicacao="Sem histórico setorial nem Ibov carregado (driver neutro).",
            confianca="baixa",
        )
    sorted_ = sorted(serie)
    mid = len(sorted_) // 2
    mediana = sorted_[mid] if len(sorted_) % 2 else (sorted_[mid - 1] + sorted_[mid]) / 2
    z = mediana / 0.05
    s = 1.0 + 4.0 / (1.0 + exp(-z))
    delta = _delta_pontos(s, _PESOS_RV_XAI["excess_return_setor"])
    suf = " (fallback Ibov)" if usou_fb else ""
    conf = "media" if (usou_fb and len(serie) >= 20) else "baixa"
    return _signed_driver(
        fator="Excess return histórico do setor",
        signed_pp=delta,
        explicacao=(
            f"Mediana de excess return D+30 = {mediana*100:+.2f}pp "
            f"sobre {len(serie)} ofertas comparáveis{suf}. "
            "Separa qualidade da oferta do regime de mercado."
        ),
        confianca=conf,
    )


def _driver_sentiment_rv(sentiment: SentimentAgregado | None) -> XAIDriver | None:
    """Sentiment 30d das notícias do emissor — driver opcional (omitido se None)."""
    if sentiment is None:
        return None
    s_1_5 = 3.0 + sentiment.media * 2.0  # média ∈ [-1,+1] → score ∈ [1, 5]
    delta = _delta_pontos(s_1_5, _PESOS_RV_XAI["sentiment"])
    n = sentiment.n_noticias
    conf = "alta" if n >= 10 else ("media" if n >= 5 else "baixa")
    direcao = "positivo" if sentiment.media > 0 else ("negativo" if sentiment.media < 0 else "neutro")
    return _signed_driver(
        fator="Sentiment de mercado (30d)",
        signed_pp=delta,
        explicacao=(
            f"Média ponderada de {n} notícia(s) em {sentiment.periodo_dias}d "
            f"(score {sentiment.media:+.2f}, {direcao}). Driver auxiliar; "
            "scoring estrutural pesa mais."
        ),
        confianca=conf,
    )


def explain_oferta_rv(
    oferta: OfertaRV,
    *,
    sentiment: Optional[SentimentAgregado] = None,
    distribuicoes: Optional[dict[str, object]] = None,
) -> list[XAIDriver]:
    """Decompõe atratividade de uma oferta de Renda Variável em drivers.

    Diferente do RF, não há TEA pra decompor — a saída é em **pontos de
    atratividade** (0..100, mediana 50). Cada driver contribui um delta
    auditável; o residual emissor fecha a soma.

    Args:
        oferta: OfertaRV (IPO/Follow-on/BDR).
        sentiment: agregado 30d das notícias do emissor (opcional).
        distribuicoes: chaves esperadas:
            - `volume_ofertas_24m: list[float]` — R160 24m.
            - `volume_coordenador_ytd: dict[chave, float]` — R160 12m por CNPJ/nome.
            - `excess_return_setor: dict[setor, list[float]]`.
            - `excess_return_ibov: list[float]`.
            Sem essas chaves cada driver degrada para neutro com `confianca=baixa`
            (decisão D12 — degradação consciente, sem esticar conector).

    Returns:
        Lista de XAIDrivers em ordem de exibição no waterfall:
        base 50 → tamanho → coordenador → amplitude → excess return →
        sentiment (se houver) → residual emissor.
    """
    distribuicoes = distribuicoes or {}
    vol_dist = list(distribuicoes.get("volume_ofertas_24m") or [])
    coord_dist = dict(distribuicoes.get("volume_coordenador_ytd") or {})
    setor_dist = dict(distribuicoes.get("excess_return_setor") or {})
    ibov_dist = list(distribuicoes.get("excess_return_ibov") or [])

    drivers: list[XAIDriver] = [
        XAIDriver(
            fator="Atratividade-base (mediana setorial)",
            impacto=round(_ATRATIVIDADE_BASE, 2),
            tipo="base",
            explicacao=(
                "Ponto de partida 50 — uma oferta exatamente no meio da "
                "distribuição histórica não some nem subtrai pontos."
            ),
            confianca="alta",
        ),
        _driver_tamanho_rv(oferta, vol_dist),
        _driver_coordenador_rv(oferta, coord_dist),
        _driver_amplitude_faixa(oferta),
        _driver_excess_return_setor(oferta, setor_dist, ibov_dist),
    ]

    sent_driver = _driver_sentiment_rv(sentiment)
    if sent_driver is not None:
        drivers.append(sent_driver)

    # Saldo qualitativo por tipo (IPO=55 vs Follow-on=60). Antes esse residual
    # era `ancora - soma_drivers` (absorvia toda variação dos drivers → todo
    # Follow-on saía 60 pts, todo IPO 55, mesmo com tamanho/coordenador
    # diferentes). Quando há distribuições reais, o residual vira saldo
    # FIXO por tipo (ancora - base) e os drivers livremente movimentam o
    # total; quando não há, mantém o comportamento legado de fechar na
    # âncora (sem dados, drivers são todos 0 mesmo).
    ancora = 60.0 if oferta.tipo_oferta == "Follow-on" else 55.0

    tem_distribuicoes_reais = bool(vol_dist) or bool(coord_dist)
    if tem_distribuicoes_reais:
        residual_signed = ancora - _ATRATIVIDADE_BASE  # saldo fixo +5/+10 pts
        explicacao_residual = (
            f"Saldo qualitativo de tipo ({oferta.tipo_oferta} = {ancora:.0f} pts "
            f"de âncora). Drivers acima movimentam o total a partir daí. "
            "Condições do prospecto, equity story e prêmio de escassez ainda "
            "não capturados por drivers explícitos."
        )
    else:
        soma_drivers = sum(
            d.impacto * (1 if d.tipo in ("base", "adicao") else -1) for d in drivers
        )
        residual_signed = ancora - soma_drivers
        explicacao_residual = (
            f"Saldo que ajusta a soma à âncora de atratividade ({ancora:.0f} pts "
            f"— tipo {oferta.tipo_oferta}): condições do prospecto, narrativa "
            "do equity story e prêmio de escassez não capturados pelos drivers anteriores."
        )

    drivers.append(_signed_driver(
        fator="Idiossincrasias do emissor (residual)",
        signed_pp=residual_signed,
        explicacao=explicacao_residual,
        confianca="baixa",
    ))

    return drivers


def explain_oferta_rv_com_sentiment(
    oferta: OfertaRV,
    *,
    distribuicoes: Optional[dict[str, object]] = None,
) -> list[XAIDriver]:
    """Wrapper que busca sentiment 30d antes de explicar (espelha o RF)."""
    sent: SentimentAgregado | None = None
    try:
        sent = sentiment_emissor_30d(oferta.emissor)
    except Exception as exc:  # noqa: BLE001
        logger.info(
            "xai_explainer: sentiment 30d falhou para %r (%s) — omitindo driver",
            oferta.emissor, exc,
        )

    return explain_oferta_rv(
        oferta,
        sentiment=sent,
        distribuicoes=distribuicoes,
    )
