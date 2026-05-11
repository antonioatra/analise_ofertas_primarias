"""Conector BRAPI — cotações de Ibovespa e ações brasileiras.

**Papel restrito** (decisão final 10/05/2026): BRAPI é fonte de
**benchmark/cotação**, NUNCA de dado regulatório. Cobre dois usos:

1. Cotação do Ibov (^BVSP) para o termômetro do Dashboard.
2. Cotação atual de empresas com follow-on para a página de Renda Variável
   (enriquecer ofertas primárias com preço de mercado como contexto).

Dados regulatórios (ofertas primárias, prospectos, taxas oficiais) vêm
exclusivamente de CVM/ANBIMA/BACEN.

Endpoint público (tier free 250 req/dia, token opcional via env
`BRAPI_TOKEN` para limites maiores): https://brapi.dev/api/quote/{tickers}
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from time import time

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

logger = logging.getLogger(__name__)

BRAPI_BASE_URL = "https://brapi.dev/api/quote"
TICKER_IBOV = "^BVSP"
TIMEOUT = 8.0
TTL_SEGUNDOS = 5 * 60


@dataclass(frozen=True)
class CotacaoIndice:
    """Cotação de um índice (Ibov, IFIX, etc.)."""
    ticker: str
    valor_atual: float
    valor_anterior: float
    delta_pct: float


@dataclass(frozen=True)
class CotacaoAcao:
    """Cotação detalhada de uma ação para a página de Renda Variável."""
    ticker: str
    nome: str
    preco_atual: float
    delta_dia_pct: float
    volume: int
    minima_dia: float | None
    maxima_dia: float | None
    market_cap: float | None
    moeda: str
    atualizado_em: str


# Cache TTL in-memory
_CACHE: dict[str, tuple[float, object]] = {}


def _token_param() -> dict[str, str]:
    """Adiciona ?token=... se BRAPI_TOKEN estiver no ambiente."""
    token = os.getenv("BRAPI_TOKEN")
    return {"token": token} if token else {}


@retry(
    retry=retry_if_exception_type((httpx.HTTPError, httpx.TimeoutException)),
    stop=stop_after_attempt(2),
    wait=wait_exponential(multiplier=0.5, min=1, max=3),
    reraise=False,
)
def _fetch_quotes(tickers: str) -> dict | None:
    """GET /api/quote/{tickers} com retry; devolve payload JSON ou None."""
    url = f"{BRAPI_BASE_URL}/{tickers}"
    r = httpx.get(url, params=_token_param(), timeout=TIMEOUT, follow_redirects=True)
    if r.status_code in (401, 403, 429):
        logger.warning("BRAPI %s rejeitou (%s)", tickers, r.status_code)
        return None
    if r.status_code == 404:
        logger.info("BRAPI %s: ticker(s) não encontrado(s)", tickers)
        return None
    r.raise_for_status()
    return r.json()


def fetch_ibovespa() -> CotacaoIndice | None:
    """Cotação atual do Ibovespa (^BVSP) via BRAPI. Cache 5 min."""
    agora = time()
    cached = _CACHE.get(TICKER_IBOV)
    if cached and (agora - cached[0]) < TTL_SEGUNDOS:
        return cached[1]  # type: ignore[return-value]

    try:
        payload = _fetch_quotes(TICKER_IBOV)
        if payload is None:
            return cached[1] if cached else None  # type: ignore[return-value]

        results = payload.get("results") or []
        if not results:
            logger.warning("BRAPI Ibov: results vazio")
            return cached[1] if cached else None  # type: ignore[return-value]

        r = results[0]
        preco = float(r.get("regularMarketPrice") or 0)
        delta = float(r.get("regularMarketChangePercent") or 0)
        anterior = preco / (1 + delta / 100) if delta != -100 else preco
        cot = CotacaoIndice(
            ticker=TICKER_IBOV,
            valor_atual=preco,
            valor_anterior=anterior,
            delta_pct=round(delta, 2),
        )
        _CACHE[TICKER_IBOV] = (agora, cot)
        return cot
    except (httpx.HTTPError, httpx.TimeoutException, ValueError, KeyError) as exc:
        logger.warning("BRAPI Ibov falhou (%s); usando cache se houver", exc)
        return cached[1] if cached else None  # type: ignore[return-value]


def to_termometro_overrides(cot: CotacaoIndice | None) -> dict:
    """Converte CotacaoIndice → dict de overrides do termômetro do Dashboard."""
    if cot is None:
        return {}
    return {
        "ibovespa": f"{cot.valor_atual:,.0f}".replace(",", "."),
        "ibovespa_delta": cot.delta_pct,
    }


def _safe_float(v: object) -> float | None:
    if v is None:
        return None
    try:
        return float(v)  # type: ignore[arg-type]
    except (ValueError, TypeError):
        return None


def _fetch_acao_individual(ticker: str) -> CotacaoAcao | None:
    """1 ticker por request — exigência do tier free do BRAPI."""
    cache_key = f"acao:{ticker}"
    agora = time()
    cached = _CACHE.get(cache_key)
    if cached and (agora - cached[0]) < TTL_SEGUNDOS:
        return cached[1]  # type: ignore[return-value]

    payload = _fetch_quotes(ticker)
    if payload is None:
        return cached[1] if cached else None  # type: ignore[return-value]

    results = payload.get("results") or []
    if not results:
        return None

    r = results[0]
    preco = r.get("regularMarketPrice")
    if preco is None:
        return None

    cot = CotacaoAcao(
        ticker=str(r.get("symbol") or ticker),
        nome=str(r.get("longName") or r.get("shortName") or ticker),
        preco_atual=float(preco),
        delta_dia_pct=round(float(r.get("regularMarketChangePercent") or 0), 2),
        volume=int(r.get("regularMarketVolume") or 0),
        minima_dia=_safe_float(r.get("regularMarketDayLow")),
        maxima_dia=_safe_float(r.get("regularMarketDayHigh")),
        market_cap=_safe_float(r.get("marketCap")),
        moeda=str(r.get("currency") or "BRL"),
        atualizado_em=str(r.get("regularMarketTime") or ""),
    )
    _CACHE[cache_key] = (agora, cot)
    return cot


def fetch_cotacoes_acoes(tickers: list[str]) -> dict[str, CotacaoAcao]:
    """Busca cotação de N ações (PETR4, VALE3, ...). Devolve dict por ticker.

    Plano free do BRAPI permite 1 ativo por request. Esta função faz N
    requests sequenciais com cache TTL 5min — respeitar limite de 250 req/dia.
    Tickers ausentes/inválidos são silenciosamente omitidos do retorno.
    """
    if not tickers:
        return {}

    cotacoes: dict[str, CotacaoAcao] = {}
    for t in tickers:
        try:
            cot = _fetch_acao_individual(t)
            if cot is not None:
                cotacoes[cot.ticker] = cot
        except (httpx.HTTPError, httpx.TimeoutException, ValueError, KeyError) as exc:
            logger.warning("BRAPI %s falhou (%s); seguindo", t, exc)
    return cotacoes
