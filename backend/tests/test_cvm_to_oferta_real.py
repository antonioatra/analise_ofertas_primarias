"""Testes do caminho real do mapper (D22h — wire com prospecto).

Cobre o gate `repo_ext` em `mapear()` / `mapear_lote()`:

- Oferta com extração `OK` no DB → `taxa_estimada=False`, taxa/indexador
  do prospecto, `taxa_trecho` + `taxa_pagina` + `prospecto_url` preenchidos.
- Oferta sem registro → caminho D19 silencioso (taxa estimada).
- Extração presente mas sem `taxa` ou com indexador fora do schema →
  cai na estimativa (gate `_extracao_utilizavel`).
- Conversão `pp` → `% CDI` mantém unidade unificada com o estimador.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.core.cvm_to_oferta import _normalizar_taxa_unidade, mapear, mapear_lote
from backend.core.models import OfertaCVM
from backend.data.database import Base
from backend.data.repos import RepoProspectoExtracao, RepoProspectoPDF
from backend.ingestion.macro.bcb import MacroSnapshotBCB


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
def snap() -> MacroSnapshotBCB:
    return MacroSnapshotBCB(
        selic_atual=14.75,
        ipca_12m=4.87,
        cdi_anualizado=14.65,
        dolar_venda=5.68,
        selic_proj_12m=13.50,
        ipca_proj_12m=4.50,
        data_atualizacao="2026-05-18",
    )


def _cvm(
    *,
    numero: str = "2026-7",
    valor_mob: str = "Debêntures",
    emissor: str = "ENGIE BRASIL",
    incentivada: bool = True,
) -> OfertaCVM:
    return OfertaCVM(
        numero_requerimento=numero,
        valor_mobiliario=valor_mob,
        nome_emissor=emissor,
        nome_lider="BTG PACTUAL CCTVM",
        tipo_oferta="PRIMARIA",
        data_registro=date(2026, 5, 10),
        data_encerramento=date(2026, 6, 5),
        status="Em distribuição",
        titulo_incentivado=incentivada,
        em_distribuicao=True,
    )


def _insere_pdf_extracao(
    session: Session,
    *,
    numero_req: str,
    indexador: str = "IPCA+",
    taxa: float = 0.85,
    unidade: str = "pp",
    prazo_meses: int = 84,
    trecho: str | None = "remuneração: IPCA + 0,85% a.a.",
    pagina: int | None = 42,
    url: str = "https://example.com/prospecto.pdf",
    sha: str = "a" * 64,
) -> None:
    """Persiste 1 PDF + 1 ExtracaoOK no banco em memória."""
    pdf_repo = RepoProspectoPDF(session)
    pdf = pdf_repo.inserir_se_novo(
        sha256=sha,
        url_origem=url,
        via_descoberta="scraping_cvm",
        path_local=f"backend/data/pdfs/{sha[:8]}.pdf",
        cnpj_emissor="00.000.000/0001-00",
        nome_emissor="Emissora X",
    )
    ext_repo = RepoProspectoExtracao(session)
    ext_repo.salvar(
        prospecto_pdf_id=pdf.id,
        numero_requerimento=numero_req,
        cnpj_emissor="00.000.000/0001-00",
        llm_model="llama-3.3-70b-versatile",
        extraction_status="OK",
        extraction_confidence="alta" if trecho else "media",
        termos={
            "taxa": taxa,
            "unidade": unidade,
            "indexador": indexador,
            "prazo_meses": prazo_meses,
            "taxa_pagina": pagina,
            "taxa_trecho": trecho,
        },
    )
    session.commit()


# ============================================================
# mapear() com extração OK
# ============================================================

def test_mapear_com_extracao_ok_usa_taxa_real(session: Session, snap: MacroSnapshotBCB):
    _insere_pdf_extracao(session, numero_req="2026-7", indexador="IPCA+", taxa=0.85)

    repo = RepoProspectoExtracao(session)
    cvm = _cvm(numero="2026-7", incentivada=True)
    oferta = mapear(cvm, snap, hoje=date(2026, 5, 18), repo_ext=repo)

    assert oferta is not None
    assert oferta.taxa_estimada is False
    assert oferta.indexador == "IPCA+"
    assert oferta.taxa == 0.85
    assert oferta.unidade == "%"
    assert oferta.taxa_trecho == "remuneração: IPCA + 0,85% a.a."
    assert oferta.taxa_pagina == 42
    assert oferta.prospecto_url == "https://example.com/prospecto.pdf"
    assert oferta.prazo_meses == 84
    assert oferta.prazo_label == "84 meses"  # vem do prospecto, não placeholder


def test_mapear_cdi_pp_converte_para_pct_cdi(session: Session, snap: MacroSnapshotBCB):
    """Extração CDI + 1,80pp deve sair com unidade '% CDI' como na estimativa."""
    _insere_pdf_extracao(
        session, numero_req="2026-8",
        indexador="CDI", taxa=1.80, unidade="pp",
        sha="b" * 64,
    )
    repo = RepoProspectoExtracao(session)
    cvm = _cvm(numero="2026-8", incentivada=False)  # Debênture comum (CDI)
    oferta = mapear(cvm, snap, hoje=date(2026, 5, 18), repo_ext=repo)

    assert oferta is not None
    assert oferta.unidade == "% CDI"
    # cdi_anual=14.65, +1.80pp → (14.65+1.80)/14.65*100 ≈ 112.3
    assert oferta.taxa == pytest.approx(112.3, abs=0.2)
    assert oferta.taxa_estimada is False


# ============================================================
# mapear() sem registro → estimativa
# ============================================================

def test_mapear_sem_extracao_cai_na_estimativa(session: Session, snap: MacroSnapshotBCB):
    repo = RepoProspectoExtracao(session)  # DB vazio
    cvm = _cvm(numero="2026-9", incentivada=True)
    oferta = mapear(cvm, snap, hoje=date(2026, 5, 18), repo_ext=repo)

    assert oferta is not None
    assert oferta.taxa_estimada is True
    assert oferta.taxa_trecho is None
    assert oferta.taxa_pagina is None


def test_mapear_sem_repo_ext_mantem_comportamento_legado(snap: MacroSnapshotBCB):
    """Quando repo_ext=None (default), nada muda — caminho D19 puro."""
    cvm = _cvm(numero="2026-10", incentivada=True)
    oferta = mapear(cvm, snap, hoje=date(2026, 5, 18))

    assert oferta is not None
    assert oferta.taxa_estimada is True


# ============================================================
# Gate _extracao_utilizavel
# ============================================================

def test_extracao_sem_taxa_cai_na_estimativa(session: Session, snap: MacroSnapshotBCB):
    """OK no DB mas sem taxa resolvida (LLM achou só rating/coordenadores) →
    melhor cair na estimativa do que devolver taxa=None."""
    pdf_repo = RepoProspectoPDF(session)
    pdf = pdf_repo.inserir_se_novo(
        sha256="c" * 64,
        url_origem="https://example.com/x.pdf",
        via_descoberta="emissor_url",
        path_local="backend/data/pdfs/cccc.pdf",
    )
    ext_repo = RepoProspectoExtracao(session)
    ext_repo.salvar(
        prospecto_pdf_id=pdf.id,
        numero_requerimento="2026-11",
        cnpj_emissor="00.000.000/0001-00",
        llm_model="llama-3.3-70b-versatile",
        extraction_status="OK",
        extraction_confidence="media",
        termos={"taxa": None, "unidade": None, "indexador": "IPCA+"},
    )
    session.commit()

    cvm = _cvm(numero="2026-11", incentivada=True)
    oferta = mapear(cvm, snap, hoje=date(2026, 5, 18), repo_ext=ext_repo)

    assert oferta is not None
    assert oferta.taxa_estimada is True


def test_extracao_com_indexador_fora_do_schema_cai_na_estimativa(
    session: Session, snap: MacroSnapshotBCB,
):
    _insere_pdf_extracao(
        session, numero_req="2026-12",
        indexador="DI",  # fora do Literal canônico
        taxa=1.5, unidade="pp", sha="d" * 64,
    )
    repo = RepoProspectoExtracao(session)
    cvm = _cvm(numero="2026-12", incentivada=False)
    oferta = mapear(cvm, snap, hoje=date(2026, 5, 18), repo_ext=repo)

    assert oferta is not None
    assert oferta.taxa_estimada is True


# ============================================================
# mapear_lote: mistura real + estimativa
# ============================================================

def test_mapear_lote_mistura_real_e_estimativa(session: Session, snap: MacroSnapshotBCB):
    """Lote com 1 oferta com prospecto OK e 1 sem registro: primeira vem
    real, segunda estimada — sem quebra ou ruído."""
    _insere_pdf_extracao(session, numero_req="REAL-1", indexador="IPCA+", taxa=0.70)

    repo = RepoProspectoExtracao(session)
    lote = [
        _cvm(numero="REAL-1", incentivada=True),
        _cvm(numero="EST-1", incentivada=True),
    ]
    out = mapear_lote(lote, snap, hoje=date(2026, 5, 18), repo_ext=repo)

    assert len(out) == 2
    por_id = {o.id: o for o in out}
    assert por_id["CVM-REAL-1"].taxa_estimada is False
    assert por_id["CVM-REAL-1"].taxa == 0.70
    assert por_id["CVM-EST-1"].taxa_estimada is True


# ============================================================
# Normalizador puro
# ============================================================

def test_normalizar_pp_ipca_vira_porcento():
    taxa, unidade = _normalizar_taxa_unidade(
        taxa_raw=0.85, unidade_raw="pp", indexador="IPCA+", cdi_anual=14.65,
    )
    assert (taxa, unidade) == (0.85, "%")


def test_normalizar_pp_cdi_vira_pct_cdi():
    taxa, unidade = _normalizar_taxa_unidade(
        taxa_raw=1.80, unidade_raw="pp", indexador="CDI", cdi_anual=14.65,
    )
    assert unidade == "% CDI"
    assert taxa == pytest.approx(112.3, abs=0.2)


def test_normalizar_pct_cdi_passthrough():
    taxa, unidade = _normalizar_taxa_unidade(
        taxa_raw=108.0, unidade_raw="% CDI", indexador="CDI", cdi_anual=14.65,
    )
    assert (taxa, unidade) == (108.0, "% CDI")


def test_normalizar_prefixado_passthrough():
    taxa, unidade = _normalizar_taxa_unidade(
        taxa_raw=12.5, unidade_raw="% a.a.", indexador="Prefixado", cdi_anual=14.65,
    )
    assert (taxa, unidade) == (12.5, "% a.a.")
