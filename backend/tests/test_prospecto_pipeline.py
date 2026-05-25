"""Testes do orquestrador `prospecto_pipeline.processar_oferta` (D22g).

Zero rede e zero binário PDF real — monkeypatch sobre `extrair_texto`
e `extrair_termos_rf/fii` cobre as 5 ramificações:

- OK: extração feliz → DB OK + confidence='alta'
- DESCARTADA: 1 erro de validação → nada no DB
- QUARENTENA: 2+ erros → linha QUARENTENA no DB
- FALHA (LLM cai): linha FALHA no DB
- PULADA (idempotente): segunda chamada não chama LLM
"""
from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.core import prospecto_pipeline as pipe
from backend.core.models import OfertaCVM
from backend.core.pdf_extractor import PaginaPDF
from backend.core.prospecto_pipeline import processar_oferta
from backend.core.prospecto_schemas import (
    TermosEmissaoFII,
    TermosOfertaRF,
    TermosOfertaRV,
)
from backend.data.database import Base
from backend.data.models_db import ProspectoExtracao, ProspectoPDF
from backend.data.repos import RepoProspectoPDF
from backend.ml.llm_client import LLMUnavailable


# ============================================================
# Fixtures
# ============================================================

@pytest.fixture
def session() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as s:
        yield s


@pytest.fixture
def cvm_rf() -> OfertaCVM:
    return OfertaCVM(
        numero_requerimento="CVM/SRE/RFR/2026/001",
        valor_mobiliario="Debêntures",
        nome_emissor="Emissora Alfa",
        cnpj_emissor="00.000.000/0001-00",
        tipo_oferta="PRIMARIA",
        status="Em distribuição",
        data_registro=date(2026, 5, 1),
    )


@pytest.fixture
def cvm_fii() -> OfertaCVM:
    return OfertaCVM(
        numero_requerimento="CVM/SRE/FII/2026/100",
        valor_mobiliario="Cotas de FII",
        nome_emissor="FII Beta Imobiliário",
        cnpj_emissor="11.111.111/0001-11",
        tipo_oferta="PRIMARIA",
        status="Em distribuição",
        data_registro=date(2026, 5, 1),
    )


@pytest.fixture
def pdf_persistido(session: Session) -> ProspectoPDF:
    repo = RepoProspectoPDF(session)
    return repo.inserir_se_novo(
        sha256="a" * 64,
        url_origem="https://x.com/p.pdf",
        via_descoberta="scraping_cvm",
        path_local="/tmp/p.pdf",
        cnpj_emissor="00.000.000/0001-00",
        nome_emissor="Emissora Alfa",
    )


def _stub_extrair_texto(monkeypatch, paginas: list[PaginaPDF]):
    monkeypatch.setattr(pipe, "extrair_texto", lambda path: paginas)


def _paginas_rf() -> list[PaginaPDF]:
    return [
        PaginaPDF(1, "capa"),
        PaginaPDF(
            42,
            "remuneração equivalente a CDI + 1,80% a.a. taxa de juros remuneratória.",
        ),
    ]


def _paginas_fii() -> list[PaginaPDF]:
    return [
        PaginaPDF(1, "capa"),
        PaginaPDF(8, "taxa de administração anual de 1,15%. política de distribuição mensal."),
    ]


# ============================================================
# OK — caminho feliz
# ============================================================

def test_pipeline_rf_ok_grava_extracao_com_confidence_alta(
    monkeypatch, session, cvm_rf, pdf_persistido
):
    _stub_extrair_texto(monkeypatch, _paginas_rf())

    def fake_extrair_rf(texto: str) -> TermosOfertaRF:
        return TermosOfertaRF(
            indexador="CDI",
            spread_pp=1.80,
            prazo_meses=84,
            ticket_minimo_brl=1000.0,
            rating_emissao="AAA(bra)",
            rating_agencia="Fitch",
            coordenador_lider="Banco X",
            coordenadores_demais=["Banco Y", "Banco Z"],
            pagina_da_taxa=42,
            trecho_da_taxa="CDI + 1,80% a.a.",
        )
    monkeypatch.setattr(pipe, "extrair_termos_rf", fake_extrair_rf)

    resumo = processar_oferta(cvm=cvm_rf, pdf=pdf_persistido, session=session)
    assert resumo.resultado == "OK"
    assert resumo.usavel
    ext = resumo.extracao
    assert ext is not None
    assert ext.extraction_status == "OK"
    assert ext.extraction_confidence == "alta"
    assert ext.taxa == 1.80
    assert ext.unidade == "pp"
    assert ext.indexador == "CDI"
    assert ext.spread_pp == 1.80
    assert ext.prazo_meses == 84
    assert ext.taxa_pagina == 42
    assert "CDI + 1,80" in ext.taxa_trecho
    # coordenadores_demais é JSON string
    import json
    assert json.loads(ext.coordenadores_demais) == ["Banco Y", "Banco Z"]


