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

from backend.core.models import OfertaCVM, OfertaRV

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

# Cotas de FII (R160 Anexo C cobre emissões primárias e subsequentes de fundos
# fechados imobiliários). FIAGRO-FII entra junto: mesma estrutura jurídica.
ESCOPO_VALOR_MOBILIARIO_FII = {
    "Cotas de FII",
    "Cotas de FIAGRO - FII",
}

# Valores mobiliários de Renda Variável (escopo: "renda fixa e renda variável")
ESCOPO_VALOR_MOBILIARIO_RV = {
    "Ações",
    "Ações Ordinárias",
    "Ações Preferenciais",
    "BDR",
    "BDRs",
    "Brazilian Depositary Receipts",
    "UNIT",
    "Units",
    "Certificados de Depósito de Ações",
}

# Status de Requerimento que indicam oferta ainda viva na CVM. Outros
# (Encerrada, Caducada, Cancelada, Revogada, Suspensa, ...) saem do filtro
# `apenas_em_distribuicao`.
#
# D22d-rv (20/05) introduziu este filtro só para RV. D22-polish.5 (22/05)
# estendeu a derivação `em_distribuicao` para RF e FII usando o mesmo
# critério, depois de detectar que a derivação por data (`data_encerramento
# >= hoje`) incluía "Registro Caducado" e "Oferta Revogada" indevidamente
# (45 falsos positivos no slice FII em distribuição).
STATUS_EM_DISTRIBUICAO = {
    "Em distribuição",
    "Em análise",
    "Registro Concedido",
    "Aguardando Bookbuilding",  # fase pré-distribuição, ainda viva
}

# Alias retrocompatível — mantém imports antigos de outros módulos.
STATUS_RV_EM_DISTRIBUICAO = STATUS_EM_DISTRIBUICAO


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


def _to_int(s: object) -> int | None:
    """Converte número inteiro tolerando float-strings ('2', '2.0') ou números soltos."""
    if s is None or pd.isna(s):
        return None
    s_str = str(s).strip()
    if not s_str:
        return None
    try:
        return int(float(s_str))
    except (ValueError, TypeError):
        return None


def _to_bool(s: object) -> bool:
    if s is None or pd.isna(s):
        return False
    return str(s).strip().upper() in ("S", "SIM", "Y", "YES", "TRUE", "1")


