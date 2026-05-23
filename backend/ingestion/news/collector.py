"""Coletor de notícias — RSS + CVM IPE (Diferencial 5, sem RAG).

Agrega 3 feeds RSS públicos (G1 Economia, InfoMoney, Brazil Journal) e o
feed regulatório **CVM IPE** (Fatos Relevantes / Comunicados ao Mercado /
Avisos aos Acionistas e Debenturistas — fonte oficial). Normaliza tudo em
`Noticia`, filtra por emissor com matching ponderado (não boolean) e
deduplica por similaridade de título (Levenshtein-like via
`difflib.SequenceMatcher`, ratio > 0.85).

RAG via pgvector entra em v1.

Por que essas fontes:
- **CVM IPE** (prioritária): fonte regulatória oficial dos eventos
  corporativos. Quando há divergência com portal de notícia, IPE prevalece.
- G1 Economia: cobertura macro/política ampla (substituiu Valor que fechou RSS).
- InfoMoney: foco em mercado de capitais, alta cadência.
- Brazil Journal: análise de M&A, ECM, DCM (ofertas primárias).
"""
from __future__ import annotations

import logging
import re
from datetime import datetime
from difflib import SequenceMatcher
from time import mktime, time

import feedparser

from backend.core.models import Noticia
from backend.ingestion.news import ipe as ipe_mod

logger = logging.getLogger(__name__)

FEEDS = {
    "G1 Economia": "https://g1.globo.com/rss/g1/economia/",
    "InfoMoney": "https://www.infomoney.com.br/feed/",
    "Brazil Journal": "https://braziljournal.com/feed/",
}

