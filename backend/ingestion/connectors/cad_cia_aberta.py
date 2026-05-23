"""Cadastro CVM de Companhias Abertas (D22-polish.10).

Fonte: https://dados.cvm.gov.br/dados/CIA_ABERTA/CAD/DADOS/cad_cia_aberta.csv
(open data, sem auth, atualizado pela CVM diariamente).

Para o produto: distinguir IPO real (empresa pré-listagem) de Follow-on
(empresa já listada emitindo nova série) sem depender da BRAPI — que caiu
no paywall (D22-polish.6) para tickers ilíquidos e deslistados.

Regra:
- CNPJ presente com SIT='ATIVO'    → cia aberta viva → Follow-on
- CNPJ presente com SIT='CANCELADA'→ cia que foi listada e morreu/incorporou → Re-IPO
- CNPJ ausente do cadastro          → IPO real (pré-listagem)

Cobertura empírica: 2673 cias na base (>99% das empresas que algum dia
fizeram oferta primária ou IPO no Brasil).

Cache TTL 7 dias. Schema do CSV (latin-1, ; como separador):
  CNPJ_CIA, DENOM_SOCIAL, DENOM_COMERC, DT_REG, DT_CONST, DT_CANCEL,
  MOTIVO_CANCEL, SIT, DT_INI_SIT, CD_CVM, ...
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal

import httpx
import pandas as pd
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

logger = logging.getLogger(__name__)

CAD_URL = "https://dados.cvm.gov.br/dados/CIA_ABERTA/CAD/DADOS/cad_cia_aberta.csv"
CACHE_DIR = Path("backend/data/cache")
CACHE_PATH = CACHE_DIR / "cad_cia_aberta.csv"
TTL_DIAS = 7
_CNPJ_RE = re.compile(r"\D")

# Cache em memória: dict[cnpj_normalizado_14d] -> situação ('ATIVO' | 'CANCELADA' | ...)
_INDEX: dict[str, str] | None = None
_INDEX_DATA: datetime | None = None


SituacaoCia = Literal["ATIVO", "CANCELADA", "AUSENTE"]
ClassificacaoRV = Literal["IPO", "Follow-on", "Re-IPO"]


def _normalizar_cnpj(cnpj: str) -> str:
    return _CNPJ_RE.sub("", cnpj or "")


def _cache_valido(path: Path, ttl_dias: int = TTL_DIAS) -> bool:
    if not path.exists():
        return False
    idade = datetime.now() - datetime.fromtimestamp(path.stat().st_mtime)
    return idade < timedelta(days=ttl_dias)


@retry(
    retry=retry_if_exception_type((httpx.HTTPError, httpx.TimeoutException)),
    stop=stop_after_attempt(2),
    wait=wait_exponential(multiplier=1, min=1, max=4),
    reraise=True,
)
def _baixar_csv(destino: Path, timeout: float = 30.0) -> Path:
    destino.parent.mkdir(parents=True, exist_ok=True)
    logger.info("Baixando cad_cia_aberta para %s", destino)
    with httpx.stream("GET", CAD_URL, timeout=timeout, follow_redirects=True) as r:
        r.raise_for_status()
        with open(destino, "wb") as f:
            for chunk in r.iter_bytes(chunk_size=64 * 1024):
                f.write(chunk)
    return destino


def _garantir_csv() -> Path:
    if _cache_valido(CACHE_PATH):
        return CACHE_PATH
    return _baixar_csv(CACHE_PATH)


def _construir_index() -> dict[str, str]:
    """Lê o CSV e devolve `{cnpj_norm_14d: SIT}`."""
    path = _garantir_csv()
    df = pd.read_csv(path, sep=";", encoding="latin-1", dtype=str, low_memory=False)
    if "CNPJ_CIA" not in df.columns or "SIT" not in df.columns:
        raise RuntimeError(f"Schema cad_cia_aberta inesperado: {list(df.columns)[:10]}")
    out: dict[str, str] = {}
    for _, row in df.iterrows():
        cnpj = _normalizar_cnpj(str(row.get("CNPJ_CIA") or ""))
        sit = str(row.get("SIT") or "").strip().upper()
        if len(cnpj) == 14 and sit:
            # Mantém ATIVO se o CNPJ aparecer duas vezes (raro). Cancelado >
            # ATIVO seria errado.
            if cnpj not in out or sit == "ATIVO":
                out[cnpj] = sit
    return out


def _get_index() -> dict[str, str]:
    """Singleton lazy do índice — recarrega a cada 24h pra pegar updates."""
    global _INDEX, _INDEX_DATA
    agora = datetime.now()
    if _INDEX is not None and _INDEX_DATA is not None:
        if agora - _INDEX_DATA < timedelta(hours=24):
            return _INDEX
    try:
        _INDEX = _construir_index()
        _INDEX_DATA = agora
        logger.info("cad_cia_aberta: %d CNPJs indexados", len(_INDEX))
    except Exception as exc:  # noqa: BLE001 — degradação consciente
        logger.warning("cad_cia_aberta falhou (%s); usando índice vazio", exc)
        _INDEX = {}
        _INDEX_DATA = agora
    return _INDEX


def situacao_cia(cnpj: str) -> SituacaoCia:
    """Resolve a situação da cia aberta a partir do CNPJ.

    Retorna 'AUSENTE' quando o CNPJ não está no cadastro CVM (empresa não
    registrada como aberta → IPO real ou empresa privada).
    """
    cnpj_norm = _normalizar_cnpj(cnpj)
    if len(cnpj_norm) != 14:
        return "AUSENTE"
    idx = _get_index()
    sit = idx.get(cnpj_norm)
    if not sit:
        return "AUSENTE"
    if sit == "ATIVO":
        return "ATIVO"
    return "CANCELADA"


def classificar_rv(cnpj: str, valor_mobiliario: str | None = None) -> ClassificacaoRV:
    """Classifica oferta RV em IPO / Follow-on / Re-IPO via cadastro CVM.

    Independente da BRAPI (que caiu no paywall pra tickers ilíquidos).
    BDR fica fora do escopo desta função — caller checa antes.

    Regras:
    - cia ATIVA → empresa listada → Follow-on
    - cia CANCELADA → empresa que já foi listada e morreu/incorporou → Re-IPO
    - cia AUSENTE → empresa não registrada como aberta → IPO real

    `valor_mobiliario` está aceito por simetria com `cvm._row_to_oferta_rv`,
    mas não muda a classificação (BDR é tratado fora).
    """
    sit = situacao_cia(cnpj)
    if sit == "ATIVO":
        return "Follow-on"
    if sit == "CANCELADA":
        return "Re-IPO"
    return "IPO"


def reset_cache() -> None:
    """Força reload do índice na próxima chamada (testes/troubleshooting)."""
    global _INDEX, _INDEX_DATA
    _INDEX = None
    _INDEX_DATA = None
