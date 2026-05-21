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
import re
import unicodedata
from dataclasses import dataclass
from time import time

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

logger = logging.getLogger(__name__)

BRAPI_BASE_URL = "https://brapi.dev/api/quote"
BRAPI_LIST_URL = "https://brapi.dev/api/quote/list"
TICKER_IBOV = "^BVSP"
TIMEOUT = 8.0
SEARCH_TIMEOUT = 4.0           # search é best-effort; falha → oferta segue IPO
TTL_SEGUNDOS = 5 * 60
TTL_SEARCH_SEGUNDOS = 6 * 60 * 60  # nomes de emissor são estáveis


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
    reraise=True,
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


# ============================================================
# Busca de ticker por nome do emissor (D22d-rv Bug B)
# ============================================================

_SUFIXOS_JURIDICOS = {
    "LTDA", "ME", "EIRELI", "EPP",
    "COMPANHIA", "CIA", "PARTICIPACOES", "HOLDING", "GROUP", "GRUPO",
}
# Variantes de "Sociedade Anônima" removidas como bloco (não viram tokens)
_RE_SA = re.compile(r"\bS\s*[./]?\s*A\b\.?", re.IGNORECASE)


def _normalizar_nome(nome: str) -> str:
    """'GOL LINHAS AÉREAS S.A.' → 'GOL LINHAS AEREAS'."""
    if not nome:
        return ""
    nfkd = unicodedata.normalize("NFKD", nome)
    sem_acento = "".join(c for c in nfkd if not unicodedata.combining(c))
    sem_sa = _RE_SA.sub(" ", sem_acento)
    limpo = re.sub(r"[^A-Z0-9 ]+", " ", sem_sa.upper())
    palavras = [p for p in limpo.split() if p and p not in _SUFIXOS_JURIDICOS]
    return " ".join(palavras)


def _ranque_ticker(stocks: list[dict]) -> str | None:
    """Escolhe melhor ticker: ON (3) > UNIT (11) > PN (4) > BDR (33/34) > outros."""
    if not stocks:
        return None
    def prioridade(s: dict) -> int:
        sym = str(s.get("stock") or "")
        if sym.endswith("3") and not sym.endswith(("33", "13", "23")):
            return 0
        if sym.endswith("11"):
            return 1
        if sym.endswith("4"):
            return 2
        if sym.endswith(("33", "34", "35")):
            return 3
        return 4
    melhor = min(stocks, key=prioridade)
    sym = str(melhor.get("stock") or "")
    return sym or None


_STOP_WORDS = {"E", "DE", "DA", "DO", "DAS", "DOS", "EM", "PARA"}


def _filtrar_por_match_de_nome(stocks: list[dict], emissor_tokens: set[str]) -> list[dict]:
    """Anti-falso-positivo: search ?GOL devolve GOLD11/ETFs cujo nome não bate com
    o emissor. Mantém só stocks com >=1 token significativo em comum com o
    emissor (stop-words ignoradas pra não dar match espúrio só por 'E')."""
    distintivos = emissor_tokens - _STOP_WORDS
    if not distintivos:
        return []
    aprovados: list[dict] = []
    for s in stocks:
        nome_tokens = set(_normalizar_nome(str(s.get("name") or "")).split()) - _STOP_WORDS
        if nome_tokens & distintivos:
            aprovados.append(s)
    return aprovados


def _buscar_brapi_stocks(termo: str) -> list[dict] | None:
    """1 round-trip BRAPI ``/quote/list?search=termo``, com cache TTL 6h.

    Devolve a lista crua de stocks (sem filtrar por match de nome) ou ``None``
    em falha de rede / status >= 400. Lista vazia (BRAPI sem hits) é cacheada
    como ``[]`` — diferente de ``None`` que sinaliza erro.
    """
    cache_key = f"search:{termo}"
    agora = time()
    cached = _CACHE.get(cache_key)
    if cached and (agora - cached[0]) < TTL_SEARCH_SEGUNDOS:
        return cached[1]  # type: ignore[return-value]

    try:
        params: dict[str, object] = {"search": termo, "limit": 5, **_token_param()}
        r = httpx.get(BRAPI_LIST_URL, params=params, timeout=SEARCH_TIMEOUT, follow_redirects=True)
        if r.status_code in (401, 403, 429):
            logger.warning("BRAPI search %s rejeitado (%s)", termo, r.status_code)
            _CACHE[cache_key] = (agora, None)
            return None
        if r.status_code >= 400:
            _CACHE[cache_key] = (agora, None)
            return None
        payload = r.json()
        stocks = payload.get("stocks") or []
        _CACHE[cache_key] = (agora, stocks)
        return stocks
    except (httpx.HTTPError, httpx.TimeoutException, ValueError, KeyError) as exc:
        logger.warning("BRAPI search %s falhou (%s)", termo, exc)
        _CACHE[cache_key] = (agora, None)
        return None


def search_ticker_by_name(nome_emissor: str) -> str | None:
    """Busca ticker B3 pelo nome do emissor via BRAPI ``/quote/list?search=``.

    Cascade: tenta nome completo normalizado → primeiras 2 palavras → 1ª
    palavra. Empíricamente, CVM publica o nome jurídico ("GOL LINHAS AEREAS
    INTELIGENTES") enquanto BRAPI indexa o short name ("GOL LINHAS AEREAS PN"),
    então a busca por substring falha sem o fallback.

    Anti-falso-positivo: BRAPI ?search=GOL devolve GOLD11/AURO11 (ETFs de
    ouro). ``_filtrar_por_match_de_nome`` exige que o ``name`` do stock
    compartilhe tokens significativos com o emissor antes de aceitar o match.

    Cache TTL 6h por termo amortiza o limite de 250 req/dia do tier free.
    """
    nome_norm = _normalizar_nome(nome_emissor)
    if not nome_norm:
        return None
    emissor_tokens = set(nome_norm.split())

    palavras = nome_norm.split()
    candidatos: list[str] = [nome_norm]
    if len(palavras) > 2:
        candidatos.append(" ".join(palavras[:2]))
    if len(palavras) > 1:
        candidatos.append(palavras[0])

    visto: set[str] = set()
    for termo in candidatos:
        if termo in visto:
            continue
        visto.add(termo)
        stocks = _buscar_brapi_stocks(termo)
        if not stocks:
            continue
        aprovados = _filtrar_por_match_de_nome(stocks, emissor_tokens)
        ticker = _ranque_ticker(aprovados)
        if ticker:
            return ticker
    return None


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
