"""Conector BCB SGS — Sistema Gerador de Séries Temporais do Banco Central.

Fonte real e estável para SELIC, IPCA e CDI. Sem auth.

API doc: https://www3.bcb.gov.br/sgspub/
Endpoint: https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from typing import Any

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

logger = logging.getLogger(__name__)

BCB_API_BASE = "https://api.bcb.gov.br/dados/serie"

# Códigos SGS
SERIE_SELIC_ANUALIZADA = 1178   # SELIC anualizada base 252 (% a.a.) — diário
SERIE_IPCA_MENSAL = 433         # IPCA variação mensal (%) — mensal
SERIE_CDI_DIARIO = 12           # Taxa CDI (% a.d.) — diário
SERIE_USD_PTAX_VENDA = 1        # USD/BRL PTAX venda (R$) — diário
SERIE_FOCUS_SELIC_12M = 4189    # Expectativa Focus SELIC fim 12m (% a.a.)
SERIE_FOCUS_IPCA_12M = 4188     # Expectativa Focus IPCA acumulado 12m (%)


class BCBConnectorError(RuntimeError):
    """Erro irrecuperável do conector BCB."""


@dataclass(frozen=True)
class MacroSnapshotBCB:
    """Snapshot de macro vindo do BCB SGS (dados reais)."""
    selic_atual: float
    ipca_12m: float
    cdi_anualizado: float
    dolar_venda: float | None         # USD/BRL PTAX venda
    selic_proj_12m: float | None      # expectativa Focus
    ipca_proj_12m: float | None       # expectativa Focus
    data_atualizacao: str             # ISO date da última observação SELIC

    def to_termometro_overrides(self) -> dict[str, Any]:
        """Devolve dict pronto para hidratar `Termometro` do mock.

        Inclui apenas campos com valor não-nulo, pra preservar o mock como
        fallback dos campos que falharem na coleta real.
        """
        ov: dict[str, Any] = {
            "selic_atual": round(self.selic_atual, 2),
            "ipca_12m": round(self.ipca_12m, 2),
        }
        if self.dolar_venda is not None:
            ov["dolar"] = round(self.dolar_venda, 4)
        if self.selic_proj_12m is not None:
            ov["selic_projecao_12m"] = round(self.selic_proj_12m, 2)
        if self.ipca_proj_12m is not None:
            ov["ipca_projecao"] = round(self.ipca_proj_12m, 2)
        return ov


@retry(
    retry=retry_if_exception_type((httpx.HTTPError, httpx.TimeoutException)),
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=0.5, min=1, max=4),
    reraise=True,
)
def _fetch_serie(codigo: int, ultimos_n: int = 1, timeout: float = 5.0) -> list[dict]:
    """Busca últimas N observações de uma série SGS.

    Cada item: {"data": "DD/MM/YYYY", "valor": "string"}.
    """
    url = f"{BCB_API_BASE}/bcdata.sgs.{codigo}/dados/ultimos/{ultimos_n}"
    resp = httpx.get(url, params={"formato": "json"}, timeout=timeout)
    resp.raise_for_status()
    payload = resp.json()
    if not isinstance(payload, list):
        raise BCBConnectorError(f"Resposta inesperada da série {codigo}: {payload!r}")
    return payload


def _selic_atual() -> tuple[float, str]:
    pontos = _fetch_serie(SERIE_SELIC_ANUALIZADA, ultimos_n=1)
    if not pontos:
        raise BCBConnectorError("Série SELIC vazia")
    p = pontos[-1]
    return float(p["valor"]), _to_iso(p["data"])


def _cdi_anualizado() -> float:
    """CDI diário → anualizado base 252.

    Fórmula: (1 + cdi_d/100)^252 - 1.
    """
    pontos = _fetch_serie(SERIE_CDI_DIARIO, ultimos_n=1)
    if not pontos:
        raise BCBConnectorError("Série CDI vazia")
    cdi_diario = float(pontos[-1]["valor"])
    return ((1 + cdi_diario / 100) ** 252 - 1) * 100


def _ipca_acumulado_12m() -> float:
    """IPCA acumulado 12 meses via composição multiplicativa.

    Fórmula: ∏(1 + ipca_mes_i/100) - 1, sobre os 12 meses mais recentes.
    """
    pontos = _fetch_serie(SERIE_IPCA_MENSAL, ultimos_n=12)
    if len(pontos) < 12:
        raise BCBConnectorError(f"IPCA: esperava 12 meses, recebi {len(pontos)}")
    acumulado = 1.0
    for p in pontos:
        acumulado *= 1 + float(p["valor"]) / 100
    return (acumulado - 1) * 100


def _dolar_ptax() -> float | None:
    """USD/BRL PTAX venda fim-de-dia (BCB SGS série 1)."""
    try:
        pontos = _fetch_serie(SERIE_USD_PTAX_VENDA, ultimos_n=1)
        return float(pontos[-1]["valor"]) if pontos else None
    except (httpx.HTTPError, BCBConnectorError, KeyError, ValueError) as exc:
        logger.warning("PTAX venda: falhou (%s)", exc)
        return None


def _focus_selic_12m() -> float | None:
    """Expectativa Focus SELIC fim 12m (média da pesquisa Focus)."""
    try:
        pontos = _fetch_serie(SERIE_FOCUS_SELIC_12M, ultimos_n=1)
        return float(pontos[-1]["valor"]) if pontos else None
    except (httpx.HTTPError, BCBConnectorError, KeyError, ValueError) as exc:
        logger.warning("Focus SELIC 12m: falhou (%s)", exc)
        return None


def _focus_ipca_12m() -> float | None:
    """Expectativa Focus IPCA acumulado 12m.

    NOTA: a série 4188 do SGS pode retornar projeção mensal específica
    (não 12m acumulado) dependendo do contexto da última divulgação.
    Para evitar exibir valor com semântica confusa na UI, retornamos None
    quando o valor parece ser projeção mensal (< 2%). Valores >= 2%
    são consistentes com IPCA acumulado 12m.
    """
    try:
        pontos = _fetch_serie(SERIE_FOCUS_IPCA_12M, ultimos_n=1)
        if not pontos:
            return None
        valor = float(pontos[-1]["valor"])
        # Heurística: IPCA 12m sempre > 2% no Brasil moderno; abaixo é mensal
        return valor if valor >= 2.0 else None
    except (httpx.HTTPError, BCBConnectorError, KeyError, ValueError) as exc:
        logger.warning("Focus IPCA 12m: falhou (%s)", exc)
        return None


def _to_iso(data_br: str) -> str:
    """Converte 'DD/MM/YYYY' → 'YYYY-MM-DD'."""
    return datetime.strptime(data_br, "%d/%m/%Y").date().isoformat()


# ============================================================
# API pública (com cache e fallback)
# ============================================================

@lru_cache(maxsize=1)
def fetch_macro_snapshot(_cache_bust: int = 0) -> MacroSnapshotBCB | None:
    """Busca snapshot completo do BCB.

    Usa lru_cache para evitar martelar o BCB. Para invalidar manualmente,
    chame `fetch_macro_snapshot.cache_clear()` ou passe `_cache_bust`.
    Devolve None em caso de falha (após retries) — chamador deve usar fallback.
    """
    try:
        selic, data_iso = _selic_atual()
        cdi = _cdi_anualizado()
        ipca = _ipca_acumulado_12m()
        # Os 3 abaixo são best-effort — falham silenciosamente
        dolar = _dolar_ptax()
        selic_proj = _focus_selic_12m()
        ipca_proj = _focus_ipca_12m()
        snap = MacroSnapshotBCB(
            selic_atual=selic,
            ipca_12m=ipca,
            cdi_anualizado=cdi,
            dolar_venda=dolar,
            selic_proj_12m=selic_proj,
            ipca_proj_12m=ipca_proj,
            data_atualizacao=data_iso,
        )
        logger.info(
            "BCB snapshot OK: SELIC=%.2f IPCA12m=%.2f CDI=%.2f USD=%s SELIC12m_focus=%s IPCA12m_focus=%s",
            selic, ipca, cdi, dolar, selic_proj, ipca_proj,
        )
        return snap
    except (httpx.HTTPError, httpx.TimeoutException, BCBConnectorError, KeyError, ValueError) as exc:
        logger.warning("BCB snapshot falhou (%s); usando fallback", exc)
        return None