def test_pipeline_rf_sem_trecho_vira_media(
    monkeypatch, session, cvm_rf, pdf_persistido
):
    _stub_extrair_texto(monkeypatch, _paginas_rf())
    monkeypatch.setattr(
        pipe, "extrair_termos_rf",
        lambda texto: TermosOfertaRF(indexador="CDI", spread_pp=1.5, prazo_meses=84),
    )

    resumo = processar_oferta(cvm=cvm_rf, pdf=pdf_persistido, session=session)
    assert resumo.resultado == "OK"
    assert resumo.extracao.extraction_confidence == "media"


def test_pipeline_fii_ok_usa_schema_fii(
    monkeypatch, session, cvm_fii, pdf_persistido
):
    _stub_extrair_texto(monkeypatch, _paginas_fii())
    monkeypatch.setattr(
        pipe, "extrair_termos_fii",
        lambda texto: TermosEmissaoFII(
            taxa_administracao_anual_pct=1.15,
            segmento_prospecto="Tijolo - Logística",
            politica_distribuicao="mensal",
            pagina_da_taxa_adm=8,
            trecho_da_taxa_adm="taxa de administração de 1,15% a.a.",
        ),
    )

    resumo = processar_oferta(cvm=cvm_fii, pdf=pdf_persistido, session=session)
    assert resumo.resultado == "OK"
    ext = resumo.extracao
    assert ext.taxa_administracao_anual_pct == 1.15
    assert ext.segmento_prospecto == "Tijolo - Logística"
    assert ext.politica_distribuicao == "mensal"
    assert ext.taxa_pagina == 8


# ============================================================
# DESCARTADA — 1 erro, não vai pro DB
# ============================================================

def test_pipeline_rf_descartada_nao_grava(
    monkeypatch, session, cvm_rf, pdf_persistido
):
    _stub_extrair_texto(monkeypatch, _paginas_rf())
    # spread fora do range → 1 erro de validação
    monkeypatch.setattr(
        pipe, "extrair_termos_rf",
        lambda texto: TermosOfertaRF(indexador="CDI", spread_pp=99.0, prazo_meses=84),
    )

    resumo = processar_oferta(cvm=cvm_rf, pdf=pdf_persistido, session=session)
    assert resumo.resultado == "DESCARTADA"
    assert resumo.extracao is None
    # Nada no DB
    assert session.query(ProspectoExtracao).count() == 0


# ============================================================
# QUARENTENA — 2+ erros, gravada para auditoria
# ============================================================

def test_pipeline_rf_quarentena_grava_mas_nao_eh_visivel_no_status_ok(
    monkeypatch, session, cvm_rf, pdf_persistido
):
    _stub_extrair_texto(monkeypatch, _paginas_rf())
    monkeypatch.setattr(
        pipe, "extrair_termos_rf",
        lambda texto: TermosOfertaRF(
            indexador="CDI", spread_pp=99.0, prazo_meses=600,
        ),  # 2 erros: spread + prazo
    )

    resumo = processar_oferta(cvm=cvm_rf, pdf=pdf_persistido, session=session)
    assert resumo.resultado == "QUARENTENA"
    ext = resumo.extracao
    assert ext is not None
    assert ext.extraction_status == "QUARENTENA"
    assert ext.extraction_confidence == "baixa"
    assert ext.llm_raw_response is not None  # auditoria preservada
    # Não enxergado pelo getter default (status=OK)
    from backend.data.repos import RepoProspectoExtracao
    assert (
        RepoProspectoExtracao(session).obter_por_numero_requerimento(
            cvm_rf.numero_requerimento
        )
        is None
    )


# ============================================================
# FALHA — LLM cai
# ============================================================

def test_pipeline_llm_indisponivel_grava_falha(
    monkeypatch, session, cvm_rf, pdf_persistido
):
    _stub_extrair_texto(monkeypatch, _paginas_rf())

    def boom(texto: str):
        raise LLMUnavailable("rate limit")
    monkeypatch.setattr(pipe, "extrair_termos_rf", boom)

    resumo = processar_oferta(cvm=cvm_rf, pdf=pdf_persistido, session=session)
    assert resumo.resultado == "FALHA"
    ext = resumo.extracao
    assert ext is not None
    assert ext.extraction_status == "FALHA"
    # validation_errors guarda a mensagem do LLMUnavailable
    assert "rate limit" in ext.validation_errors


