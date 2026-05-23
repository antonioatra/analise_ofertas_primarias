"""Conector CVM — Informe Mensal Estruturado de FII.

Fonte regulatória oficial de PL, VP da cota, taxa de administração mensal e
DY mensal para todos os FIIs ativos. Atualizado mensalmente conforme cada
fundo entrega à CVM via FundosNET.

Endpoint público (sem auth):
  https://dados.cvm.gov.br/dados/FII/DOC/INF_MENSAL/DADOS/inf_mensal_fii_<ANO>.zip

ZIP contém 3 CSVs:
- `inf_mensal_fii_geral_YYYY.csv`     — cadastro (nome, ISIN, segmento, administrador, mandato).
- `inf_mensal_fii_complemento_YYYY.csv` — financeiro (PL, VP cota, taxa adm mensal, DY mensal).
- `inf_mensal_fii_ativo_passivo_YYYY.csv` — composição da carteira.

Para enriquecer `EmissaoFII` precisamos só de `complemento` + `geral` (segmento
e administrador). Indexa por `CNPJ_Fundo_Classe` para casar com `cnpj_emissor`
do R160.

Decisão de design: cache TTL de 7 dias. O informe é mensal por natureza; baixar
diariamente é desperdício. Em modo demo offline, falha silenciosa: o mapper
respeita campos ausentes e o scoring degrada via `confianca: baixa`.
"""
from __future__ import annotations

import logging
import zipfile
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path

import httpx
import pandas as pd
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

logger = logging.getLogger(__name__)

URL_TEMPLATE = (
    "https://dados.cvm.gov.br/dados/FII/DOC/INF_MENSAL/DADOS/inf_mensal_fii_{ano}.zip"
)

CACHE_DIR = Path("backend/data/cache")
TTL_DIAS = 7


class CVMFIIConnectorError(RuntimeError):
    pass


def _cache_path(ano: int) -> Path:
    return CACHE_DIR / f"inf_mensal_fii_{ano}.zip"


def _cache_valido(path: Path, ttl_dias: int = TTL_DIAS) -> bool:
    if not path.exists():
        return False
    idade = datetime.now() - datetime.fromtimestamp(path.stat().st_mtime)
    return idade < timedelta(days=ttl_dias)


@retry(
    retry=retry_if_exception_type((httpx.HTTPError, httpx.TimeoutException)),
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=10),
    reraise=True,
)
def _baixar_zip(ano: int, destino: Path, timeout: float = 60.0) -> Path:
    url = URL_TEMPLATE.format(ano=ano)
    destino.parent.mkdir(parents=True, exist_ok=True)
    logger.info("Baixando informe mensal FII (%d) para %s", ano, destino)
    with httpx.stream("GET", url, timeout=timeout, follow_redirects=True) as r:
        r.raise_for_status()
        with open(destino, "wb") as f:
            for chunk in r.iter_bytes(chunk_size=64 * 1024):
                f.write(chunk)
    return destino


def _garantir_zip(ano: int) -> Path:
    path = _cache_path(ano)
    if _cache_valido(path):
        return path
    return _baixar_zip(ano, path)


class InfoMensalFII:
    """Snapshot do último mês disponível para um CNPJ de FII.

    Indexa por `CNPJ_Fundo_Classe` (forma "00.000.000/0000-00", igual ao
    `cnpj_emissor` do R160). Trazemos só os campos que alimentam o scoring
    (volume_fii_24m vem do R160; aqui é taxa adm e VP da cota).
    """

    def __init__(self, dados: dict[str, dict]) -> None:
        self._dados = dados

    def get(self, cnpj: str) -> dict | None:
        if not cnpj:
            return None
        return self._dados.get(cnpj)

    def __contains__(self, cnpj: str) -> bool:
        return cnpj in self._dados

    def __len__(self) -> int:
        return len(self._dados)

    def taxas_adm_anuais(self) -> list[float]:
        """Distribuição de taxas de adm anuais (%a.a.) — input do scoring."""
        out: list[float] = []
        for d in self._dados.values():
            ta = d.get("taxa_adm_anual_pct")
            if ta is not None and 0 < ta < 10:  # filtra outliers/erros de schema
                out.append(ta)
        return out


# ============================================================
# Decomposição da carteira — D22-polish.8
# ============================================================

