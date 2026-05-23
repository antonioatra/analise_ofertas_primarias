"""Conector BrasilAPI — resolução de CNPJ → CNAE → setor (D22-polish.9).

Fonte: https://brasilapi.com.br/api/cnpj/v1/{cnpj} (pública, sem auth).
Devolve cadastro Receita Federal estruturado: razão social, CNAE fiscal
(primário) com descrição, CNAEs secundários, natureza jurídica, endereço.

Para o produto: CNAE primário → setor amplo via tabela curada `CNAE_SETOR`.
Permite enriquecer `OfertaCVM` com `setor` (energia / imobiliário / agro /
financeiro / etc.), que o R160 não publica estruturado.

Cache em disco TTL 30 dias (CNAE muda muito raramente — eventos de M&A,
reclassificação setorial, ~1x/ano). JSON por CNPJ em
`backend/data/cache/cnpj/<14digitos>.json`.

Resiliência: 400/404 (CNPJ inválido) → retorna None silenciosamente; 429
(rate-limit) → também retorna None (caller marca campo como `None`,
oferta sai sem setor mas não quebra).
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta
from pathlib import Path

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

logger = logging.getLogger(__name__)

BRASILAPI_URL = "https://brasilapi.com.br/api/cnpj/v1/{cnpj}"
CACHE_DIR = Path("backend/data/cache/cnpj")
TTL_DIAS = 30
TTL_DIAS_MISS = 1  # cache negativo curto (rate-limit ou CNPJ não existe)
_MISS_MARKER = "__miss__"  # marca interna num JSON pra distinguir miss de hit
_CNPJ_RE = re.compile(r"\D")


# ============================================================
# Tabela CNAE 2.0 → Setor (Divisões — 2 primeiros dígitos do CNAE)
# ============================================================
#
# Cobre os emissores típicos de oferta primária no Brasil (debêntures,
# CRI, CRA, FII): infra, energia, imobiliário, agro, securitizadoras,
# varejo, mineração. Outras divisões caem em "Outros" — UI mostra rótulo
# bruto ("Atividade 47" etc.) e o usuário pode reclassificar manualmente.
#
# Fonte oficial: https://cnae.ibge.gov.br/ (CNAE 2.3, seções A–U).
CNAE_SETOR: dict[int, str] = {
    # A — Agropecuária
    1: "Agronegócio", 2: "Agronegócio", 3: "Agronegócio",
    # B — Indústrias extrativas
    5: "Mineração", 6: "Energia", 7: "Mineração", 8: "Mineração", 9: "Mineração",
    # C — Indústrias de transformação
    10: "Alimentos", 11: "Alimentos", 12: "Indústria",
    13: "Indústria", 14: "Indústria", 15: "Indústria", 16: "Indústria",
    17: "Indústria", 18: "Indústria", 19: "Energia", 20: "Indústria",
    21: "Saúde", 22: "Indústria", 23: "Indústria", 24: "Indústria",
    25: "Indústria", 26: "Indústria", 27: "Indústria", 28: "Indústria",
    29: "Indústria", 30: "Indústria", 31: "Indústria", 32: "Indústria", 33: "Indústria",
    # D — Eletricidade e gás
    35: "Energia",
    # E — Saneamento
    36: "Saneamento", 37: "Saneamento", 38: "Saneamento", 39: "Saneamento",
    # F — Construção
    41: "Imobiliário", 42: "Infraestrutura", 43: "Construção",
    # G — Comércio
    45: "Varejo", 46: "Comércio", 47: "Varejo",
    # H — Transporte / Logística
    49: "Logística", 50: "Logística", 51: "Logística",
    52: "Logística", 53: "Logística",
    # I — Hospedagem / Alimentação
    55: "Hotelaria", 56: "Alimentação",
    # J — Informação e comunicação
    58: "Tecnologia", 59: "Mídia", 60: "Mídia",
    61: "Telecom", 62: "Tecnologia", 63: "Tecnologia",
    # K — Financeiro
    64: "Financeiro", 65: "Financeiro", 66: "Financeiro",
    # L — Imobiliário
    68: "Imobiliário",
    # M — Profissionais técnicos
    69: "Serviços", 70: "Serviços", 71: "Serviços",
    72: "Serviços", 73: "Serviços", 74: "Serviços", 75: "Serviços",
    # N — Serviços administrativos
    77: "Locação", 78: "Serviços", 79: "Serviços",
    80: "Serviços", 81: "Serviços", 82: "Serviços",
    # P — Educação
    85: "Educação",
    # Q — Saúde
    86: "Saúde", 87: "Saúde", 88: "Saúde",
    # R — Arte / Lazer
    90: "Lazer", 91: "Lazer", 92: "Lazer", 93: "Lazer",
}


def _normalizar_cnpj(cnpj: str) -> str:
    return _CNPJ_RE.sub("", cnpj or "")


def _cache_path(cnpj_norm: str) -> Path:
    return CACHE_DIR / f"{cnpj_norm}.json"


def _cache_valido(path: Path, ttl_dias: int = TTL_DIAS) -> bool:
    if not path.exists():
        return False
    idade = datetime.now() - datetime.fromtimestamp(path.stat().st_mtime)
    return idade < timedelta(days=ttl_dias)


def setor_de_cnae(cnae_fiscal: int | None) -> str | None:
    """CNAE 7 dígitos (ex.: 3514000 = Distrib. de energia elétrica) → setor.

    Divisão são os 2 primeiros dígitos. CNAEs fora da tabela retornam None
    (UI mostra fallback ou esconde).
    """
    if cnae_fiscal is None:
        return None
    try:
        cnae_int = int(cnae_fiscal)
    except (TypeError, ValueError):
        return None
    if cnae_int <= 0:
        return None
    # CNAE pode vir como 7 dígitos (3514000) ou 7 sem zero (35140) — pega
    # divisão = floor(cnae / 10^(n-2)) para qualquer largura.
    divisao = int(str(cnae_int).zfill(7)[:2])
    return CNAE_SETOR.get(divisao)


@retry(
    retry=retry_if_exception_type((httpx.HTTPError, httpx.TimeoutException)),
    stop=stop_after_attempt(2),
    wait=wait_exponential(multiplier=1, min=1, max=4),
    reraise=True,
)
def _fetch_brasilapi(cnpj_norm: str, timeout: float = 15.0) -> dict | None:
    url = BRASILAPI_URL.format(cnpj=cnpj_norm)
    with httpx.Client(timeout=timeout) as c:
        r = c.get(url)
    if r.status_code == 200:
        return r.json()
    if r.status_code in (400, 404):
        # CNPJ inválido / não encontrado — silencia.
        return None
    if r.status_code == 429:
        logger.warning("BrasilAPI rate-limit em %s", cnpj_norm)
        return None
    logger.warning("BrasilAPI status %s para %s", r.status_code, cnpj_norm)
    return None


def fetch_cadastro_cnpj(cnpj: str, *, forcar_download: bool = False) -> dict | None:
    """Cadastro BrasilAPI com cache JSON em disco.

    Cache positivo: TTL 30 dias (CNAE muda raramente).
    Cache negativo: TTL 1 dia (D22-polish.13 — antes não cacheava miss e cada
    CNPJ que voltou 404/429 batia API toda vez, transformando a 2ª chamada
    em ~7s mesmo "com cache").

    Retorna `None` para CNPJ vazio/inválido/sem cadastro/rate-limit. Caller
    deve tratar `None` como ausência de informação, não erro.
    """
    cnpj_norm = _normalizar_cnpj(cnpj)
    if len(cnpj_norm) != 14:
        return None
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = _cache_path(cnpj_norm)
    # Cache positivo (TTL longo)
    if not forcar_download and _cache_valido(path):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get(_MISS_MARKER):
                # Cache negativo válido — pula API
                return None
            return data
        except (OSError, json.JSONDecodeError):
            pass
    # Cache negativo — só vale se for recente (TTL_DIAS_MISS)
    if not forcar_download and _cache_valido(path, ttl_dias=TTL_DIAS_MISS):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get(_MISS_MARKER):
                return None
        except (OSError, json.JSONDecodeError):
            pass
    try:
        data = _fetch_brasilapi(cnpj_norm)
    except Exception as exc:  # noqa: BLE001 — degradação consciente
        data = None
        logger.warning("fetch_cadastro_cnpj %s falhou: %s", cnpj_norm, exc)
    if data is None:
        # Grava cache negativo com TTL curto
        try:
            path.write_text(json.dumps({_MISS_MARKER: True}), encoding="utf-8")
        except OSError:
            pass
        return None
    try:
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except OSError as exc:
        logger.debug("Falha ao gravar cache %s: %s", path, exc)
    return data


def fetch_setor(cnpj: str) -> tuple[str | None, str | None]:
    """Atalho: (setor_amplo, descricao_cnae) para um CNPJ.

    `setor_amplo` é o rótulo da tabela `CNAE_SETOR` (curada para o
    universo de emissores brasileiros). `descricao_cnae` é o texto cru
    da Receita (mais granular, útil pra tooltip).
    """
    cad = fetch_cadastro_cnpj(cnpj)
    if cad is None:
        return None, None
    cnae = cad.get("cnae_fiscal")
    desc = cad.get("cnae_fiscal_descricao") or None
    return setor_de_cnae(cnae), desc
