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
# Via 2 — scraping sistemas.cvm.gov.br/?ofertasdist
# ============================================================

# Função extraída para permitir monkeypatch em testes sem precisar de
# binário do Playwright instalado.
def _buscar_documentos_cvm_via_playwright(numero_requerimento: str) -> list[dict]:
    """Abre o portal CVM e retorna lista de documentos da oferta.

    Cada item: `{"titulo": str, "url": str}`. Lista vazia se não encontrou.
    Lança RuntimeError se Playwright não disponível (caller trata).
    """
    from playwright.sync_api import sync_playwright  # import lazy

    docs: list[dict] = []
    with sync_playwright() as p:
        browser = p.firefox.launch(headless=True)
        try:
            ctx = browser.new_context(user_agent=USER_AGENT)
            page = ctx.new_page()
            page.goto(CVM_OFERTAS_URL, wait_until="domcontentloaded", timeout=20_000)
            # Campo de busca por número de requerimento. O id real pode mudar;
            # heurística: localizar input cujo placeholder/label menciona requerimento.
            campo = page.locator(
                'input[placeholder*="Requerimento" i], input[id*="requerimento" i]'
            ).first
            if campo.count() == 0:
                return docs
            campo.fill(numero_requerimento)
            page.keyboard.press("Enter")
            page.wait_for_load_state("networkidle", timeout=15_000)
            # Linha de resultado: clica para abrir detalhe.
            linha = page.locator(f'text="{numero_requerimento}"').first
            if linha.count() == 0:
                return docs
            linha.click()
            page.wait_for_load_state("networkidle", timeout=15_000)
            # Bloco de documentos: links contendo 'prospecto', 'anuncio', etc.
            for a in page.locator("a").all():
                titulo = (a.text_content() or "").strip()
                if not titulo:
                    continue
                href = a.get_attribute("href") or ""
                if any(tok in titulo.lower() for tok in TOKENS_PROSPECTO):
                    docs.append({"titulo": titulo, "url": urljoin(CVM_OFERTAS_URL, href)})
        finally:
            browser.close()
    return docs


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
