"""Conector de mercado secundário — debêntures e letras (fonte: ANBIMA público).

Fonte: ANBIMA disponibiliza TXT diário público (sem auth) com taxas
indicativas de papéis no secundário. URL pattern fixo:

    https://www.anbima.com.br/informacoes/merc-sec-debentures/arqs/db<YYMMDD>.txt

Formato:
    - Encoding: latin-1
    - Delimitador: '@'
    - Decimais: ',' (pt-BR)
    - Datas: DD/MM/YYYY
    - Header (linha 3): Código@Nome@Repac./Venc.@Índice/Correção@
        Taxa Compra@Taxa Venda@Taxa Indicativa@Desvio Padrão@
        Intervalo Min@Intervalo Max@PU@Percentual PU Par@Duration@Referência NTN-B

Cobre debêntures + letras + outros papéis listados na ANBIMA.
Cobre o Diferencial 2 (Primário ↔ Secundário) com dados reais.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from backend.core.models import PrecoSecundario

logger = logging.getLogger(__name__)

URL_PATTERN = (
    "https://www.anbima.com.br/informacoes/merc-sec-debentures/arqs/db{yymmdd}.txt"
)

CACHE_DIR = Path("backend/data/cache")
TTL_HORAS = 24

# Tentar até N dias atrás se o dia atual não estiver publicado
MAX_DIAS_BUSCA = 7


class SecundarioConnectorError(RuntimeError):
    pass


# ============================================================
# Download com cache por data
# ============================================================

def _cache_path_para(data_ref: date) -> Path:
    return CACHE_DIR / f"secundario_anbima_{data_ref.isoformat()}.txt"


def _cache_valido(path: Path) -> bool:
    if not path.exists():
        return False
    idade = datetime.now() - datetime.fromtimestamp(path.stat().st_mtime)
    return idade < timedelta(hours=TTL_HORAS)


@retry(
    retry=retry_if_exception_type((httpx.HTTPError, httpx.TimeoutException)),
    stop=stop_after_attempt(2),
    wait=wait_exponential(multiplier=0.5, min=1, max=3),
    reraise=False,
)
def _baixar(data_ref: date, timeout: float = 15.0) -> Path | None:
    """Tenta baixar o arquivo da data. Devolve None se 404 (dia sem publicação)."""
    url = URL_PATTERN.format(yymmdd=data_ref.strftime("%y%m%d"))
    destino = _cache_path_para(data_ref)
    destino.parent.mkdir(parents=True, exist_ok=True)
    r = httpx.get(url, timeout=timeout, follow_redirects=True)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    destino.write_bytes(r.content)
    logger.info("ANBIMA secundário: %s (%d bytes)", data_ref, len(r.content))
    return destino


def _achar_data_disponivel(data_max: date | None = None) -> tuple[date, Path] | None:
    """Encontra o arquivo mais recente disponível (até MAX_DIAS_BUSCA atrás)."""
    base = data_max or date.today()
    for delta in range(MAX_DIAS_BUSCA + 1):
        d = base - timedelta(days=delta)
        cache = _cache_path_para(d)
        if _cache_valido(cache):
            return d, cache
        try:
            path = _baixar(d)
            if path is not None:
                return d, path
        except (httpx.HTTPError, httpx.TimeoutException) as exc:
            logger.warning("Erro baixando %s: %s", d, exc)
            continue
    return None


# ============================================================
# Parsing
# ============================================================

def _parse_decimal(s: str) -> float | None:
    if not s or s.strip() in ("--", "N/D", ""):
        return None
    try:
        return float(s.strip().replace(".", "").replace(",", "."))
    except ValueError:
        return None


def _parse_data(s: str) -> date | None:
    if not s or s.strip() in ("--", ""):
        return None
    try:
        return datetime.strptime(s.strip(), "%d/%m/%Y").date()
    except ValueError:
        return None


def _parse_arquivo(path: Path, data_ref: date) -> list[PrecoSecundario]:
    """Parser do TXT com delimitador `@`."""
    precos: list[PrecoSecundario] = []
    texto = path.read_text(encoding="latin-1")
    linhas = texto.splitlines()

    # As 2 primeiras linhas são cabeçalho/título; pula linhas até achar header
    inicio = 0
    for i, ln in enumerate(linhas[:10]):
        if "Código" in ln or "C\xf3digo" in ln:
            inicio = i + 1
            break

    for ln in linhas[inicio:]:
        ln = ln.strip()
        if not ln or "@" not in ln:
            continue
        partes = ln.split("@")
        if len(partes) < 13:
            continue
        try:
            preco = PrecoSecundario(
                codigo=partes[0].strip(),
                emissor=partes[1].strip(),
                vencimento=_parse_data(partes[2]),
                indexador=partes[3].strip(),
                taxa_compra=_parse_decimal(partes[4]),
                taxa_venda=_parse_decimal(partes[5]),
                taxa_indicativa=_parse_decimal(partes[6]),
                desvio_padrao=_parse_decimal(partes[7]),
                pu=_parse_decimal(partes[10]) if len(partes) > 10 else None,
                duration=_parse_decimal(partes[12]) if len(partes) > 12 else None,
                data_referencia=data_ref,
            )
            if preco.codigo and preco.emissor:
                precos.append(preco)
        except (ValueError, IndexError) as exc:
            logger.debug("Linha ignorada (%s): %r", exc, ln[:80])
            continue
    return precos


# ============================================================
# API pública
# ============================================================

def fetch_secundario(
    *,
    data_max: date | None = None,
    emissor_contains: str | None = None,
    com_taxa_indicativa: bool = False,
    limit: int = 200,
) -> tuple[list[PrecoSecundario], date | None]:
    """Busca preços do secundário ANBIMA.

    Args:
        data_max: data máxima (busca a partir dela retroativamente).
        emissor_contains: filtra por substring no nome do emissor.
        com_taxa_indicativa: apenas papéis com taxa_indicativa não-nula.
        limit: limite de resultados.

    Returns:
        (lista de PrecoSecundario, data de referência efetiva). data_referencia é None
        se nenhum arquivo foi encontrado.
    """
    achado = _achar_data_disponivel(data_max)
    if achado is None:
        logger.warning("ANBIMA secundário: sem arquivo nos últimos %d dias", MAX_DIAS_BUSCA + 1)
        return [], None

    data_ref, path = achado
    precos = _parse_arquivo(path, data_ref)

    if emissor_contains:
        e = emissor_contains.lower()
        precos = [p for p in precos if e in p.emissor.lower()]
    if com_taxa_indicativa:
        precos = [p for p in precos if p.taxa_indicativa is not None]

    return precos[:limit], data_ref
