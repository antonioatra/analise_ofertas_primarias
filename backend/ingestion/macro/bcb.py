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


class BCBConnectorError(RuntimeError):
    """Erro irrecuperável do conector BCB."""


@dataclass(frozen=True)
class MacroSnapshotBCB:
    """Snapshot de macro vindo do BCB SGS (dados reais)."""
    selic_atual: float
    ipca_12m: float
    cdi_anualizado: float
    data_atualizacao: str  # ISO date da última observação SELIC

    def to_termometro_overrides(self) -> dict[str, Any]:
        """Devolve dict pronto para hidratar `Termometro` do mock."""
        return {
            "selic_atual": round(self.selic_atual, 2),
            "ipca_12m": round(self.ipca_12m, 2),
        }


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
        snap = MacroSnapshotBCB(
            selic_atual=selic,
            ipca_12m=ipca,
            cdi_anualizado=cdi,
            data_atualizacao=data_iso,
        )
        logger.info("BCB snapshot OK: SELIC=%.2f IPCA12m=%.2f CDI=%.2f", selic, ipca, cdi)
        return snap
    except (httpx.HTTPError, httpx.TimeoutException, BCBConnectorError, KeyError, ValueError) as exc:
        logger.warning("BCB snapshot falhou (%s); usando fallback", exc)
        return None
