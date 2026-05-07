"""Conector Tesouro Direto via Tesouro Transparente (open data, sem auth).

Fonte: dataset CKAN "Taxas dos Títulos Ofertados pelo Tesouro Direto"
URL: https://www.tesourotransparente.gov.br/ckan/dataset/df56aa42-484a-4a59-8184-7676580c81e3

O CSV é histórico (todas as datas desde 2002). Usamos cache em disco com
TTL de 24h pra não baixar 100+ MB a cada chamada. Filtramos para a data
mais recente por (Tipo Titulo, Data Vencimento).
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
import pandas as pd
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from backend.core.models import TituloTesouro

logger = logging.getLogger(__name__)

TESOURO_CSV_URL = (
    "https://www.tesourotransparente.gov.br/ckan/dataset/"
    "df56aa42-484a-4a59-8184-7676580c81e3/resource/"
    "796d2059-14e9-44e3-80c9-2d9e30b405c1/download/"
    "precotaxatesourodireto.csv"
)

CACHE_DIR = Path("backend/data/cache")
CACHE_PATH = CACHE_DIR / "tesouro_precotaxa.csv"
TTL_HORAS = 24


class TesouroConnectorError(RuntimeError):
    """Falha irrecuperável no conector Tesouro Direto."""


# ============================================================
# Download + cache
# ============================================================

def _cache_valido(path: Path = CACHE_PATH, ttl_horas: int = TTL_HORAS) -> bool:
    if not path.exists():
        return False
    idade = datetime.now() - datetime.fromtimestamp(path.stat().st_mtime)
    return idade < timedelta(hours=ttl_horas)


@retry(
    retry=retry_if_exception_type((httpx.HTTPError, httpx.TimeoutException)),
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=10),
    reraise=True,
)
def _baixar_csv(destino: Path = CACHE_PATH, timeout: float = 60.0) -> Path:
    """Baixa o CSV completo do Tesouro Transparente para o cache local."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    logger.info("Baixando CSV do Tesouro Transparente para %s", destino)
    with httpx.stream("GET", TESOURO_CSV_URL, timeout=timeout, follow_redirects=True) as r:
        r.raise_for_status()
        with open(destino, "wb") as f:
            for chunk in r.iter_bytes(chunk_size=64 * 1024):
                f.write(chunk)
    logger.info("Download concluído: %s bytes", destino.stat().st_size)
    return destino


def _garantir_csv() -> Path:
    if _cache_valido():
        logger.debug("Usando cache válido do Tesouro: %s", CACHE_PATH)
        return CACHE_PATH
    return _baixar_csv()


# ============================================================
# Parsing
# ============================================================

def _parse_csv(path: Path = CACHE_PATH) -> pd.DataFrame:
    """Lê o CSV pt-BR (delimitador `;`, decimal `,`, datas DD/MM/YYYY)."""
    df = pd.read_csv(
        path,
        sep=";",
        decimal=",",
        encoding="latin-1",
        parse_dates=["Data Vencimento", "Data Base"],
        dayfirst=True,
    )
    return df


def _filtrar_ultima_data(df: pd.DataFrame) -> pd.DataFrame:
    """Mantém apenas a observação mais recente por (Tipo Titulo, Data Vencimento)."""
    return (
        df.sort_values("Data Base")
        .groupby(["Tipo Titulo", "Data Vencimento"], as_index=False)
        .tail(1)
        .reset_index(drop=True)
    )


# ============================================================
# API pública
# ============================================================

def fetch_titulos_tesouro(
    *,
    apenas_em_oferta: bool = True,
    forcar_download: bool = False,
) -> list[TituloTesouro]:
    """Busca a lista atual de títulos do Tesouro Direto com taxas e PU.

    Args:
        apenas_em_oferta: filtra títulos com vencimento no futuro (em oferta hoje).
        forcar_download: ignora cache e baixa o CSV do zero.

    Returns:
        Lista de TituloTesouro com a observação mais recente de cada papel.
        Lista vazia em caso de falha (após retries) — chamador deve tratar.
    """
    try:
        if forcar_download:
            CACHE_PATH.unlink(missing_ok=True)
        path = _garantir_csv()
        df = _parse_csv(path)
        df = _filtrar_ultima_data(df)

        if apenas_em_oferta:
            hoje = pd.Timestamp(date.today())
            df = df[df["Data Vencimento"] >= hoje]

        titulos = [
            TituloTesouro(
                tipo=row["Tipo Titulo"],
                vencimento=row["Data Vencimento"].date(),
                taxa_compra=float(row["Taxa Compra Manha"]),
                taxa_venda=float(row["Taxa Venda Manha"]),
                pu_compra=float(row["PU Compra Manha"]),
                pu_venda=float(row["PU Venda Manha"]),
                data_base=row["Data Base"].date(),
            )
            for _, row in df.iterrows()
        ]
        logger.info("Tesouro: %d títulos carregados (data base mais recente)", len(titulos))
        return sorted(titulos, key=lambda t: (t.tipo, t.vencimento))
    except (httpx.HTTPError, httpx.TimeoutException, TesouroConnectorError) as exc:
        logger.warning("Tesouro: download falhou (%s); retornando lista vazia", exc)
        return []
    except (KeyError, ValueError) as exc:
        logger.warning("Tesouro: parsing falhou (%s); CSV pode ter mudado de schema", exc)
        return []
