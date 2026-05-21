"""Testes do prospecto_discovery (D22f — 3 vias de descoberta).

Não bate em rede: monkeypatch de `_get_html` e injeção do `fetcher`
do Playwright (parâmetro keyword).
"""
from __future__ import annotations

import pytest

from backend.core.models import OfertaCVM
from backend.ingestion.connectors import prospecto_discovery as pd_mod
from backend.ingestion.connectors.prospecto_discovery import (
    ProspectoEncontrado,
    _score_link_prospecto,
    descobrir,
    tentar_via_emissor,
    tentar_via_fundos_cvm,
    tentar_via_scraping_cvm,
)


def _cvm(**override) -> OfertaCVM:
    base = dict(
        numero_requerimento="CVM/SRE/RFR/2026/001",
        valor_mobiliario="Debêntures",
        nome_emissor="EMPRESA X S.A.",
        cnpj_emissor="12.345.678/0001-99",
        tipo_oferta="PRIMARIA",
        status="Em Análise",
        em_distribuicao=True,
        valor_total_registrado=100_000_000.0,
    )
    base.update(override)
    return OfertaCVM(**base)


# ============================================================
# _score_link_prospecto
# ============================================================

def test_score_pdf_com_token_prospecto():
    assert _score_link_prospecto("/docs/prospecto.pdf", "Prospecto Definitivo") >= 5


def test_score_pdf_assembleia_negativo():
    assert _score_link_prospecto("/ata_assembleia.pdf", "Ata Assembleia") < 0


def test_score_html_sem_pdf_low():
    # texto bom mas extensão não-PDF: pontua mas não chega ao mínimo 3
    s = _score_link_prospecto("/ri/page.html", "Prospecto definitivo")
    assert s < 3


# ============================================================
# tentar_via_emissor
# ============================================================

def test_via_emissor_pega_prospecto_definitivo_ranqueado(monkeypatch):
    html = """
    <html><body>
      <a href="/ri/ata.pdf">Ata Assembleia Ordinária</a>
      <a href="/ri/relatorio.pdf">Relatório Anual</a>
      <a href="/ri/prospecto-definitivo.pdf">Prospecto Definitivo da 3ª Emissão</a>
      <a href="/ri/contato.html">Contato</a>
    </body></html>
    """
    monkeypatch.setattr(pd_mod, "_get_html", lambda url, **kw: html)
    achado = tentar_via_emissor("https://empresax.com.br/ri")
    assert achado is not None
    assert achado.via == "emissor_url"
    assert achado.url.endswith("/ri/prospecto-definitivo.pdf")


def test_via_emissor_resolve_url_relativa(monkeypatch):
    monkeypatch.setattr(
        pd_mod, "_get_html",
        lambda url, **kw: '<a href="../docs/prospecto.pdf">Prospecto</a>',
    )
    achado = tentar_via_emissor("https://empresa.com/ri/")
    assert achado is not None
    assert achado.url == "https://empresa.com/docs/prospecto.pdf"


def test_via_emissor_sem_pdf_devolve_none(monkeypatch):
    monkeypatch.setattr(
        pd_mod, "_get_html",
        lambda url, **kw: '<a href="/contato">Contato</a><a href="/sobre">Sobre</a>',
    )
    assert tentar_via_emissor("https://empresa.com") is None


def test_via_emissor_swallow_erro_de_rede(monkeypatch):
    def boom(url, **kw):
        raise RuntimeError("DNS")
    monkeypatch.setattr(pd_mod, "_get_html", boom)
    # não propaga — devolve None
    assert tentar_via_emissor("https://empresa.com") is None


def test_via_emissor_url_vazio_curto_circuito(monkeypatch):
    chamou: list[str] = []
    monkeypatch.setattr(pd_mod, "_get_html", lambda url, **kw: chamou.append(url) or "")
    assert tentar_via_emissor("") is None
    assert chamou == []  # nem tentou abrir


# ============================================================
# tentar_via_scraping_cvm
# ============================================================

def test_scraping_cvm_pega_definitivo_sobre_preliminar():
    def fetcher(_num):
        return [
            {"titulo": "Anúncio de Início", "url": "https://cvm.gov.br/anuncio.pdf"},
            {"titulo": "Prospecto Preliminar", "url": "https://cvm.gov.br/prelim.pdf"},
            {"titulo": "Prospecto Definitivo", "url": "https://cvm.gov.br/defin.pdf"},
        ]
    achado = tentar_via_scraping_cvm("REQ-1", fetcher=fetcher)
    assert achado is not None
    assert achado.via == "scraping_cvm"
    assert achado.categoria == "Prospecto Definitivo"
    assert achado.url.endswith("defin.pdf")


