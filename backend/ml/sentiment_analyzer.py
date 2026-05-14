"""Análise de sentiment qualitativo — feed-level e agregação por emissor.

Política v4 (10/05/2026):
- Sentiment é **qualitativo** ([-1.0, +1.0]) — único output numérico
  permitido ao LLM, e não afeta cálculo financeiro.
- O scoring é **best-effort por item**: se o Ollama falhar enquanto
  pontua uma notícia, essa notícia sai com `sentiment=None`, mas o
  restante do lote continua. Diferente da síntese executiva e do
  raio-X (críticos → 503), notícia é contexto best-effort.

Cache em memória por URL (estável por artigo): primeira chamada de uma
manchete paga o custo do LLM, chamadas seguintes são gratuitas.

Renomeado de `sentiment.py` em D11 para refletir o escopo expandido:
além do enrichment do `/news`, agora oferece `sentiment_emissor_30d`
usado como driver no XAI da Oferta (`xai_explainer.py`).
"""
from __future__ import annotations

import logging
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable

from backend.core.models import Noticia
from backend.ml.llm_client import OllamaUnavailable, score_sentiment

logger = logging.getLogger(__name__)


# ============================================================
# Cache LRU por URL (~1000 manchetes — feeds RSS são pequenos)
# ============================================================

_CACHE_MAX = 1000
_CACHE: "OrderedDict[str, float]" = OrderedDict()


def _cache_get(url: str) -> float | None:
    if url in _CACHE:
        _CACHE.move_to_end(url)
        return _CACHE[url]
    return None


def _cache_put(url: str, score: float) -> None:
    _CACHE[url] = score
    _CACHE.move_to_end(url)
    while len(_CACHE) > _CACHE_MAX:
        _CACHE.popitem(last=False)


def clear_cache() -> None:
    """Limpa o cache — usado em testes."""
    _CACHE.clear()


# ============================================================
# Enrichment item-a-item (best-effort)
# ============================================================

def _texto_para_scoring(n: Noticia) -> str:
    """Concatena título + resumo. Limita tamanho para não inflar o prompt."""
    base = n.titulo.strip()
    if n.resumo:
        base = f"{base}\n\n{n.resumo[:500].strip()}"
    return base


def enriquecer_noticias(noticias: Iterable[Noticia]) -> list[Noticia]:
    """Devolve as notícias com `sentiment` preenchido quando possível.

    Best-effort: se uma chamada ao LLM falhar, aquele item fica com
    `sentiment=None`, mas a lista é entregue completa. Itens já em
    cache (mesma URL) reaproveitam o score.

    Se o Ollama estiver completamente offline, todas as tentativas
    falham e a função devolve a lista com sentiment=None em tudo —
    o caller decide se exibe a coluna ou esconde. Não levanta.
    """
    enriquecidas: list[Noticia] = []
    for n in noticias:
        cached = _cache_get(n.url) if n.url else None
        if cached is not None:
            enriquecidas.append(n.model_copy(update={"sentiment": cached}))
            continue

        try:
            score = score_sentiment(_texto_para_scoring(n))
        except OllamaUnavailable as exc:
            logger.debug("sentiment: skip %r (%s)", n.url, exc)
            enriquecidas.append(n)  # sentiment continua None
            continue

        if n.url:
            _cache_put(n.url, score)
        enriquecidas.append(n.model_copy(update={"sentiment": score}))

    return enriquecidas


# ============================================================
# Agregação 30d por emissor (driver do XAI da Oferta)
# ============================================================

@dataclass(frozen=True)
class SentimentAgregado:
    """Média ponderada por recência do sentiment de notícias de um emissor.

    `media` está em [-1, +1]. Pesos decaem linearmente: notícia de hoje
    pesa 1.0, do dia `periodo_dias` pesa 0.0. Notícias com sentiment=None
    (falha de LLM naquele item) não entram na média.
    """
    emissor: str
    media: float
    n_noticias: int
    periodo_dias: int


def _to_aware_utc(dt: datetime) -> datetime:
    """Garante datetime tz-aware em UTC para subtração segura.

    feedparser entrega datas com tz; o IPE também. Mas se algum item
    chegar naive, assumimos UTC em vez de explodir.
    """
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def sentiment_emissor_30d(
    emissor: str,
    *,
    hoje: datetime | None = None,
    dias: int = 30,
    limite_noticias: int = 50,
    fetch_fn=None,
) -> SentimentAgregado | None:
    """Média ponderada por recência do sentiment de notícias do emissor.

    Args:
        emissor: nome canônico (ex: "Vale", "Petrobras") — passado para
            `fetch_noticias(emissor=...)` que aplica `score_match_emissor`.
        hoje: data de referência (default `datetime.now(UTC)`).
        dias: janela de agregação. Default 30.
        limite_noticias: cap no `fetch_noticias` para não explodir o LLM.
        fetch_fn: injetável para testes (default `news.collector.fetch_noticias`).

    Returns:
        `SentimentAgregado` ou `None` se: sem emissor, sem notícias na
        janela, ou se todas as notícias falharam no LLM (sentiment=None).

    Não levanta `OllamaUnavailable` — agregação é best-effort: se o LLM
    estiver totalmente offline, devolve None e o caller (xai_explainer)
    omite o driver de sentiment.
    """
    if not emissor:
        return None

    if fetch_fn is None:
        from backend.ingestion.news.collector import fetch_noticias as _default_fetch
        fetch_fn = _default_fetch

    todas = fetch_fn(emissor=emissor, limit=limite_noticias)
    if not todas:
        return None

    base = _to_aware_utc(hoje or datetime.now(timezone.utc))
    cutoff = base - timedelta(days=dias)
    recentes = [n for n in todas if _to_aware_utc(n.publicada_em) >= cutoff]
    if not recentes:
        return None

    enriquecidas = enriquecer_noticias(recentes)
    scored = [n for n in enriquecidas if n.sentiment is not None]
    if not scored:
        return None

    total_peso = 0.0
    total_valor = 0.0
    for n in scored:
        idade_dias = (base - _to_aware_utc(n.publicada_em)).total_seconds() / 86400.0
        peso = max(0.0, 1.0 - idade_dias / dias)
        total_peso += peso
        total_valor += peso * n.sentiment  # type: ignore[operator]

    if total_peso == 0:
        return None

    media = total_valor / total_peso
    return SentimentAgregado(
        emissor=emissor,
        media=round(max(-1.0, min(1.0, media)), 3),
        n_noticias=len(scored),
        periodo_dias=dias,
    )
