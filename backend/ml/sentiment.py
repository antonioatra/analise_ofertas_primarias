"""Enrichment de notícias com score de sentiment qualitativo.

Política v4 (10/05/2026):
- Sentiment é **qualitativo** ([-1.0, +1.0]) — único output numérico
  permitido ao LLM, e não afeta cálculo financeiro.
- O scoring é **best-effort por item**: se o Ollama falhar enquanto
  pontua uma notícia, essa notícia sai com `sentiment=None` (UI
  renderiza "—"), mas o restante do lote continua. Diferente da
  síntese executiva e do raio-X (críticos → 503), notícia é contexto
  best-effort e não pode derrubar `/api/v1/news`.

Cache em memória por URL (estável por artigo): primeira chamada de uma
manchete paga o custo do LLM, chamadas seguintes são gratuitas.

D11 vai substituir/estender este módulo com o `sentiment_analyzer.py`
dedicado (integração no XAI da Oferta, batching, model dedicado). Por
enquanto este helper é suficiente para o enrichment opt-in em /news.
"""
from __future__ import annotations

import logging
from collections import OrderedDict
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
# API pública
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