def _to_str(s: object) -> str | None:
    """Normaliza valor do CSV para `str | None`, descartando NaN/vazio."""
    if s is None or pd.isna(s):
        return None
    out = str(s).strip()
    return out or None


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
    status_req = str(row.get("Status_Requerimento") or "").strip()
    # D22-polish.5: derivação por status (não por data). "Registro Caducado"
    # e "Oferta Revogada" tinham data_encerramento futura no R160 e entravam
    # como em-distribuição por engano.
    em_distrib = status_req in STATUS_EM_DISTRIBUICAO

    # D22-polish.10 — coordenador canonicalizado (BTG/Itaú/XP/...) por regex
    # sobre Nome_Lider; CNPJ_Lider guardado para futuro mapping fino.
    from backend.core.coordenador import canonicalizar
    nome_lider_raw = str(row.get("Nome_Lider") or "") or None
    cnpj_lider_raw = str(row.get("CNPJ_Lider") or "") or None
    coord_canon = canonicalizar(nome_lider_raw, cnpj_lider_raw)

    return OfertaCVM(
        numero_requerimento=str(numero_req),
        numero_processo=str(row.get("Numero_Processo") or "") or None,
        valor_mobiliario=str(valor_mob).strip(),
        nome_emissor=str(nome_emissor).strip(),
        cnpj_emissor=str(row.get("CNPJ_Emissor") or "") or None,
        nome_lider=nome_lider_raw,
        cnpj_lider=cnpj_lider_raw,
        coordenador_canonico=coord_canon,
        tipo_oferta=str(row.get("Tipo_Oferta") or "").strip(),
        data_requerimento=_to_date(row.get("Data_requerimento")),
        data_registro=_to_date(row.get("Data_Registro")),
        data_encerramento=data_enc,
        status=status_req,
        qtde_total_registrada=_to_float(row.get("Qtde_Total_Registrada")),
        valor_total_registrado=_to_float(row.get("Valor_Total_Registrado")),
        titulo_incentivado=_to_bool(row.get("Titulo_incentivado")),
        titulo_sustentavel=_to_bool(row.get("Titulo_classificado_como_sustentavel")),
        publico_alvo=str(row.get("Publico_alvo") or "") or None,
        em_distribuicao=em_distrib,
        gestor=str(row.get("Gestor") or "").strip() or None,
        administrador=str(row.get("Administrador") or "").strip() or None,
        # D22b — Campos estruturais do R160 (preenchimento 12–100%)
        tipo_lastro=_to_str(row.get("Tipo_lastro")),
        descricao_lastro=_to_str(row.get("Descricao_lastro")),
        descricao_garantias=_to_str(row.get("Descricao_garantias")),
        avaliador_risco=_to_str(row.get("Avaliador_Risco")),
        devedores_coobrigados=_to_str(row.get("Identificacao_devedores_coobrigados")),
        endereco_emissor_url=_to_str(row.get("Endereco_emissor_rede_mundial_computadores")),
        destinacao_recursos=_to_str(row.get("Destinacao_recursos")),
        agente_fiduciario=_to_str(row.get("Agente_fiduciario")),
        custodiante=_to_str(row.get("Custodiante")),
        escriturador=_to_str(row.get("Escriturador")),
        grupo_coordenador=_to_str(row.get("Grupo_Coordenador")),
        # D22c — Campos do R160 com boa cobertura em FII (e também úteis em RF).
        mercado_negociacao=_to_str(row.get("Mercado_negociacao")),
        regime_distribuicao=_to_str(row.get("Regime_distribuicao")),
        bookbuilding=_to_bool(row.get("Bookbuilding")),
        tipo_requerimento=_to_str(row.get("Tipo_requerimento")),
        numero_emissao_csv=_to_int(row.get("Emissao")),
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


# ============================================================
# Emissões primárias de FII (Cotas de FII / Cotas de FIAGRO-FII)
# ============================================================

def fetch_emissoes_fii_cvm(
    *,
    apenas_em_distribuicao: bool = True,
    apenas_primaria: bool = True,
    forcar_download: bool = False,
    limit: int = 100,
) -> list[OfertaCVM]:
    """Busca emissões primárias de cotas de FII (Anexo C da R160).

    Mesmo dataset que `fetch_ofertas_cvm`, slice diferente (escopo FII em vez de
    crédito privado). Os campos `gestor` e `administrador` vêm preenchidos pelo
    R160 — o R160 de cotas de fundo expõe explicitamente esses campos, ao
    contrário do R160 de RF onde ficam nulos.
    """
    try:
        if forcar_download:
            CACHE_PATH.unlink(missing_ok=True)
        zip_path = _garantir_zip()
        df = _ler_csv_resolucao_160(zip_path)

        if apenas_primaria:
            df = df[df["Tipo_Oferta"].str.upper() == "PRIMARIA"]
        df = df[df["Valor_Mobiliario"].isin(ESCOPO_VALOR_MOBILIARIO_FII)]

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
            "CVM FII: %d emissões (distrib=%s primaria=%s)",
            len(ofertas), apenas_em_distribuicao, apenas_primaria,
        )
        return ofertas
    except (httpx.HTTPError, httpx.TimeoutException, CVMConnectorError, zipfile.BadZipFile) as exc:
        logger.warning("CVM FII: falhou (%s); retornando lista vazia", exc)
        return []
    except (KeyError, ValueError) as exc:
        logger.warning("CVM FII: parse falhou (%s); CSV pode ter mudado de schema", exc)
        return []


# ============================================================
# Renda Variável — IPO / Follow-on / BDR
# ============================================================