def test_scraping_cvm_fetcher_vazio_devolve_none():
    assert tentar_via_scraping_cvm("REQ", fetcher=lambda _: []) is None


def test_scraping_cvm_fetcher_explode_devolve_none():
    def boom(_):
        raise RuntimeError("playwright crashed")
    assert tentar_via_scraping_cvm("REQ", fetcher=boom) is None


def test_scraping_cvm_numero_vazio_curto_circuito():
    foi_chamado: list[bool] = []
    def fetcher(_):
        foi_chamado.append(True)
        return []
    assert tentar_via_scraping_cvm("", fetcher=fetcher) is None
    assert foi_chamado == []


# ============================================================
# tentar_via_fundos_cvm
# ============================================================

def test_fundos_cvm_cnpj_invalido_devolve_none():
    assert tentar_via_fundos_cvm("123") is None
    assert tentar_via_fundos_cvm("") is None


def test_fundos_cvm_encontra_pdf(monkeypatch):
    html = '''
    <a href="/docs/regulamento.pdf">Regulamento</a>
    <a href="https://admin.com/prospecto-emissao.pdf">Prospecto da Oferta Pública</a>
    '''
    monkeypatch.setattr(pd_mod, "_get_html", lambda url, **kw: html)
    achado = tentar_via_fundos_cvm("12.345.678/0001-99")
    assert achado is not None
    assert achado.via == "fundos_cvm"
    assert "prospecto-emissao.pdf" in achado.url


# ============================================================
# descobrir (orquestrador)
# ============================================================

def test_descobrir_via_emissor_vence(monkeypatch):
    monkeypatch.setattr(
        pd_mod, "_get_html",
        lambda url, **kw: '<a href="/prospecto.pdf">Prospecto Definitivo</a>',
    )
    cvm = _cvm(endereco_emissor_url="https://empresax.com")
    achado = descobrir(cvm, throttle_s=0)
    assert achado is not None
    assert achado.via == "emissor_url"


def test_descobrir_cai_para_scraping_quando_emissor_falha(monkeypatch):
    monkeypatch.setattr(pd_mod, "_get_html", lambda url, **kw: "<html></html>")
    monkeypatch.setattr(
        pd_mod, "_buscar_documentos_cvm_via_playwright",
        lambda num: [{"titulo": "Prospecto Definitivo", "url": "https://cvm.gov.br/p.pdf"}],
    )
    cvm = _cvm(endereco_emissor_url="https://empresax.com")
    achado = descobrir(cvm, throttle_s=0)
    assert achado is not None
    assert achado.via == "scraping_cvm"


def test_descobrir_fii_usa_fundos_quando_outras_falham(monkeypatch):
    """FII com emissor sem PDF e scraping vazio cai em fundos_cvm."""
    # _get_html é chamado tanto por emissor quanto por fundos_cvm. Aqui ele
    # devolve link de prospecto só na 2ª chamada (fundos).
    chamadas = []
    def fake_get_html(url, **kw):
        chamadas.append(url)
        if "consultacadastro" in url:
            return '<a href="https://admin.com/prospecto-fii.pdf">Prospecto FII</a>'
        return "<html><body>nada aqui</body></html>"
    monkeypatch.setattr(pd_mod, "_get_html", fake_get_html)
    monkeypatch.setattr(
        pd_mod, "_buscar_documentos_cvm_via_playwright", lambda num: [],
    )
    cvm = _cvm(
        valor_mobiliario="Cotas de FII",
        endereco_emissor_url="https://admin.com/ri",
    )
    achado = descobrir(cvm, throttle_s=0)
    assert achado is not None
    assert achado.via == "fundos_cvm"


def test_descobrir_rf_nao_chama_fundos_cvm(monkeypatch):
    """RF sem nada não deve nem tentar fundos_cvm (cobertura 0% em RF)."""
    monkeypatch.setattr(pd_mod, "_get_html", lambda url, **kw: "<html></html>")
    monkeypatch.setattr(
        pd_mod, "_buscar_documentos_cvm_via_playwright", lambda num: [],
    )
    cvm = _cvm(
        valor_mobiliario="Debêntures",
        endereco_emissor_url="https://empresa.com/ri",
    )
    achado = descobrir(cvm, throttle_s=0)
    assert achado is None
