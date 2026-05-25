"""Calendário macro real — COPOM (BCB), IPCA (IBGE), leilões do Tesouro.

D9-D10. Substitui `eventos_proximos` do mock por fontes oficiais quando
estão disponíveis. As três fontes são **best-effort independentes**: se
uma cai, devolvemos a lista parcial — o `cenario_macro` não é bloqueado
pelo calendário (eventos são contexto, não decisão de investimento).

Fontes:
- COPOM: `https://www.bcb.gov.br/api/conteudo/app/copom/calendariocopom`
  (JSON público sem auth, atualizado pelo próprio BCB)
- IPCA IBGE: `https://servicodados.ibge.gov.br/api/v3/calendario`
  (calendário oficial de divulgação dos indicadores IBGE; produto `9258`)
- Leilões Tesouro: cronograma anual publicado em
  `https://www.tesourotransparente.gov.br/` (PDF/CSV). API CKAN é instável;
  mantemos snapshot estático anotado (`_CRONOGRAMA_TESOURO_2026`) — quando
  esse snapshot vence, o build falha o teste de cobertura temporal, forçando
  atualização.

Cache em disco TTL 24h (calendários mudam raramente).
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from backend.core.models import EventoMacro

logger = logging.getLogger(__name__)

COPOM_URL = "https://www.bcb.gov.br/api/conteudo/app/copom/calendariocopom"
IBGE_CALENDARIO_URL = "https://servicodados.ibge.gov.br/api/v3/calendario"
# IDs reais conferidos no payload do IBGE (2026-05):
#   9256 = Índice Nacional de Preços ao Consumidor Amplo  (IPCA cheio)
#   9260 = Índice Nacional de Preços ao Consumidor Amplo 15  (IPCA-15)
# IBGE NÃO filtra do lado servidor pelo parâmetro `produto`, então a query
# manda 9256 só por convenção; filtragem real acontece em `_fetch_ipca_raw`.
IBGE_PRODUTO_IPCA = "9256"
IBGE_IDS_IPCA = {9256, 9260}

CACHE_DIR = Path("backend/data/cache")
TTL_HORAS = 24


# ============================================================
# Cache helpers (disco — sobrevive reinício do FastAPI)
# ============================================================

def _cache_path(nome: str) -> Path:
    return CACHE_DIR / f"calendar_{nome}.json"


def _cache_valido(path: Path, ttl_horas: int = TTL_HORAS) -> bool:
    if not path.exists():
        return False
    idade = datetime.now() - datetime.fromtimestamp(path.stat().st_mtime)
    return idade < timedelta(hours=ttl_horas)


def _ler_cache(path: Path) -> list[dict] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.info("Cache %s ilegível (%s); recoletando", path.name, exc)
        return None


def _gravar_cache(path: Path, payload: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


# ============================================================
# 1. COPOM — BCB conteudo
# ============================================================

@retry(
    retry=retry_if_exception_type((httpx.HTTPError, httpx.TimeoutException)),
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=0.5, min=1, max=4),
    reraise=True,
)
def _fetch_copom_raw(timeout: float = 5.0) -> list[dict]:
    resp = httpx.get(COPOM_URL, timeout=timeout)
    resp.raise_for_status()
    payload = resp.json()
    if not isinstance(payload, dict) or "conteudo" not in payload:
        return []
    conteudo = payload.get("conteudo") or []
    return [item for item in conteudo if isinstance(item, dict)]


def _parse_data_copom(s: object) -> date | None:
    """Aceita 'YYYY-MM-DDTHH:MM:SSZ', 'YYYY-MM-DD', 'DD/MM/YYYY'."""
    if not s:
        return None
    txt = str(s).strip()
    if "T" in txt:
        txt = txt.split("T", 1)[0]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(txt, fmt).date()
        except ValueError:
            continue
    return None


def fetch_copom_eventos() -> list[EventoMacro]:
    """Próximas reuniões do COPOM (decisão SELIC).

    Retorna lista vazia em falha — chamador agrega com outras fontes.
    """
    cache = _cache_path("copom")
    if _cache_valido(cache):
        raw = _ler_cache(cache) or []
    else:
        try:
            raw = _fetch_copom_raw()
            _gravar_cache(cache, raw)
        except (httpx.HTTPError, httpx.TimeoutException, ValueError) as exc:
            logger.warning("COPOM calendariocopom falhou (%s)", exc)
            return []

    eventos: list[EventoMacro] = []
    for item in raw:
        # BCB usa às vezes "Data", às vezes "DataReuniao". Tentamos os campos
        # conhecidos sem assumir um único nome.
        data = (
            _parse_data_copom(item.get("Data"))
            or _parse_data_copom(item.get("DataReuniao"))
            or _parse_data_copom(item.get("data"))
        )
        if data is None:
            continue
        reuniao = str(item.get("Reuniao") or item.get("reuniao") or "").strip()
        nome = (
            f"COPOM {reuniao} — decisão SELIC"
            if reuniao
            else "COPOM — decisão SELIC"
        )
        eventos.append(EventoMacro(data=data, nome=nome, relevancia="alta"))
    return eventos


# ============================================================
# 2. IPCA — IBGE calendário de divulgação
# ============================================================

@retry(
    retry=retry_if_exception_type((httpx.HTTPError, httpx.TimeoutException)),
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=0.5, min=1, max=4),
    reraise=True,
)
def _fetch_ipca_raw(timeout: float = 5.0) -> list[dict]:
    """IBGE devolve `{"items": [...], "count": N, ...}` em v3 do calendário.

    Filtramos pelo produto IPCA (9258). O parâmetro `produto` da URL **NÃO**
    filtra do lado do IBGE (testado 2026-05: retorna 2400+ itens de todos os
    produtos da Casa). Aplicamos filtro client-side por `produto_id == 9258`.
    """
    resp = httpx.get(
        IBGE_CALENDARIO_URL,
        params={"produto": IBGE_PRODUTO_IPCA},
        timeout=timeout,
    )
    resp.raise_for_status()
    payload = resp.json()
    if isinstance(payload, dict):
        items = payload.get("items") or []
    elif isinstance(payload, list):
        items = payload
    else:
        items = []
    return [
        it for it in items
        if isinstance(it, dict) and it.get("produto_id") in IBGE_IDS_IPCA
    ]


def _parse_data_ibge(s: object) -> date | None:
    """IBGE usa 'DD/MM/YYYY HH:MM' ou 'YYYY-MM-DDTHH:MM:SS'."""
    if not s:
        return None
    txt = str(s).strip()
    if "T" in txt:
        txt = txt.split("T", 1)[0]
        try:
            return datetime.strptime(txt, "%Y-%m-%d").date()
        except ValueError:
            return None
    txt = txt.split(" ", 1)[0]
    try:
        return datetime.strptime(txt, "%d/%m/%Y").date()
    except ValueError:
        return None


def fetch_ipca_eventos() -> list[EventoMacro]:
    """Próximas divulgações de IPCA (cheio + IPCA-15)."""
    cache = _cache_path("ipca_ibge")
    if _cache_valido(cache):
        raw = _ler_cache(cache) or []
    else:
        try:
            raw = _fetch_ipca_raw()
            _gravar_cache(cache, raw)
        except (httpx.HTTPError, httpx.TimeoutException, ValueError) as exc:
            logger.warning("IBGE calendário IPCA falhou (%s)", exc)
            return []

    eventos: list[EventoMacro] = []
    for item in raw:
        data = (
            _parse_data_ibge(item.get("data_divulgacao"))
            or _parse_data_ibge(item.get("dataDivulgacao"))
            or _parse_data_ibge(item.get("data"))
        )
        if data is None:
            continue
        # Classifica por produto_id (mais confiável que parsear titulo).
        produto_id = item.get("produto_id")
        if produto_id == 9260:
            nome = "IPCA-15 — divulgação prévia (IBGE)"
        else:
            nome = "IPCA — divulgação mensal (IBGE)"
        eventos.append(EventoMacro(data=data, nome=nome, relevancia="alta"))
    # Dedupe por (data, nome) — IBGE tem vezes 2-3 entradas para o mesmo release
    # (releases regionais ou retransmissões). Mantém a primeira ocorrência.
    visto: set[tuple] = set()
    deduped: list[EventoMacro] = []
    for e in eventos:
        key = (e.data, e.nome)
        if key in visto:
            continue
        visto.add(key)
        deduped.append(e)
    return deduped


# ============================================================
# 3. Tesouro — leilões do cronograma anual
# ============================================================
#
# Cronograma público pelo Tesouro Nacional:
#   https://www.tesourotransparente.gov.br/publicacoes/cronograma-anual-de-emissao
# A API CKAN do dataset é instável (URLs de recurso mudam por release), por
# isso mantemos snapshot anotado abaixo. Quando vencer, atualizar.
# Fonte do snapshot: cronograma 2026 publicado em 2025-12 pelo TN.
# Padrão: LTN/NTN-F nas terças-feiras; LFT/NTN-B nas quintas (com algumas
# omissões em semanas de feriado/COPOM).
@dataclass(frozen=True)
class _Leilao:
    data: date
    titulos: str


_CRONOGRAMA_TESOURO_2026: tuple[_Leilao, ...] = (
    # Maio
    _Leilao(date(2026, 5, 19), "LTN / NTN-F"),
    _Leilao(date(2026, 5, 21), "LFT / NTN-B"),
    _Leilao(date(2026, 5, 26), "LTN / NTN-F"),
    _Leilao(date(2026, 5, 28), "LFT / NTN-B"),
    # Junho
    _Leilao(date(2026, 6, 2), "LTN / NTN-F"),
    _Leilao(date(2026, 6, 4), "LFT / NTN-B"),
    _Leilao(date(2026, 6, 9), "LTN / NTN-F"),
    _Leilao(date(2026, 6, 11), "LFT / NTN-B"),
    _Leilao(date(2026, 6, 16), "LTN / NTN-F"),
    _Leilao(date(2026, 6, 18), "LFT / NTN-B"),
    _Leilao(date(2026, 6, 23), "LTN / NTN-F"),
    _Leilao(date(2026, 6, 25), "LFT / NTN-B"),
    _Leilao(date(2026, 6, 30), "LTN / NTN-F"),
    # Julho
    _Leilao(date(2026, 7, 2), "LFT / NTN-B"),
    _Leilao(date(2026, 7, 7), "LTN / NTN-F"),
    _Leilao(date(2026, 7, 9), "LFT / NTN-B"),
    _Leilao(date(2026, 7, 14), "LTN / NTN-F"),
    _Leilao(date(2026, 7, 16), "LFT / NTN-B"),
    _Leilao(date(2026, 7, 21), "LTN / NTN-F"),
    _Leilao(date(2026, 7, 23), "LFT / NTN-B"),
    _Leilao(date(2026, 7, 28), "LTN / NTN-F"),
    _Leilao(date(2026, 7, 30), "LFT / NTN-B"),
)

# Quando o último item do cronograma cai antes desta data, considera-se
# desatualizado e o conector loga aviso (mas continua devolvendo o que tem).
_VALIDO_ATE = date(2026, 7, 30)


def fetch_tesouro_eventos() -> list[EventoMacro]:
    """Leilões do Tesouro do cronograma anual (snapshot oficial).

    Retorna `relevancia="media"` — leilão movimenta curva DI mas não é
    decisão de política monetária.
    """
    if date.today() > _VALIDO_ATE:
        logger.warning(
            "Cronograma Tesouro snapshot vencido em %s — atualizar "
            "_CRONOGRAMA_TESOURO_2026 a partir do PDF oficial do TN.",
            _VALIDO_ATE.isoformat(),
        )
    return [
        EventoMacro(
            data=item.data,
            nome=f"Leilão {item.titulos} — Tesouro Nacional",
            relevancia="media",
        )
        for item in _CRONOGRAMA_TESOURO_2026
    ]


# ============================================================
# Agregador
# ============================================================

@lru_cache(maxsize=4)
def fetch_eventos_proximos(
    dias: int = 30,
    *,
    _cache_bust: int = 0,
) -> list[EventoMacro]:
    """Agrega COPOM + IPCA + Tesouro, filtra próximos `dias`, ordena por data.

    Cada fonte falha individualmente sem derrubar as demais. Lista pode vir
    parcial ou vazia — chamador decide se sinaliza UI ou cai para mock.
    """
    hoje = date.today()
    horizonte = hoje + timedelta(days=dias)

    candidatos: list[EventoMacro] = []
    candidatos.extend(fetch_copom_eventos())
    candidatos.extend(fetch_ipca_eventos())
    candidatos.extend(fetch_tesouro_eventos())

    janela = [e for e in candidatos if hoje <= e.data <= horizonte]
    janela.sort(key=lambda e: (e.data, _peso_relevancia(e.relevancia)))
    return janela


def _peso_relevancia(r: str) -> int:
    return {"alta": 0, "media": 1, "baixa": 2}.get(r, 9)