def test_pipeline_pdf_inexistente_grava_falha(
    monkeypatch, session, cvm_rf, pdf_persistido
):
    def boom(path):
        raise FileNotFoundError(path)
    monkeypatch.setattr(pipe, "extrair_texto", boom)

    resumo = processar_oferta(cvm=cvm_rf, pdf=pdf_persistido, session=session)
    assert resumo.resultado == "FALHA"
    assert "pdf_extract_failed" in resumo.erros[0]


def test_pipeline_sem_paginas_chave_grava_falha(
    monkeypatch, session, cvm_rf, pdf_persistido
):
    # Texto sem nenhum termo-chave de RF
    _stub_extrair_texto(monkeypatch, [PaginaPDF(1, "texto institucional genérico")])
    # extrair_termos_rf não deve nem ser chamado
    monkeypatch.setattr(
        pipe, "extrair_termos_rf",
        lambda texto: (_ for _ in ()).throw(AssertionError("não deveria chamar")),
    )

    resumo = processar_oferta(cvm=cvm_rf, pdf=pdf_persistido, session=session)
    assert resumo.resultado == "FALHA"
    assert "página-chave" in resumo.erros[0]


# ============================================================
# Idempotência
# ============================================================

def test_pipeline_pula_quando_ja_tem_ok_para_mesmo_modelo(
    monkeypatch, session, cvm_rf, pdf_persistido
):
    _stub_extrair_texto(monkeypatch, _paginas_rf())
    monkeypatch.setattr(
        pipe, "extrair_termos_rf",
        lambda texto: TermosOfertaRF(
            indexador="CDI", spread_pp=1.8, prazo_meses=84,
            pagina_da_taxa=42, trecho_da_taxa="CDI + 1,80",
        ),
    )

    r1 = processar_oferta(cvm=cvm_rf, pdf=pdf_persistido, session=session)
    assert r1.resultado == "OK"

    # Segunda chamada — LLM não deve ser invocado (substitui por boom)
    monkeypatch.setattr(
        pipe, "extrair_termos_rf",
        lambda texto: (_ for _ in ()).throw(AssertionError("não deveria chamar")),
    )
    r2 = processar_oferta(cvm=cvm_rf, pdf=pdf_persistido, session=session)
    assert r2.resultado == "PULADA"
    assert r2.extracao.id == r1.extracao.id


def test_pipeline_forcar_re_extrai_mesmo_com_ok_existente(
    monkeypatch, session, cvm_rf, pdf_persistido
):
    _stub_extrair_texto(monkeypatch, _paginas_rf())
    monkeypatch.setattr(
        pipe, "extrair_termos_rf",
        lambda texto: TermosOfertaRF(
            indexador="CDI", spread_pp=1.8, prazo_meses=84,
            pagina_da_taxa=42, trecho_da_taxa="CDI + 1,80",
        ),
    )
    processar_oferta(cvm=cvm_rf, pdf=pdf_persistido, session=session)

    # forçando, troca para taxa diferente
    monkeypatch.setattr(
        pipe, "extrair_termos_rf",
        lambda texto: TermosOfertaRF(
            indexador="CDI", spread_pp=2.5, prazo_meses=84,
            pagina_da_taxa=42, trecho_da_taxa="CDI + 2,50",
        ),
    )
    r = processar_oferta(
        cvm=cvm_rf, pdf=pdf_persistido, session=session, forcar=True,
    )
    assert r.resultado == "OK"
    assert r.extracao.spread_pp == 2.5  # sobrescreveu (upsert por pdf+modelo)


# ============================================================
# Inferência de tipo
# ============================================================

def test_pipeline_infere_tipo_fii_por_valor_mobiliario(
    monkeypatch, session, cvm_fii, pdf_persistido
):
    _stub_extrair_texto(monkeypatch, _paginas_fii())
    chamadas: list[str] = []

    def fake_fii(texto: str):
        chamadas.append("fii")
        return TermosEmissaoFII(
            taxa_administracao_anual_pct=1.15,
            segmento_prospecto="Tijolo - Logística",
        )
    monkeypatch.setattr(pipe, "extrair_termos_fii", fake_fii)
    monkeypatch.setattr(
        pipe, "extrair_termos_rf",
        lambda texto: (_ for _ in ()).throw(AssertionError("não deveria chamar RF")),
    )

    resumo = processar_oferta(cvm=cvm_fii, pdf=pdf_persistido, session=session)
    assert resumo.resultado == "OK"
    assert chamadas == ["fii"]


