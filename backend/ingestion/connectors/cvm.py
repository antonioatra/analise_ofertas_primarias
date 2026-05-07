"""Conector CVM — Ofertas Públicas de Distribuição (Resolução 160).

Fonte: https://dados.cvm.gov.br/dataset/oferta-distrib (open data, sem auth).
Atualiza diariamente. Cobre debêntures, CRI, CRA, FIDC, ações em
distribuição primária registrados na CVM sob a Resolução 160 (regime
atual desde 2022, substituiu ICVM 400 e 476).

Pipeline:
1. Download ZIP completo (~5 MB) com cache 24h em disco
2. Extrai `oferta_resolucao_160.csv` (delimitador `;`, encoding latin-1)
3. Filtra por valor mobiliário no nosso escopo + tipo PRIMARIA
4. Converte em `OfertaCVM` com flag `em_distribuicao` derivada
"""
from __future__ import annotations

import io
import logging
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
import pandas as pd
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from backend.core.models import OfertaCVM

logger = logging.getLogger(__name__)

CVM_ZIP_URL = (
    "https://dados.cvm.gov.br/dados/OFERTA/DISTRIB/DADOS/oferta_distribuicao.zip"
)
CSV_INTERNO_R160 = "oferta_resolucao_160.csv"

CACHE_DIR = Path("backend/data/cache")
CACHE_PATH = CACHE_DIR / "cvm_oferta_distribuicao.zip"
TTL_HORAS = 24

# Valores mobiliários no nosso escopo (renda fixa de crédito privado primário)
ESCOPO_VALOR_MOBILIARIO = {
    "Debêntures",
    "CRI",
    "Certificados de Recebíveis Imobiliários",
    "CRA",
    "Certificados de Recebíveis do Agronegócio",
    "Cotas de FIDC",
    "Notas Comerciais",
    "Letras Financeiras",
}


class CVMConnectorError(RuntimeError):
    pass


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
def _baixar_zip(destino: Path = CACHE_PATH, timeout: float = 60.0) -> Path:
    destino.parent.mkdir(parents=True, exist_ok=True)
    logger.info("Baixando ZIP CVM para %s", destino)
    with httpx.stream("GET", CVM_ZIP_URL, timeout=timeout, follow_redirects=True) as r:
        r.raise_for_status()
        with open(destino, "wb") as f:
            for chunk in r.iter_bytes(chunk_size=64 * 1024):
                f.write(chunk)
    logger.info("Download CVM: %s bytes", destino.stat().st_size)
    return destino


def _garantir_zip() -> Path:
    if _cache_valido():
        return CACHE_PATH
    return _baixar_zip()


# ============================================================
# Parsing
# ============================================================

def _ler_csv_resolucao_160(zip_path: Path = CACHE_PATH) -> pd.DataFrame:
    with zipfile.ZipFile(zip_path) as z:
        if CSV_INTERNO_R160 not in z.namelist():
            raise CVMConnectorError(
                f"CSV {CSV_INTERNO_R160!r} não encontrado no ZIP. "
                f"Conteúdo: {z.namelist()}"
            )
        with z.open(CSV_INTERNO_R160) as f:
            return pd.read_csv(
                f,
                sep=";",
                encoding="latin-1",
                dtype=str,
                low_memory=False,
            )


def _to_date(s: object) -> date | None:
    if s is None or pd.isna(s) or s == "":
        return None
    s_str = str(s).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s_str, fmt).date()
        except ValueError:
            continue
    return None


def _to_float(s: object) -> float | None:
    if s is None or pd.isna(s) or s == "":
        return None
    s_str = str(s).replace(",", ".")
    try:
        return float(s_str)
    except (ValueError, TypeError):
        return None


def _to_bool(s: object) -> bool:
    if s is None or pd.isna(s):
        return False
    return str(s).strip().upper() in ("S", "SIM", "Y", "YES", "TRUE", "1")