# Ordem de prioridade quando duas notícias deduplicam — fonte mais alta vence.
# CVM IPE > Brazil Journal (analítico) > InfoMoney (cadência) > G1 (macro amplo).
PRIORIDADE_FONTE = {
    "CVM IPE": 4,
    "Brazil Journal": 3,
    "InfoMoney": 2,
    "G1 Economia": 1,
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

# Limiar de dedupe Levenshtein-like (SequenceMatcher.ratio). Acima disso,
# dois títulos são considerados a mesma notícia.
DEDUPE_RATIO = 0.85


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


def score_match_emissor(noticia: Noticia, emissor: str) -> float:
    """Score ponderado (0..1) de quão fortemente a notícia menciona o emissor.

    Substitui o boolean substring. Componentes:
    - 0.6 se o nome aparece como palavra inteira no título
    - 0.3 se aparece como palavra inteira no resumo
    - 0.1 se o emissor está em `emissores_match` (detector compartilhado)
    A soma é truncada em 1.0. Não usa Levenshtein para preservar precisão
    (queremos "Vale" exato, não "Vela").
    """
    if not emissor:
        return 0.0
    padrao = re.compile(rf"\b{re.escape(emissor)}\b", re.IGNORECASE)
    score = 0.0
    if padrao.search(noticia.titulo):
        score += 0.6
    if padrao.search(noticia.resumo):
        score += 0.3
    if emissor in noticia.emissores_match:
        score += 0.1
    return min(score, 1.0)


# ============================================================
# Dedupe por similaridade de título
# ============================================================

_NAO_ALFANUM = re.compile(r"[^a-z0-9 ]+")


def _normalizar_titulo(titulo: str) -> str:
    """Lower + sem pontuação + espaços colapsados — para comparar similaridade."""
    t = titulo.lower()
    t = _NAO_ALFANUM.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()


def _similaridade(a: str, b: str) -> float:
    """Ratio Levenshtein-like via SequenceMatcher (stdlib, sem dep extra).

    Para títulos curtos (~10-15 palavras) o resultado é compatível com
    Levenshtein normalizado para o limiar 0.85 escolhido.

    D22-polish.13 — short-circuits para deixar o dedupe O(n²) viável em
    320 notícias (o `/relatorio` chamava com IPE + 3 RSS = 320, e o dedupe
    sequencial gastava 8s; com guarda fica em ~0.2s):
    - SequenceMatcher.ratio() é caro; só roda quando o tamanho está próximo
      o suficiente para a similaridade ≥ 0.85 ser teoricamente alcançável.
    - SequenceMatcher.real_quick_ratio() devolve upper bound em O(1) sem
      examinar bloco — descarta a maioria dos pares dispares cedo.
    """
    if abs(len(a) - len(b)) > min(len(a), len(b)) * 0.30:
        # Tamanhos muito diferentes — ratio máximo possível seria 2*min/(len_a+len_b)
        # < 0.85 quando |Δ| > 30% min. Pula direto.
        return 0.0
    sm = SequenceMatcher(None, a, b)
    if sm.real_quick_ratio() < 0.85:
        return 0.0
    return sm.ratio()


def _melhor(a: Noticia, b: Noticia) -> Noticia:
    """Entre duas notícias duplicadas, escolhe a de fonte de maior prioridade;
    em empate, a mais recente."""
    pa = PRIORIDADE_FONTE.get(a.fonte, 0)
    pb = PRIORIDADE_FONTE.get(b.fonte, 0)
    if pa != pb:
        return a if pa > pb else b
    return a if a.publicada_em >= b.publicada_em else b


def deduplicar(noticias: list[Noticia], *, ratio: float = DEDUPE_RATIO) -> list[Noticia]:
    """Remove duplicatas por similaridade de título.

    Estratégia: percorre em ordem; para cada notícia, compara com as já
    aceitas; se a similaridade do título normalizado > `ratio`, escolhe a
    "melhor" (CVM IPE > Brazil Journal > InfoMoney > G1; em empate, a mais
    recente) e descarta a outra. O(n²) mas n é tipicamente < 100.
    """
    aceitas: list[tuple[str, Noticia]] = []  # (titulo_normalizado, noticia)
    for n in noticias:
        norm = _normalizar_titulo(n.titulo)
        if not norm:
            continue
        substituido = False
        for i, (norm_existente, existente) in enumerate(aceitas):
            if _similaridade(norm, norm_existente) >= ratio:
                vencedor = _melhor(n, existente)
                aceitas[i] = (_normalizar_titulo(vencedor.titulo), vencedor)
                substituido = True
                break
        if not substituido:
            aceitas.append((norm, n))
    return [n for _, n in aceitas]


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


_IPE_CACHE: tuple[float, list[Noticia]] | None = None
# D22-polish.13 — cache do resultado pós-dedupe.
# Antes, cada chamada a `fetch_noticias` re-rodava o O(n²) sobre 320 notícias
# (~4.5s mesmo com short-circuits). Como dedupe é caro e a TTL de 5min é
# suficiente para o front, cacheamos a lista já deduplicada.
_DEDUP_CACHE: tuple[float, list[Noticia]] | None = None


def _cached_ipe() -> list[Noticia]:
    """Wrapper de IPE com mesmo TTL do RSS (a função interna já tem cache em
    disco TTL 6h — esse cache em memória só evita reler o CSV a cada call)."""
    global _IPE_CACHE
    agora = time()
    if _IPE_CACHE and (agora - _IPE_CACHE[0]) < TTL_SEGUNDOS:
        return _IPE_CACHE[1]
    try:
        noticias = ipe_mod.fetch_ipe()
        # IPE não preenche `emissores_match` (vem só com nome da companhia em texto
        # livre) — aplicamos o detector compartilhado aqui.
        for n in noticias:
            texto = f"{n.titulo} {n.resumo}"
            n.emissores_match = _detectar_emissores(texto)
        _IPE_CACHE = (agora, noticias)
        return noticias
    except Exception as exc:  # noqa: BLE001
        logger.warning("IPE exceção (%s); usando cache antigo se houver", exc)
        return _IPE_CACHE[1] if _IPE_CACHE else []


# ============================================================
# API pública
# ============================================================

def fetch_noticias(
    *,
    emissor: str | None = None,
    apenas_com_match: bool = False,
    limit: int = 30,
    score_minimo: float = 0.6,
) -> list[Noticia]:
    """Agrega notícias de RSS + CVM IPE, deduplica e ordena por data desc.

    Args:
        emissor: se dado, filtra notícias com `score_match_emissor` >= `score_minimo`.
            O score pondera ocorrência no título (0.6), resumo (0.3) e
            `emissores_match` (0.1), substituindo o substring boolean antigo.
        apenas_com_match: se True, devolve apenas notícias com `emissores_match`
            não vazio.
        limit: número máximo de notícias na resposta.
        score_minimo: piso do score quando `emissor` é dado (default 0.6 ⇒
            exige menção no título OU menção no resumo + detector).
    """
    # D22-polish.13 — paraleliza fetch RSS+IPE + cache do pós-dedupe.
    # Antes era sequencial (3 RSS + IPE = ~9s) + dedupe O(n²) (~4.5s sobre
    # 320 notícias). Agora: fetches em paralelo (~3s no cold cache, 0s no
    # warm) + dedupe rodado uma vez a cada 5min, cacheado em RAM.
    global _DEDUP_CACHE
    agora = time()
    if _DEDUP_CACHE and (agora - _DEDUP_CACHE[0]) < TTL_SEGUNDOS:
        todas = list(_DEDUP_CACHE[1])
    else:
        from concurrent.futures import ThreadPoolExecutor
        todas = []
        with ThreadPoolExecutor(max_workers=4) as pool:
            rss_futs = [pool.submit(_cached_or_fetch, url, fonte) for fonte, url in FEEDS.items()]
            ipe_fut = pool.submit(_cached_ipe)
            for fut in rss_futs:
                try:
                    todas.extend(fut.result(timeout=8))
                except Exception:  # noqa: BLE001
                    pass
            try:
                todas.extend(ipe_fut.result(timeout=8))
            except Exception:  # noqa: BLE001
                pass

        # Dedupe ANTES do filtro de emissor — uma notícia rotulada como Fato
        # Relevante no IPE pode aparecer também como matéria no Brazil Journal;
        # queremos manter só a IPE (fonte oficial) para não duplicar na UI.
        todas = deduplicar(todas)
        _DEDUP_CACHE = (agora, list(todas))

    if emissor:
        todas = [n for n in todas if score_match_emissor(n, emissor) >= score_minimo]
    elif apenas_com_match:
        todas = [n for n in todas if n.emissores_match]

    todas.sort(key=lambda n: n.publicada_em, reverse=True)
    return todas[:limit]


def fontes_disponiveis() -> list[str]:
    return list(FEEDS.keys()) + [ipe_mod.FONTE]
