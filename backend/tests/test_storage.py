"""Testes do storage SQLite do D22e — pipeline de prospecto.

Cobre:
- Schema cria sem erro (Base.metadata.create_all em :memory:)
- UNIQUE(sha256) em prospecto_pdf
- Inserção idempotente via RepoProspectoPDF.inserir_se_novo
- Round-trip básico de RepoProspectoExtracao.salvar
- Upsert (mesmo pdf+modelo) sobrescreve em vez de duplicar
- Modelos diferentes para o mesmo PDF coexistem
- quarentenar() grava status=QUARENTENA / confidence=baixa
- obter_por_numero_requerimento pega a mais recente com status=OK
- sha256_de_bytes / sha256_de_arquivo
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.data.database import Base
from backend.data.models_db import ProspectoExtracao, ProspectoPDF
from backend.data.repos import (
    RepoProspectoExtracao,
    RepoProspectoPDF,
    sha256_de_arquivo,
    sha256_de_bytes,
)


# ============================================================
# Fixtures
# ============================================================

@pytest.fixture
def session() -> Session:
    """Engine em :memory: por teste — isolamento total."""
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as s:
        yield s


def _kwargs_pdf(**override) -> dict:
    base = dict(
        sha256="a" * 64,
        url_origem="https://exemplo.com/prospecto.pdf",
        via_descoberta="scraping_cvm",
        path_local="backend/data/pdfs/aaaa.pdf",
        cnpj_emissor="00.000.000/0001-00",
        nome_emissor="Emissora X",
        categoria="Prospecto Definitivo",
        data_documento=date(2026, 5, 10),
        paginas=180,
    )
    base.update(override)
    return base


# ============================================================
# Schema
# ============================================================

def test_schema_cria_as_duas_tabelas(session: Session):
    nomes = set(Base.metadata.tables.keys())
    assert "prospecto_pdf" in nomes
    assert "prospecto_extracao" in nomes


def test_unique_sha256_bloqueia_duplicata(session: Session):
    session.add(ProspectoPDF(**_kwargs_pdf()))
    session.flush()

    session.add(ProspectoPDF(**_kwargs_pdf(url_origem="https://outro.com/x.pdf")))
    with pytest.raises(IntegrityError):
        session.flush()


# ============================================================
# RepoProspectoPDF
# ============================================================

def test_inserir_se_novo_idempotente(session: Session):
    repo = RepoProspectoPDF(session)
    pdf1 = repo.inserir_se_novo(**_kwargs_pdf())
    pdf2 = repo.inserir_se_novo(**_kwargs_pdf(url_origem="https://outro.com/x.pdf"))
    assert pdf1.id == pdf2.id  # mesmo sha → mesma linha
    assert session.query(ProspectoPDF).count() == 1


def test_obter_por_sha256(session: Session):
    repo = RepoProspectoPDF(session)
    pdf = repo.inserir_se_novo(**_kwargs_pdf(sha256="b" * 64))
    assert repo.obter_por_sha256("b" * 64).id == pdf.id
    assert repo.obter_por_sha256("c" * 64) is None


# ============================================================
# RepoProspectoExtracao
# ============================================================

def test_salvar_round_trip(session: Session):
    pdf = RepoProspectoPDF(session).inserir_se_novo(**_kwargs_pdf())
    repo = RepoProspectoExtracao(session)
    ext = repo.salvar(
        prospecto_pdf_id=pdf.id,
        numero_requerimento="CVM/SRE/RFR/2026/001",
        cnpj_emissor="00.000.000/0001-00",
        llm_model="llama-3.3-70b-versatile",
        extraction_status="OK",
        extraction_confidence="alta",
        termos={
            "taxa": 14.85,
            "unidade": "%",
            "indexador": "CDI",
            "spread_pp": 1.80,
            "prazo_meses": 84,
            "taxa_pagina": 42,
            "taxa_trecho": "remuneração equivalente a CDI + 1,80%a.a.",
        },
    )
    assert ext.id is not None
    encontrado = repo.obter_por_numero_requerimento("CVM/SRE/RFR/2026/001")
    assert encontrado is not None
    assert encontrado.taxa == 14.85
    assert encontrado.spread_pp == 1.80
    assert encontrado.taxa_pagina == 42


def test_salvar_upsert_mesmo_modelo_sobrescreve(session: Session):
    pdf = RepoProspectoPDF(session).inserir_se_novo(**_kwargs_pdf())
    repo = RepoProspectoExtracao(session)

    repo.salvar(
        prospecto_pdf_id=pdf.id,
        numero_requerimento="REQ-1",
        cnpj_emissor="00.000.000/0001-00",
        llm_model="llama-3.3-70b-versatile",
        extraction_status="OK",
        extraction_confidence="media",
        termos={"taxa": 12.0},
    )
    repo.salvar(
        prospecto_pdf_id=pdf.id,
        numero_requerimento="REQ-1",
        cnpj_emissor="00.000.000/0001-00",
        llm_model="llama-3.3-70b-versatile",
        extraction_status="OK",
        extraction_confidence="alta",
        termos={"taxa": 13.5},
    )

    linhas = session.query(ProspectoExtracao).all()
    assert len(linhas) == 1
    assert linhas[0].taxa == 13.5
    assert linhas[0].extraction_confidence == "alta"


def test_modelos_diferentes_coexistem_para_mesmo_pdf(session: Session):
    pdf = RepoProspectoPDF(session).inserir_se_novo(**_kwargs_pdf())
    repo = RepoProspectoExtracao(session)

    repo.salvar(
        prospecto_pdf_id=pdf.id,
        numero_requerimento="REQ-2",
        cnpj_emissor="00.000.000/0001-00",
        llm_model="llama-3.1-8b-instant",
        extraction_status="OK",
        extraction_confidence="media",
    )
    repo.salvar(
        prospecto_pdf_id=pdf.id,
        numero_requerimento="REQ-2",
        cnpj_emissor="00.000.000/0001-00",
        llm_model="llama-3.3-70b-versatile",
        extraction_status="OK",
        extraction_confidence="alta",
    )

    assert session.query(ProspectoExtracao).count() == 2


def test_quarentenar_grava_status_correto(session: Session):
    pdf = RepoProspectoPDF(session).inserir_se_novo(**_kwargs_pdf())
    repo = RepoProspectoExtracao(session)

    ext = repo.quarentenar(
        prospecto_pdf_id=pdf.id,
        numero_requerimento="REQ-Q",
        cnpj_emissor="00.000.000/0001-00",
        llm_model="llama-3.3-70b-versatile",
        validation_errors='["taxa fora do range esperado", "indexador desconhecido"]',
        llm_raw_response='{"taxa": 99.0}',
    )
    assert ext.extraction_status == "QUARENTENA"
    assert ext.extraction_confidence == "baixa"
    # obter_por_numero_requerimento com default status=OK não enxerga
    assert repo.obter_por_numero_requerimento("REQ-Q") is None
    # mas listar_por_status sim
    assert len(repo.listar_por_status("QUARENTENA")) == 1


def test_obter_por_numero_requerimento_pega_mais_recente(session: Session):
    pdf_a = RepoProspectoPDF(session).inserir_se_novo(**_kwargs_pdf(sha256="a" * 64))
    pdf_b = RepoProspectoPDF(session).inserir_se_novo(**_kwargs_pdf(sha256="b" * 64))
    repo = RepoProspectoExtracao(session)

    e_antiga = repo.salvar(
        prospecto_pdf_id=pdf_a.id,
        numero_requerimento="REQ-MR",
        cnpj_emissor="00.000.000/0001-00",
        llm_model="llama-3.1-8b-instant",
        extraction_status="OK",
        extraction_confidence="media",
        termos={"taxa": 10.0},
    )
    # força extracted_at anterior à nova
    from datetime import UTC, datetime, timedelta
    e_antiga.extracted_at = (datetime.now(UTC) - timedelta(days=1)).replace(tzinfo=None)
    session.flush()

    repo.salvar(
        prospecto_pdf_id=pdf_b.id,
        numero_requerimento="REQ-MR",
        cnpj_emissor="00.000.000/0001-00",
        llm_model="llama-3.3-70b-versatile",
        extraction_status="OK",
        extraction_confidence="alta",
        termos={"taxa": 14.0},
    )

    encontrada = repo.obter_por_numero_requerimento("REQ-MR")
    assert encontrada is not None
    assert encontrada.taxa == 14.0  # a mais recente


# ============================================================
# Utilitários de hash
# ============================================================

def test_sha256_de_bytes_e_arquivo_consistentes(tmp_path: Path):
    blob = b"prospecto fake conteudo binario"
    digest = sha256_de_bytes(blob)
    assert len(digest) == 64
    assert all(c in "0123456789abcdef" for c in digest)

    p = tmp_path / "x.pdf"
    p.write_bytes(blob)
    assert sha256_de_arquivo(p) == digest
