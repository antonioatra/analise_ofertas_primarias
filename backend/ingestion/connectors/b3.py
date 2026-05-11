"""Conector B3 — boletim D-1 oficial (substitui BRAPI removido em 10/05/2026).

Fonte oficial e gratuita da B3 para cotações ajustadas, proventos e volumes
diários (D-1). Cobre ações, FIIs e BDRs — base para os blocos de RV e FII.

Endpoint base (ainda a confirmar formato exato em D2):
    https://arquivos.b3.com.br/api/download/instruments-file/...

Cache local em parquet por data: ``backend/data/b3_d1/{YYYY-MM-DD}.parquet``.

Status (10/05/2026 — D1 do reescopo)
------------------------------------
ESQUELETO. As 3 funções P0 abaixo (`fetch_cotacao_d1`, `fetch_proventos`,
`fetch_volume_medio`) ainda lançam `NotImplementedError` — implementação
real entra em D2-D3 conforme `_docs/tarefas_ate_28_05.md` §1.

As funções `fetch_ibovespa` e `fetch_cotacoes_acoes` existem para preservar
a interface que o `main.py` esperava do antigo `brapi.py` (degradação
gracioso: retornam `None`/`{}` até a implementação real chegar). Quando o
boletim D-1 estiver integrado, elas devem passar a derivar do mesmo cache
parquet em vez de chamar API externa separada.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

# Diretório onde os parquets diários do boletim D-1 são cacheados.
# Lazy: só é criado pela função que escreve, não na importação.
CACHE_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "b3_d1"


# ============================================================
# Tipos públicos (compat com a interface do antigo brapi.py)
# ============================================================

@dataclass(frozen=True)
class CotacaoIndice:
    """Cotação de um índice (Ibov, IFIX, etc.)."""
    ticker: str
    valor_atual: float
    valor_anterior: float
    delta_pct: float


@dataclass(frozen=True)
class CotacaoAcao:
    """Cotação detalhada de uma ação/FII/BDR para a página de RV / FIIs."""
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


@dataclass(frozen=True)
class Provento:
    """Provento (dividendo, JCP, rendimento de FII) pago em uma data."""
    ticker: str
    data_com: str       # ISO YYYY-MM-DD
    data_pagamento: str  # ISO YYYY-MM-DD
    tipo: str           # "DIVIDENDO" | "JCP" | "RENDIMENTO" | "BONIFICACAO"
    valor_por_cota: float


# ============================================================
# Funções P0 — implementação real em D2-D3
# ============================================================

def fetch_cotacao_d1(tickers: list[str]) -> dict[str, CotacaoAcao]:
    """Cotação de fechamento D-1 do boletim oficial B3.

    Cobre ações (PETR4, VALE3, ...), FIIs (HGLG11, KNRI11, ...) e BDRs.
    Implementação real (D2-D3) deve:
    1. Verificar cache parquet em ``CACHE_DIR / f"{data_ref}.parquet"``.
    2. Se ausente, baixar arquivo D-1 da B3 e persistir.
    3. Filtrar pelos tickers solicitados.
    4. Devolver dict {ticker: CotacaoAcao} — tickers ausentes omitidos.
    """
    raise NotImplementedError("Conector B3 D-1 será implementado em D2-D3.")


def fetch_proventos(ticker: str, janela_meses: int = 12) -> list[Provento]:
    """Proventos pagos por um ativo nos últimos N meses (default 12m).

    Para ações: dividendos + JCP + bonificações.
    Para FIIs: rendimentos mensais (base do DY 12m).
    Implementação D2-D3.
    """
    raise NotImplementedError("Conector B3 D-1 será implementado em D2-D3.")


def fetch_volume_medio(ticker: str, janela: int = 21) -> float:
    """Volume médio diário em BRL nos últimos N pregões (default 21 = 1 mês).

    Métrica de liquidez usada no scorer de FIIs (peso 5%) e como filtro
    de exclusão para ações com liquidez insuficiente. Implementação D2-D3.
    """
    raise NotImplementedError("Conector B3 D-1 será implementado em D2-D3.")


# ============================================================
# Compat com brapi.py removido — degradação gracioso (retornam None/{})
# ============================================================

def fetch_ibovespa() -> CotacaoIndice | None:
    """Cotação atual do Ibovespa (^BVSP).

    STUB temporário (D1) — retorna ``None`` até o boletim D-1 estar
    integrado. Chamadores em ``main.py`` (/insights, /relatorio) tratam
    ``None`` caindo para o valor mock do termômetro. TODO: derivar do
    parquet diário em D2-D3.
    """
    return None


def fetch_cotacoes_acoes(tickers: list[str]) -> dict[str, CotacaoAcao]:
    """Cotação de N ações para enriquecer ofertas RV.

    STUB temporário (D1) — retorna ``{}`` (chamador devolve ofertas sem
    enriquecimento). Em D2-D3 vai delegar para ``fetch_cotacao_d1``.
    """
    return {}


def to_termometro_overrides(cot: CotacaoIndice | None) -> dict:
    """Converte CotacaoIndice → dict de overrides do termômetro do Dashboard."""
    if cot is None:
        return {}
    return {
        "ibovespa": f"{cot.valor_atual:,.0f}".replace(",", "."),
        "ibovespa_delta": cot.delta_pct,
    }
