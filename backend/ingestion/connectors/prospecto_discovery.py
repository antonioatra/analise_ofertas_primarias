"""Descoberta de URLs de prospecto (D22f — pipeline opcional D22-extracao).

Três vias paralelas, ordenadas por confiança:

1. **`tentar_via_emissor(url_site)`** — GET no site do emissor (campo
   `endereco_emissor_url` do R160, exposto a partir de D22b) + parser HTML
   procurando `<a href="…pdf">` cujo texto/URL contenha tokens de prospecto.
   Cobertura empírica esperada: 12–30% em RF, mais alto em FII com
   administrador conhecido.

2. **`tentar_via_scraping_cvm(numero_requerimento)`** — scraping de
   `sistemas.cvm.gov.br/?ofertasdist` via Playwright (firefox headless,
   user-agent realista). É a via principal — especialmente para FII, já
   que IPE deu 1% de cobertura (D22a).

3. **`tentar_via_fundos_cvm(cnpj_emissor)`** — fallback para FII via
   `web.cvm.gov.br/app/cvmweb/fii/consultacadastro` (cadastro do fundo).
   Best-effort: alguns administradores publicam paths previsíveis.

`descobrir(cvm)` é o orquestrador. Cada `tentar_*` é resiliente: erro de
rede ou parsing → retorna `None`, nunca propaga. O caller dá fallback
para estimativa pré-existente (caminho D19).
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from typing import Callable, Literal
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from backend.core.models import OfertaCVM

logger = logging.getLogger(__name__)

ViaDescoberta = Literal["emissor_url", "scraping_cvm", "fundos_cvm"]

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64; rv:121.0) Gecko/20100101 Firefox/121.0"
)

# Tokens que sinalizam um link de prospecto (case-insensitive). Ordem importa
# só na busca por substring — ranqueamos por número de hits.
TOKENS_PROSPECTO = (
    "prospecto definitivo",
    "prospecto preliminar",
    "prospecto",
    "anuncio de inicio",
    "anúncio de início",
    "oferta publica",
    "oferta pública",
    "lamina",
    "lâmina",
)

CVM_OFERTAS_URL = "https://sistemas.cvm.gov.br/?ofertasdist"
CVM_FII_CADASTRO_URL = (
    "https://web.cvm.gov.br/app/cvmweb/fii/consultacadastro?cnpjFundo={cnpj}"
)

# D22h.9 — Endpoint REST do portal SRE público (sucessor do frameset antigo).
# Descoberto via captura de XHR no `web.cvm.gov.br/sre-publico-cvm/#/oferta-publica/{id}`
# em 22/05/2026: a SPA Angular consome este endpoint para listar documentos
# da oferta. Sem auth, throughput suporta lote de dezenas de requests/min.
SRE_DOCUMENTOS_URL = (
    "https://web.cvm.gov.br/sre-publico-cvm/rest/sitePublico/pesquisar/"
    "documentosPublicados/{id_requerimento}"
)
# O `valor` (UUID) de cada documento é descompactado via este endpoint.
# Vem como `application/zip` com 1 PDF dentro (nome amigável). `pdf_downloader`
# detecta o ZIP por content-type/magic e extrai o PDF antes de persistir.
SRE_DOWNLOAD_URL = (
    "https://web.cvm.gov.br/sre-publico-cvm/rest/download/zip/nome/arquivos/"
    "identificadores/{uuid}"
)
# Headers exigidos pelo SRE (a API responde 200 sem Origin mas algumas
# CDNs upstream filtram ausência de Referer; mantemos por compat).
SRE_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "application/json",
    "Origin": "https://web.cvm.gov.br",
    "Referer": "https://web.cvm.gov.br/sre-publico-cvm/",
}

# Throttle entre requests externas (R1 do plano §9 — anti-bot CVM).
THROTTLE_S = 2.0


@dataclass(frozen=True)
class ProspectoEncontrado:
    url: str
    via: ViaDescoberta
    categoria: str | None = None  # 'Prospecto Definitivo' | 'Anúncio de Início' | ...


# ============================================================
# Via 1 — site do emissor
# ============================================================

@retry(
    retry=retry_if_exception_type((httpx.HTTPError, httpx.TimeoutException)),
    stop=stop_after_attempt(2),
    wait=wait_exponential(multiplier=1, min=1, max=5),
    reraise=True,
)
def _get_html(url: str, *, timeout: float = 10.0) -> str:
    headers = {"User-Agent": USER_AGENT, "Accept": "text/html,*/*;q=0.8"}
    with httpx.Client(timeout=timeout, follow_redirects=True, headers=headers) as c:
        r = c.get(url)
        r.raise_for_status()
        # Não confia em encoding declarado; httpx + apparent_encoding cobre 95%.
        return r.text


def _score_link_prospecto(href: str, texto: str) -> int:
    """Score para ranquear candidatos no HTML do emissor.

    +3 se URL termina em .pdf · +2 por token de prospecto no texto/href ·
    -5 se claramente não é prospecto (assembleia, demonstração, ata).
    """
    href_l = href.lower()
    texto_l = (texto or "").lower()
    score = 0
    if href_l.endswith(".pdf"):
        score += 3
    for tok in TOKENS_PROSPECTO:
        if tok in texto_l or tok in href_l:
            score += 2
            break
    # filtro negativo grosseiro
    for ruido in ("assembleia", "demonstracao", "demonstração", "ata", "fato relevante", "relatorio anual"):
        if ruido in texto_l or ruido in href_l:
            score -= 5
            break
    return score


def tentar_via_emissor(url_site: str, *, timeout: float = 10.0) -> ProspectoEncontrado | None:
    """Procura PDF de prospecto no site do emissor.

    `url_site` = `OfertaCVM.endereco_emissor_url` (campo R160 exposto em D22b).
    Retorna `None` em erro de rede, HTML sem links PDF ou nenhum match positivo.
    """
    if not url_site:
        return None
    try:
        html = _get_html(url_site, timeout=timeout)
    except Exception as exc:  # rede instável, 403, DNS, etc.
        logger.warning("tentar_via_emissor falhou em %s: %s", url_site, exc)
        return None

    soup = BeautifulSoup(html, "html.parser")
    candidatos: list[tuple[int, str, str]] = []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if not href:
            continue
        texto = a.get_text(" ", strip=True)
        score = _score_link_prospecto(href, texto)
        if score > 0:
            absoluto = urljoin(url_site, href)
            candidatos.append((score, absoluto, texto))

    if not candidatos:
        return None
    candidatos.sort(reverse=True)
    melhor_score, melhor_url, _ = candidatos[0]
    # Score mínimo 3 (precisa ser PDF) para evitar falso-positivo só por token.
    if melhor_score < 3:
        return None
    return ProspectoEncontrado(url=melhor_url, via="emissor_url")


# ============================================================
# Via 2 — API REST do portal SRE público (web.cvm.gov.br/sre-publico-cvm)
# ============================================================

def _buscar_documentos_via_sre_api(
    numero_requerimento: str, *, timeout: float = 15.0,
) -> list[dict]:
    """GET REST que devolve a lista de documentos publicados de uma oferta.

    Cada item segue o schema do SRE:
        {idDocumento, nome, data, hora, extencao, tamanho, valor}

    Onde `valor` é o UUID que vai no endpoint de download e `nome` cobre
    "Prospecto Definitivo" / "Prospecto Preliminar" / "Lâmina" / "Aviso ao
    Mercado" / etc. Retorna `[]` em qualquer falha (caller trata).
    """
    if not numero_requerimento:
        return []
    url = SRE_DOCUMENTOS_URL.format(id_requerimento=numero_requerimento)
    try:
        with httpx.Client(timeout=timeout, headers=SRE_HEADERS) as c:
            r = c.get(url)
            if r.status_code != 200:
                return []
            data = r.json()
    except Exception as exc:  # rede, JSON, timeout
        logger.warning(
            "tentar_via_sre_api falhou para %s: %s", numero_requerimento, exc,
        )
        return []
    if not isinstance(data, list):
        return []
    return data


# Mantido para compatibilidade com `descobrir()` e testes pré-existentes que
# fazem monkeypatch do nome antigo. Implementação real é via API REST do SRE.
#
# Schema antigo do retorno (mantido): cada item `{"titulo": str, "url": str}`.
# A função adapta a resposta do SRE (`{nome, valor, ...}`) para esse formato.
def _buscar_documentos_cvm_via_playwright(numero_requerimento: str) -> list[dict]:
    """Lista documentos publicados de uma oferta SRE.

    A API REST do `web.cvm.gov.br/sre-publico-cvm` substitui o scraping do
    portal antigo (que era frameset estático sem campo de busca de fato).
    Cada documento vem com `valor` (UUID) que abre via endpoint de download.

    Mantemos o nome `_buscar_documentos_cvm_via_playwright` por
    compatibilidade com testes que fazem monkeypatch — Playwright não é
    mais usado aqui.
    """
    docs_raw = _buscar_documentos_via_sre_api(numero_requerimento)
    out: list[dict] = []
    for d in docs_raw:
        nome = d.get("nome") or ""
        uuid = d.get("valor") or ""
        if not uuid or not nome:
            continue
        if not any(tok in nome.lower() for tok in TOKENS_PROSPECTO):
            continue
        out.append({
            "titulo": nome,
            "url": SRE_DOWNLOAD_URL.format(uuid=uuid),
        })
    return out


def tentar_via_scraping_cvm(
    numero_requerimento: str,
    *,
    fetcher: Callable[[str], list[dict]] | None = None,
) -> ProspectoEncontrado | None:
    """Scraping do portal CVM por número de requerimento.

    `fetcher` é injetável para testes — o default usa Playwright Firefox
    (resolvido no corpo, não como argumento default, para permitir monkeypatch
    do símbolo no módulo).
    Preferência: "Prospecto Definitivo" > "Prospecto Preliminar" > "Anúncio de Início".
    """
    if not numero_requerimento:
        return None
    fn = fetcher or _buscar_documentos_cvm_via_playwright
    try:
        docs = fn(numero_requerimento)
    except Exception as exc:
        logger.warning(
            "tentar_via_scraping_cvm falhou para %s: %s", numero_requerimento, exc
        )
        return None

    if not docs:
        return None

    def _prioridade(doc: dict) -> int:
        t = doc["titulo"].lower()
        if "definitivo" in t:
            return 0
        if "preliminar" in t:
            return 1
        if "anuncio" in t or "anúncio" in t:
            return 2
        return 3

    docs_ordenados = sorted(docs, key=_prioridade)
    melhor = docs_ordenados[0]
    return ProspectoEncontrado(
        url=melhor["url"], via="scraping_cvm", categoria=melhor["titulo"]
    )


# ============================================================
# Via 3 — fundos.cvm.gov.br (fallback FII)
# ============================================================

_CNPJ_NUM_RE = re.compile(r"\D")


def _normalizar_cnpj(cnpj: str) -> str:
    """Mantém só dígitos. CNPJ vem com pontuação no R160."""
    return _CNPJ_NUM_RE.sub("", cnpj or "")


def tentar_via_fundos_cvm(
    cnpj_emissor: str, *, timeout: float = 10.0
) -> ProspectoEncontrado | None:
    """Fallback FII: busca cadastro do fundo e scraping de links PDF.

    Best-effort. Cobertura baixa esperada (alguns administradores publicam
    materiais; muitos só apontam para o próprio site). Retorna `None` em
    qualquer erro.
    """
    if not cnpj_emissor:
        return None
    cnpj_num = _normalizar_cnpj(cnpj_emissor)
    if len(cnpj_num) != 14:
        return None
    url = CVM_FII_CADASTRO_URL.format(cnpj=cnpj_num)
    try:
        html = _get_html(url, timeout=timeout)
    except Exception as exc:
        logger.warning("tentar_via_fundos_cvm falhou para CNPJ %s: %s", cnpj_num, exc)
        return None

    soup = BeautifulSoup(html, "html.parser")
    candidatos: list[tuple[int, str, str]] = []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if not href:
            continue
        texto = a.get_text(" ", strip=True)
        score = _score_link_prospecto(href, texto)
        if score >= 3:
            candidatos.append((score, urljoin(url, href), texto))

    if not candidatos:
        return None
    candidatos.sort(reverse=True)
    melhor_score, melhor_url, melhor_texto = candidatos[0]
    # Score 3 = só ".pdf"; insuficiente em fundos_cvm onde regulamentos
    # também terminam em .pdf. Exige token de prospecto também (score >= 5).
    if melhor_score < 5:
        return None
    return ProspectoEncontrado(url=melhor_url, via="fundos_cvm", categoria=melhor_texto or None)


# ============================================================
# Orquestrador
# ============================================================

def descobrir(
    cvm: OfertaCVM,
    *,
    incluir_fundos_cvm: bool | None = None,
    throttle_s: float = THROTTLE_S,
) -> ProspectoEncontrado | None:
    """Tenta as 3 vias em ordem; primeira que devolver URL vence.

    Para FII, `tentar_via_fundos_cvm` é ativado por default (`incluir_fundos_cvm=None`
    auto-detecta pelo `valor_mobiliario`). Para RF, fica desligado (cobertura nula).

    `throttle_s` é a pausa entre tentativas (anti-rate-limit CVM, R1 §9).
    """
    if incluir_fundos_cvm is None:
        incluir_fundos_cvm = "FII" in (cvm.valor_mobiliario or "").upper()

    if cvm.endereco_emissor_url:
        achado = tentar_via_emissor(cvm.endereco_emissor_url)
        if achado is not None:
            return achado
        if throttle_s > 0:
            time.sleep(throttle_s)

    achado = tentar_via_scraping_cvm(cvm.numero_requerimento)
    if achado is not None:
        return achado

    if incluir_fundos_cvm and cvm.cnpj_emissor:
        if throttle_s > 0:
            time.sleep(throttle_s)
        return tentar_via_fundos_cvm(cvm.cnpj_emissor)

    return None
