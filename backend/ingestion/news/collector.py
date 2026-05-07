"""Coletor de notícias RSS — Diferencial 5 (versão sem RAG).

Agrega 3 feeds públicos (G1 Economia, InfoMoney, Brazil Journal), normaliza
em `Noticia` e filtra por emissor via matching de substring no título e resumo.
RAG via pgvector entra em v1.

Por que esses 3:
- G1 Economia: cobertura macro/política ampla (substituiu Valor que fechou RSS).
- InfoMoney: foco em mercado de capitais, alta cadência.
- Brazil Journal: análise de M&A, ECM, DCM (ofertas primárias).
"""
from __future__ import annotations

import logging
import re
from datetime import datetime
from functools import lru_cache
from time import mktime, time
from typing import Iterable

import feedparser

from backend.core.models import Noticia

logger = logging.getLogger(__name__)

FEEDS = {
    "G1 Economia": "https://g1.globo.com/rss/g1/economia/",
    "InfoMoney": "https://www.infomoney.com.br/feed/",
    "Brazil Journal": "https://braziljournal.com/feed/",
}

# Lista de emissores de interesse — sincronizada com EMISSORES do mock_data.
EMISSORES_TRACK = [
    "Eletrobras", "Vale", "Petrobras", "Sabesp", "Klabin", "Ambev",
    "CCR", "Engie", "Taesa", "Eneva", "Equatorial",
    "Multiplan", "JHSF", "Iguatemi", "Cyrela", "BR Properties", "Helbor",
    "Suzano", "JBS", "Marfrig", "Raízen", "BRF", "Cosan",
    "BTG Pactual", "BTG", "XP", "Itaú", "Bradesco", "Inter",
]

# Cache TTL em segundos (5 min — RSS atualiza com frequência média)
TTL_SEGUNDOS = 5 * 60


def _strip_html(texto: str, max_chars: int = 500) -> str:
    """Remove tags HTML simples e trunca."""
    sem_tag = re.sub(r"<[^>]+>", "", texto or "")
    sem_espacos = re.sub(r"\s+", " ", sem_tag).strip()
    if len(sem_espacos) > max_chars:
        return sem_espacos[: max_chars - 1] + "…"
    return sem_espacos


# Palavras genéricas que viram falso positivo se matched como substring
# (ex: "Inter" → "internet"; "Vale" → "vale a pena"). Usamos word boundary.
_PADROES_EMISSOR = {
    e: re.compile(rf"\b{re.escape(e)}\b", re.IGNORECASE) for e in EMISSORES_TRACK
}


def _detectar_emissores(texto: str) -> list[str]:
    """Devolve emissores cujo nome aparece como palavra inteira (case-insensitive).

    Word boundary evita falsos positivos como "Inter" → "internet" ou
    "Vale" → "vale a pena". Mantém aliases como "BTG Pactual" e "BTG"
    (ambos na lista; um match conta um).
    """
    encontrados = [e for e, padrao in _PADROES_EMISSOR.items() if padrao.search(texto)]
    # Dedup quando aliases co-ocorrem (BTG Pactual + BTG → mantém o mais longo)
    if "BTG Pactual" in encontrados and "BTG" in encontrados:
        encontrados.remove("BTG")
    return encontrados


def _parse_entry(entry, fonte: str) -> Noticia | None:
    """Mapeia uma entry do feedparser para `Noticia`."""
    titulo = entry.get("title", "").strip()
    if not titulo:
        return None

    url = entry.get("link", "")

    # publicada_em (RSS pode usar published_parsed, updated_parsed)
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    pub = datetime.fromtimestamp(mktime(parsed)) if parsed else datetime.now()

    resumo = _strip_html(entry.get("summary", "") or entry.get("description", ""))
    texto_busca = f"{titulo} {resumo}"
    emissores = _detectar_emissores(texto_busca)

    return Noticia(
        titulo=titulo,
        fonte=fonte,
        publicada_em=pub,
        url=url,
        resumo=resumo,
        emissores_match=emissores,
    )


# ============================================================
# Cache simples por TTL (sem dependência externa)
# ============================================================

_CACHE: dict[str, tuple[float, list[Noticia]]] = {}


def _cached_or_fetch(url: str, fonte: str) -> list[Noticia]:
    agora = time()
    cached = _CACHE.get(url)
    if cached and (agora - cached[0]) < TTL_SEGUNDOS:
        return cached[1]
    try:
        feed = feedparser.parse(url)
        if feed.get("status", 0) >= 400 or feed.bozo:
            logger.warning(
                "RSS %s falhou (status=%s, bozo=%s)",
                fonte, feed.get("status"), feed.bozo,
            )
            return cached[1] if cached else []
        noticias = [n for entry in feed.entries if (n := _parse_entry(entry, fonte))]
        _CACHE[url] = (agora, noticias)
        return noticias
    except Exception as exc:  # noqa: BLE001
        logger.warning("RSS %s exceção (%s); usando cache antigo se houver", fonte, exc)
        return cached[1] if cached else []


# ============================================================
# API pública
# ============================================================

def fetch_noticias(
    *,
    emissor: str | None = None,
    apenas_com_match: bool = False,
    limit: int = 30,
) -> list[Noticia]:
    """Agrega notícias dos 3 feeds, ordenadas por data desc.

    Args:
        emissor: se dado, filtra notícias que mencionam esse emissor (substring case-ins).
        apenas_com_match: se True, devolve apenas notícias com `emissores_match` não vazio.
        limit: número máximo de notícias na resposta.
    """
    todas: list[Noticia] = []
    for fonte, url in FEEDS.items():
        todas.extend(_cached_or_fetch(url, fonte))

    if emissor:
        e = emissor.lower()
        todas = [n for n in todas if e in n.titulo.lower() or e in n.resumo.lower()]
    elif apenas_com_match:
        todas = [n for n in todas if n.emissores_match]

    todas.sort(key=lambda n: n.publicada_em, reverse=True)
    return todas[:limit]


def fontes_disponiveis() -> list[str]:
    return list(FEEDS.keys())