# Colunas do CSV `inf_mensal_fii_ativo_passivo_<ANO>` agrupadas por categoria.
# `Direitos_Bens_Imoveis` já é total agregado dos imóveis (Terrenos +
# Imoveis_* já são subcategorias dele) — não somar de novo.
_COLS_TIJOLO = ("Direitos_Bens_Imoveis", "Outros_Direitos_Reais")
_COLS_PAPEL = (
    "CRI", "CRI_CRA", "Letras_Hipotecarias", "LCI", "LCI_LCA", "LIG",
    "Debentures", "Notas_Promissorias", "CEPAC",
)
_COLS_FOF = ("FII", "FIP", "FDIC", "Fundo_Acoes", "Outras_Cotas_FI")
_COLS_CAIXA = (
    "Disponibilidades", "Titulos_Publicos", "Titulos_Privados", "Fundos_Renda_Fixa",
)


def _soma_colunas(row, cols: tuple[str, ...]) -> float:
    total = 0.0
    for c in cols:
        v = row.get(c)
        if pd.notna(v):
            try:
                total += float(v)
            except (TypeError, ValueError):
                pass
    return total


def _fracoes_carteira(row) -> dict | None:
    """Calcula % tijolo/papel/FoF/caixa sobre Total_Investido + segmento_inferido.

    Retorna `None` se Total_Investido faltar/for zero (FII sem patrimônio
    publicado, raro mas acontece em meses de boot do fundo).
    """
    total = row.get("Total_Investido")
    if not pd.notna(total):
        return None
    try:
        total_f = float(total)
    except (TypeError, ValueError):
        return None
    if total_f <= 0:
        return None

    tijolo = _soma_colunas(row, _COLS_TIJOLO) / total_f
    papel = _soma_colunas(row, _COLS_PAPEL) / total_f
    fof = _soma_colunas(row, _COLS_FOF) / total_f
    caixa = _soma_colunas(row, _COLS_CAIXA) / total_f

    # Inferência simples de segmento (regra D22-polish.8 §9).
    if tijolo >= 0.60:
        seg = "Tijolo"
    elif papel >= 0.60:
        seg = "Recebíveis"
    elif fof >= 0.40:
        seg = "Fundo de Fundos"
    else:
        seg = "Híbrido"

    return {
        "pct_tijolo": round(tijolo, 4),
        "pct_papel": round(papel, 4),
        "pct_fof": round(fof, 4),
        "pct_caixa": round(caixa, 4),
        "segmento_inferido": seg,
    }