def _row_to_oferta_rv(row: pd.Series) -> OfertaRV | None:
    """Mapeia 1 linha do CSV CVM (filtrada para RV) para `OfertaRV`."""
    numero_req = row.get("Numero_Requerimento")
    if pd.isna(numero_req) or not numero_req:
        return None

    valor_mob = str(row.get("Valor_Mobiliario") or "").strip()
    if not valor_mob:
        return None

    nome_emissor = str(row.get("Nome_Emissor") or "").strip()
    if not nome_emissor:
        return None

    cnpj = str(row.get("CNPJ_Emissor") or "").strip() or None

    # Classifica tipo do valor mobiliário
    valor_mob_lower = valor_mob.lower()
    if "bdr" in valor_mob_lower or "brazilian" in valor_mob_lower:
        tipo_vm = "BDR"
    elif "unit" in valor_mob_lower:
        tipo_vm = "UNIT"
    else:
        tipo_vm = "Ações"

    # D22-polish.10: IPO×Follow-on×Re-IPO via cadastro CVM de cia aberta.
    # Antes dependia de BRAPI search (que caiu no paywall pra tickers
    # ilíquidos/deslistados), e GOL/VIA/BRF — empresas LISTADAS ou já
    # deslistadas — caíam erroneamente em "IPO". Cadastro CVM é authoritative:
    # ATIVA→Follow-on, CANCELADA→Re-IPO, AUSENTE→IPO real.
    if tipo_vm == "BDR":
        tipo_oferta = "Listagem BDR"
    else:
        from backend.ingestion.connectors.cad_cia_aberta import classificar_rv
        tipo_oferta = classificar_rv(cnpj or "", valor_mobiliario=valor_mob)

    # D22-polish.10 — coordenador canônico (BTG/Itaú/XP/...).
    from backend.core.coordenador import canonicalizar
    nome_lider_rv = str(row.get("Nome_Lider") or "").strip() or None

    # D22-polish.10 — natureza primária/secundária/mista (R160 `Tipo_Oferta`).
    tipo_oferta_raw = str(row.get("Tipo_Oferta") or "").strip().upper()
    natureza: str | None = None
    if tipo_oferta_raw == "PRIMARIA":
        natureza = "primaria"
    elif tipo_oferta_raw == "SECUNDARIA":
        natureza = "secundaria"
    elif tipo_oferta_raw == "MISTA":
        natureza = "mista"

    publico_alvo = str(row.get("Publico_alvo") or "").strip() or None

    return OfertaRV(
        id=f"RV-CVM-{numero_req}",
        emissor=nome_emissor,
        cnpj=cnpj,
        ticker=None,
        tipo_valor_mobiliario=tipo_vm,
        tipo_oferta=tipo_oferta,
        coordenador_lider=nome_lider_rv,
        coordenador_canonico=canonicalizar(nome_lider_rv),
        natureza_oferta=natureza,
        publico_alvo=publico_alvo,
        numero_acoes_ofertadas=_to_float(row.get("Qtde_Total_Registrada")),
        valor_total_ofertado=_to_float(row.get("Valor_Total_Registrado")),
        destinacao_recursos=_to_str(row.get("Destinacao_recursos")),
        data_inicio=_to_date(row.get("Data_Registro")),
        data_fim=_to_date(row.get("Data_Encerramento")),
        status=str(row.get("Status_Requerimento") or "").strip() or "Em análise",
        listada=False,
        fonte="cvm_real",
    )


def fetch_ofertas_rv_cvm(
    *,
    apenas_em_distribuicao: bool = True,
    forcar_download: bool = False,
    limit: int = 50,
) -> list[OfertaRV]:
    """Busca ofertas RV (IPO, Follow-on, BDR) do mesmo dataset CVM Resolução 160.

    Reutiliza o cache do dataset principal. Classificação IPO×Follow-on e
    resolução de ticker ficam para o enriquecimento BRAPI no endpoint — a
    R160 não publica ticker.
    """
    try:
        if forcar_download:
            CACHE_PATH.unlink(missing_ok=True)
        zip_path = _garantir_zip()
        df = _ler_csv_resolucao_160(zip_path)

        # D22-polish.10: aceita MISTA (tem componente primária) junto com PRIMARIA.
        # Secundária pura (cash-out de acionistas sem capital novo) fica fora — não
        # é oferta primária no sentido econômico que o produto cobre.
        df = df[df["Tipo_Oferta"].str.upper().isin(["PRIMARIA", "MISTA"])]
        df = df[df["Valor_Mobiliario"].isin(ESCOPO_VALOR_MOBILIARIO_RV)]
        df = df.sort_values("Data_Registro", ascending=False, na_position="last")

        ofertas: list[OfertaRV] = []
        for _, row in df.iterrows():
            of = _row_to_oferta_rv(row)
            if of is None:
                continue
            if apenas_em_distribuicao and of.status not in STATUS_RV_EM_DISTRIBUICAO:
                continue
            ofertas.append(of)
            if len(ofertas) >= limit:
                break

        logger.info("CVM RV: %d ofertas", len(ofertas))
        return ofertas
    except (httpx.HTTPError, httpx.TimeoutException, CVMConnectorError, zipfile.BadZipFile) as exc:
        logger.warning("CVM RV: falhou (%s); retornando lista vazia", exc)
        return []
    except (KeyError, ValueError) as exc:
        logger.warning("CVM RV: parse falhou (%s)", exc)
        return []