def _row_to_oferta(row: pd.Series) -> OfertaCVM | None:
    """Mapeia 1 linha do CSV CVM para `OfertaCVM`. Retorna None se inválida."""
    numero_req = row.get("Numero_Requerimento")
    if pd.isna(numero_req) or not numero_req:
        return None

    valor_mob = row.get("Valor_Mobiliario") or ""
    if not valor_mob:
        return None

    nome_emissor = row.get("Nome_Emissor") or ""
    if not nome_emissor:
        return None

    data_enc = _to_date(row.get("Data_Encerramento"))
    em_distrib = data_enc is None or data_enc >= date.today()

    return OfertaCVM(
        numero_requerimento=str(numero_req),
        numero_processo=str(row.get("Numero_Processo") or "") or None,
        valor_mobiliario=str(valor_mob).strip(),
        nome_emissor=str(nome_emissor).strip(),
        cnpj_emissor=str(row.get("CNPJ_Emissor") or "") or None,
        nome_lider=str(row.get("Nome_Lider") or "") or None,
        tipo_oferta=str(row.get("Tipo_Oferta") or "").strip(),
        data_requerimento=_to_date(row.get("Data_requerimento")),
        data_registro=_to_date(row.get("Data_Registro")),
        data_encerramento=data_enc,
        status=str(row.get("Status_Requerimento") or "").strip(),
        qtde_total_registrada=_to_float(row.get("Qtde_Total_Registrada")),
        valor_total_registrado=_to_float(row.get("Valor_Total_Registrado")),
        titulo_incentivado=_to_bool(row.get("Titulo_incentivado")),
        titulo_sustentavel=_to_bool(row.get("Titulo_classificado_como_sustentavel")),
        publico_alvo=str(row.get("Publico_alvo") or "") or None,
        em_distribuicao=em_distrib,
    )


# ============================================================
# API pública
# ============================================================

def fetch_ofertas_cvm(
    *,
    apenas_em_distribuicao: bool = True,
    apenas_primaria: bool = True,
    apenas_escopo: bool = True,
    distribuidor_lider: str | None = None,
    forcar_download: bool = False,
    limit: int = 200,
) -> list[OfertaCVM]:
    """Busca ofertas registradas na CVM sob Resolução 160.

    Args:
        apenas_em_distribuicao: filtra ofertas com encerramento futuro ou nulo.
        apenas_primaria: filtra `Tipo_Oferta == 'PRIMARIA'`.
        apenas_escopo: filtra valores mobiliários do nosso escopo (debêntures, CRI, CRA, FIDC, NC, LF).
        distribuidor_lider: substring case-insens em `Nome_Lider` (ex: "BTG", "XP", "Itaú").
        forcar_download: ignora cache local.
        limit: máximo de ofertas devolvidas (ordenadas por data_registro desc).
    """
    try:
        if forcar_download:
            CACHE_PATH.unlink(missing_ok=True)
        zip_path = _garantir_zip()
        df = _ler_csv_resolucao_160(zip_path)

        if apenas_primaria:
            df = df[df["Tipo_Oferta"].str.upper() == "PRIMARIA"]
        if apenas_escopo:
            df = df[df["Valor_Mobiliario"].isin(ESCOPO_VALOR_MOBILIARIO)]
        if distribuidor_lider:
            mask = df["Nome_Lider"].fillna("").str.contains(
                distribuidor_lider, case=False, na=False, regex=False
            )
            df = df[mask]

        # Ordena por data de registro desc (mais recentes primeiro)
        df = df.sort_values("Data_Registro", ascending=False, na_position="last")

        ofertas: list[OfertaCVM] = []
        for _, row in df.iterrows():
            oferta = _row_to_oferta(row)
            if oferta is None:
                continue
            if apenas_em_distribuicao and not oferta.em_distribuicao:
                continue
            ofertas.append(oferta)
            if len(ofertas) >= limit:
                break

        logger.info(
            "CVM: %d ofertas (filtros: distrib=%s primaria=%s escopo=%s lider=%s)",
            len(ofertas), apenas_em_distribuicao, apenas_primaria, apenas_escopo, distribuidor_lider,
        )
        return ofertas
    except (httpx.HTTPError, httpx.TimeoutException, CVMConnectorError, zipfile.BadZipFile) as exc:
        logger.warning("CVM: falhou (%s); retornando lista vazia", exc)
        return []
    except (KeyError, ValueError) as exc:
        logger.warning("CVM: parse falhou (%s); CSV pode ter mudado de schema", exc)
        return []