def _processar_csvs(zip_path: Path) -> InfoMensalFII:
    """Lê os 3 CSVs (complemento + geral + ativo_passivo) e devolve dict por CNPJ.

    `taxa_adm_anual_pct` é derivada como `Taxa_Administracao_Pagar / PL * 12 * 100`
    porque o campo `Percentual_Despesas_Taxa_Administracao` do complemento aparenta
    ser fração-de-despesas (mediana 0,005% a.a.) em vez de taxa contratual. A
    proxy via ativo_passivo bate empiricamente com a faixa típica de FII real
    (p25=0,17%, p50=0,60%, p75=1,21%). Documentado como aproximação no payload.
    """
    with zipfile.ZipFile(zip_path) as z:
        nomes = z.namelist()
        nome_comp = next((n for n in nomes if "complemento" in n), None)
        nome_geral = next((n for n in nomes if "geral" in n), None)
        nome_ap = next((n for n in nomes if "ativo_passivo" in n), None)
        if not nome_comp or not nome_geral or not nome_ap:
            raise CVMFIIConnectorError(
                f"ZIP do informe mensal não contém complemento/geral/ativo_passivo. Conteúdo: {nomes}"
            )
        with z.open(nome_comp) as f:
            df_comp = pd.read_csv(f, sep=";", encoding="latin-1", low_memory=False)
        with z.open(nome_geral) as f:
            df_geral = pd.read_csv(f, sep=";", encoding="latin-1", low_memory=False)
        with z.open(nome_ap) as f:
            df_ap = pd.read_csv(f, sep=";", encoding="latin-1", low_memory=False)

    def _ultimo_por_cnpj(df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        df["Data_Referencia"] = pd.to_datetime(df["Data_Referencia"], errors="coerce")
        df = df.dropna(subset=["Data_Referencia"])
        df = df.sort_values("Data_Referencia", ascending=False)
        return df.drop_duplicates(subset=["CNPJ_Fundo_Classe"], keep="first")

    df_comp_last = _ultimo_por_cnpj(df_comp)
    df_geral_last = _ultimo_por_cnpj(df_geral)
    df_ap_last = _ultimo_por_cnpj(df_ap)

    # Index ativo_passivo por CNPJ. Pega Taxa_Administracao_Pagar (proxy
    # de taxa adm anual) E a decomposição da carteira em fatias agregadas
    # (tijolo / papel / FoF / caixa) — D22-polish.8.
    ap_por_cnpj: dict[str, dict] = {}
    for _, row in df_ap_last.iterrows():
        cnpj = str(row.get("CNPJ_Fundo_Classe") or "").strip()
        if not cnpj:
            continue
        info_ap: dict = {}
        ta_pagar = row.get("Taxa_Administracao_Pagar")
        if pd.notna(ta_pagar):
            info_ap["taxa_adm_pagar"] = float(ta_pagar)
        # Frações da carteira (Total_Investido como denominador).
        frac = _fracoes_carteira(row)
        if frac is not None:
            info_ap.update(frac)
        if info_ap:
            ap_por_cnpj[cnpj] = info_ap

    dados: dict[str, dict] = {}
    for _, row in df_comp_last.iterrows():
        cnpj = str(row.get("CNPJ_Fundo_Classe") or "").strip()
        if not cnpj:
            continue
        vp = row.get("Valor_Patrimonial_Cotas")
        pl = row.get("Patrimonio_Liquido")
        cotas = row.get("Cotas_Emitidas")
        dy_mes = row.get("Percentual_Dividend_Yield_Mes")
        # Taxa de adm anualizada via proxy (Taxa_Administracao_Pagar/PL)*12.
        ta_anual: float | None = None
        ap_info = ap_por_cnpj.get(cnpj, {})
        ta_pagar = ap_info.get("taxa_adm_pagar")
        if pd.notna(pl) and float(pl) > 0 and ta_pagar is not None:
            ta_anual = ta_pagar / float(pl) * 12.0 * 100.0
            # Filtra erros de schema/preenchimento (taxa contratual > 5%a.a. ou negativa).
            if not (0.0 < ta_anual < 5.0):
                ta_anual = None
        dados[cnpj] = {
            "vp_cota": float(vp) if pd.notna(vp) else None,
            "taxa_adm_anual_pct": ta_anual,
            "patrimonio_liquido": float(pl) if pd.notna(pl) else None,
            "cotas_emitidas": float(cotas) if pd.notna(cotas) else None,
            # DY mensal: CSV publica em fração (0.006408 = 0.64% mensal) — multiplica por 100 para % display.
            "dy_mensal_pct": float(dy_mes) * 100.0 if pd.notna(dy_mes) else None,
            "data_referencia": row["Data_Referencia"].date().isoformat(),
            # D22-polish.8 — decomposição agregada da carteira (4 fatias + inferido).
            "pct_tijolo": ap_info.get("pct_tijolo"),
            "pct_papel": ap_info.get("pct_papel"),
            "pct_fof": ap_info.get("pct_fof"),
            "pct_caixa": ap_info.get("pct_caixa"),
            "segmento_inferido": ap_info.get("segmento_inferido"),
        }

    for _, row in df_geral_last.iterrows():
        cnpj = str(row.get("CNPJ_Fundo_Classe") or "").strip()
        if not cnpj or cnpj not in dados:
            continue
        dados[cnpj].update({
            "nome_fundo": str(row.get("Nome_Fundo_Classe") or "").strip() or None,
            "isin": str(row.get("Codigo_ISIN") or "").strip() or None,
            "segmento": str(row.get("Segmento_Atuacao") or "").strip() or None,
            "administrador": str(row.get("Nome_Administrador") or "").strip() or None,
            "mandato": str(row.get("Mandato") or "").strip() or None,
        })

    return InfoMensalFII(dados)


def fetch_informe_mensal_fii(
    *,
    ano: int | None = None,
    forcar_download: bool = False,
) -> InfoMensalFII:
    """Busca informe mensal FII do ano corrente (ou ano específico).

    Em caso de falha (rede caiu, ZIP corrompido, schema mudou), retorna
    `InfoMensalFII({})` — caller decide degradar para `confianca: baixa`.
    """
    ano = ano or datetime.now().year
    try:
        if forcar_download:
            _cache_path(ano).unlink(missing_ok=True)
        zip_path = _garantir_zip(ano)
        return _processar_csvs(zip_path)
    except (httpx.HTTPError, httpx.TimeoutException, zipfile.BadZipFile, CVMFIIConnectorError) as exc:
        logger.warning("Informe mensal FII (%d): %s — devolvendo vazio", ano, exc)
        return InfoMensalFII({})
    except (KeyError, ValueError) as exc:
        logger.warning("Informe mensal FII (%d): parse falhou (%s) — schema mudou?", ano, exc)
        return InfoMensalFII({})
