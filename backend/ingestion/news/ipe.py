"""Conector CVM IPE — Informações Periódicas e Eventuais.

Fonte regulatória de Fatos Relevantes / Comunicados ao Mercado / Avisos aos
Acionistas das companhias abertas. **É a fonte oficial** desses eventos e
deve ser priorizada sobre RSS de portais de notícias.

Endpoint público (sem auth):
  https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/IPE/DADOS/ipe_cia_aberta_<ANO>.zip

ZIP contém 1 CSV (`ipe_cia_aberta_<ANO>.csv`) em latin-1 com delimitador `;`.
A CVM trocou de `.csv` direto para `.zip` em ~2026 (descoberto no spike D22a
e fechado em D22-polish.1); a versão antiga retornava 404 silenciosamente,
deixando o `news_collector` sem dados IPE.

Colunas relevantes:
- Nome_Companhia, CNPJ_Companhia
- Categoria (ex.: "Fato Relevante", "Comunicado ao Mercado", "Aviso aos Acionistas")
- Assunto (texto livre — usado como título da notícia)
- Data_Referencia, Data_Entrega
- Link_Download (PDF do documento no site da CVM)

Cache em disco TTL 6h (IPE atualiza várias vezes ao dia, mas baixar o CSV
inteiro do ano a cada request é desperdício).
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

from backend.core.models import Noticia

logger = logging.getLogger(__name__)

IPE_URL_TEMPLATE = (
    "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/IPE/DADOS/ipe_cia_aberta_{ano}.zip"
)

CACHE_DIR = Path("backend/data/cache")
TTL_HORAS = 6

# Categorias IPE que viram notícia relevante para o produto.
# Excluímos rotina (DFP/ITR, Formulário Cadastral, etc.) — esses não são
# "notícia" no sentido editorial, são compliance periódico.
CATEGORIAS_NOTICIA = {
    "Fato Relevante",
    "Comunicado ao Mercado",
    "Aviso aos Acionistas",
    "Aviso aos Debenturistas",
}

FONTE = "CVM IPE"


class IPEConnectorError(RuntimeError):
    pass


# ============================================================
# Download + cache
# ============================================================

def _cache_path(ano: int) -> Path:
    return CACHE_DIR / f"ipe_cia_aberta_{ano}.csv"


def _cache_valido(path: Path, ttl_horas: int = TTL_HORAS) -> bool:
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
def _baixar_csv(ano: int, destino: Path, timeout: float = 60.0) -> Path:
    """Baixa o ZIP da CVM e extrai o CSV interno para `destino`.

    A CVM passou a empacotar o IPE em ZIP em ~2026. O ZIP carrega 1 CSV
    com nome `ipe_cia_aberta_<ANO>.csv`. Cacheamos o CSV extraído (não o
    ZIP) para manter o resto do código compatível.
    """
    url = IPE_URL_TEMPLATE.format(ano=ano)
    destino.parent.mkdir(parents=True, exist_ok=True)
    logger.info("Baixando IPE %s (zip) para extrair em %s", ano, destino)
    with httpx.Client(timeout=timeout, follow_redirects=True) as c:
        r = c.get(url)
        r.raise_for_status()
        blob = r.content
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        # Pega o primeiro .csv interno (a CVM nomeia como `ipe_cia_aberta_<ANO>.csv`,
        # mas robustecemos contra mudança de nome — basta achar 1 CSV).
        csvs = [n for n in z.namelist() if n.lower().endswith(".csv")]
        if not csvs:
            raise IPEConnectorError(f"ZIP IPE {ano} sem CSV interno: {z.namelist()!r}")
        with z.open(csvs[0]) as src, open(destino, "wb") as dst:
            dst.write(src.read())
    logger.info("IPE %s extraído: %s bytes", ano, destino.stat().st_size)
    return destino


def _garantir_csv(ano: int) -> Path:
    path = _cache_path(ano)
    if _cache_valido(path):
        return path
    return _baixar_csv(ano, path)


# ============================================================
# Parsing
# ============================================================

def _parse_data(s: object) -> datetime | None:
    if s is None or pd.isna(s) or str(s).strip() == "":
        return None
    s_str = str(s).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y"):
        try:
            return datetime.strptime(s_str, fmt)
        except ValueError:
            continue
    return None


def _formatar_titulo(nome: str, categoria: str, assunto: str) -> str:
    """Título no formato: '[CATEGORIA] EMPRESA — ASSUNTO'."""
    assunto = (assunto or "").strip() or "(sem assunto)"
    return f"[{categoria}] {nome.strip()} — {assunto}"


def _ler_csv(path: Path) -> pd.DataFrame:
    # Encoding do IPE varia: latin-1 cobre os dois casos (UTF-8 puro também
    # decodifica como latin-1 sem erro porque é ASCII-extendido).
    return pd.read_csv(path, sep=";", encoding="latin-1", dtype=str, low_memory=False)


# ============================================================
# API pública
# ============================================================

def fetch_ipe(
    *,
    ano: int | None = None,
    desde: date | None = None,
    limit: int = 200,
) -> list[Noticia]:
    """Devolve documentos IPE relevantes como `Noticia`.

    Args:
        ano: ano da safra. Default = ano corrente.
        desde: filtra docs entregues a partir dessa data. Default = últimos 30 dias.
        limit: máximo de itens devolvidos (após ordenação por data desc).
    """
    if ano is None:
        ano = date.today().year
    if desde is None:
        desde = date.today() - timedelta(days=30)

    try:
        path = _garantir_csv(ano)
    except httpx.HTTPError as exc:
        logger.warning("IPE %s indisponível: %s", ano, exc)
        return []

    try:
        df = _ler_csv(path)
    except Exception as exc:  # noqa: BLE001
        logger.warning("IPE %s parse falhou: %s", ano, exc)
        return []

    if df.empty or "Categoria" not in df.columns:
        return []

    df = df[df["Categoria"].isin(CATEGORIAS_NOTICIA)].copy()
    if df.empty:
        return []

    df["_pub"] = df["Data_Entrega"].map(_parse_data)
    df = df.dropna(subset=["_pub"])
    df = df[df["_pub"].map(lambda d: d.date() >= desde)]
    df = df.sort_values("_pub", ascending=False).head(limit)

    noticias: list[Noticia] = []
    for _, row in df.iterrows():
        nome = str(row.get("Nome_Companhia") or "").strip()
        categoria = str(row.get("Categoria") or "").strip()
        assunto = str(row.get("Assunto") or "").strip()
        url = str(row.get("Link_Download") or "").strip()
        if not nome:
            continue
        noticias.append(
            Noticia(
                titulo=_formatar_titulo(nome, categoria, assunto),
                fonte=FONTE,
                publicada_em=row["_pub"],
                url=url,
                resumo=assunto[:500],
                # `emissores_match` fica para o collector preencher via
                # detector compartilhado — IPE traz CNPJ, não nome canônico.
                emissores_match=[],
            )
        )
    return noticias