# ============================================================
# RV (6.1) — caminho feliz + inferência por valor_mobiliario
# ============================================================

@pytest.fixture
def cvm_rv() -> OfertaCVM:
    return OfertaCVM(
        numero_requerimento="CVM/SRE/IPO/2026/050",
        valor_mobiliario="Ações Ordinárias",
        nome_emissor="NovaCo Tecnologia S.A.",
        cnpj_emissor="22.222.222/0001-22",
        tipo_oferta="PRIMARIA",
        status="Em distribuição",
        data_registro=date(2026, 5, 10),
    )


def _paginas_rv() -> list[PaginaPDF]:
    return [
        PaginaPDF(1, "capa do prospecto preliminar"),
        PaginaPDF(
            14,
            "faixa indicativa de preço por ação entre R$ 18,00 e R$ 22,00. "
            "lock-up de 180 dias. recursos serão destinados à expansão. "
            "lote suplementar (greenshoe) de até 15% e lote adicional de até 20%.",
        ),
    ]


def test_pipeline_rv_ok_grava_extracao_com_confidence_alta(
    monkeypatch, session, cvm_rv, pdf_persistido
):
    _stub_extrair_texto(monkeypatch, _paginas_rv())

    def fake_rv(texto: str) -> TermosOfertaRV:
        return TermosOfertaRV(
            preco_minimo=18.0,
            preco_maximo=22.0,
            lockup_meses=6,
            qtd_acoes_existentes=850_000_000.0,
            free_float_pos_pct=25.3,
            lote_suplementar_pct=15.0,
            lote_adicional_pct=20.0,
            destinacao_recursos="80% expansão da rede, 20% redução de alavancagem.",
            coordenador_lider="BTG Pactual",
            pagina_dos_termos=14,
            trecho_dos_termos="faixa indicativa de preço por ação entre R$ 18,00 e R$ 22,00",
        )
    monkeypatch.setattr(pipe, "extrair_termos_rv", fake_rv)

    resumo = processar_oferta(cvm=cvm_rv, pdf=pdf_persistido, session=session)
    assert resumo.resultado == "OK"
    assert resumo.usavel
    ext = resumo.extracao
    assert ext is not None
    assert ext.extraction_status == "OK"
    assert ext.extraction_confidence == "alta"
    assert ext.preco_minimo == 18.0
    assert ext.preco_maximo == 22.0
    assert ext.lockup_meses == 6
    assert ext.free_float_pos_pct == 25.3
    assert ext.lote_suplementar_pct == 15.0
    assert ext.lote_adicional_pct == 20.0
    assert "expansão" in ext.destinacao_recursos_pdf
    assert ext.taxa_pagina == 14
    assert "R$ 18,00" in ext.taxa_trecho


def test_pipeline_infere_tipo_rv_por_valor_mobiliario(
    monkeypatch, session, cvm_rv, pdf_persistido
):
    _stub_extrair_texto(monkeypatch, _paginas_rv())
    chamadas: list[str] = []

    def fake_rv(texto: str):
        chamadas.append("rv")
        return TermosOfertaRV(preco_minimo=10.0, preco_maximo=12.0)
    monkeypatch.setattr(pipe, "extrair_termos_rv", fake_rv)
    monkeypatch.setattr(
        pipe, "extrair_termos_rf",
        lambda texto: (_ for _ in ()).throw(AssertionError("não deveria chamar RF")),
    )
    monkeypatch.setattr(
        pipe, "extrair_termos_fii",
        lambda texto: (_ for _ in ()).throw(AssertionError("não deveria chamar FII")),
    )

    resumo = processar_oferta(cvm=cvm_rv, pdf=pdf_persistido, session=session)
    assert resumo.resultado == "OK"
    assert chamadas == ["rv"]


def test_pipeline_rv_sem_termos_principais_descarta(
    monkeypatch, session, cvm_rv, pdf_persistido
):
    _stub_extrair_texto(monkeypatch, _paginas_rv())
    # Só coordenador — sem campo principal → 1 erro → DESCARTADA
    monkeypatch.setattr(
        pipe, "extrair_termos_rv",
        lambda texto: TermosOfertaRV(coordenador_lider="BTG Pactual"),
    )

    resumo = processar_oferta(cvm=cvm_rv, pdf=pdf_persistido, session=session)
    assert resumo.resultado == "DESCARTADA"
    assert resumo.extracao is None
    assert session.query(ProspectoExtracao).count() == 0
