"""Testes do mapper OfertaCVM (slice FII) → EmissaoFII.

Cobre: identificação de tipo (FII vs não-FII), inferência de número de emissão,
enriquecimento via informe mensal, fallback quando informe ausente.
"""
from __future__ import annotations

from datetime import date

import pytest

from backend.core.cvm_to_emissao_fii import (
    _inferir_numero_emissao,
    mapear,
    mapear_lote,
    perfis_gestora_de,
)
from backend.core.models import EmissaoFII, OfertaCVM
from backend.ingestion.connectors.cvm_fii import InfoMensalFII


def _of(**kw) -> OfertaCVM:
    base = dict(
        numero_requerimento="99999",
        valor_mobiliario="Cotas de FII",
        nome_emissor="TESTE FUNDO IMOBILIARIO",
        cnpj_emissor="12.345.678/0001-00",
        nome_lider="BTG Pactual",
        tipo_oferta="PRIMARIA",
        status="Em Análise",
        data_registro=date(2026, 5, 1),
        data_encerramento=date(2026, 6, 30),
        em_distribuicao=True,
        valor_total_registrado=100_000_000.0,
        qtde_total_registrada=1_000_000.0,
        gestor="GESTORA TESTE LTDA",
        administrador="BTG Pactual Serviços Financeiros",
    )
    base.update(kw)
    return OfertaCVM(**base)


def test_descarta_nao_fii():
    """Mapper retorna None para valor_mobiliario fora do escopo FII."""
    cvm = _of(valor_mobiliario="Debêntures")
    assert mapear(cvm) is None


def test_aceita_fiagro_fii():
    """Cotas de FIAGRO - FII entra junto (mesma estrutura jurídica)."""
    cvm = _of(valor_mobiliario="Cotas de FIAGRO - FII")
    emi = mapear(cvm)
    assert emi is not None
    assert emi.id == "FII-CVM-99999"


def test_descarta_sem_nome_emissor():
    cvm = _of(nome_emissor="")
    assert mapear(cvm) is None


def test_preco_emissao_derivado_de_volume_dividido_quantidade():
    cvm = _of(valor_total_registrado=200_000_000.0, qtde_total_registrada=2_000_000.0)
    emi = mapear(cvm)
    assert emi is not None
    assert emi.preco_emissao == pytest.approx(100.0)


def test_preco_emissao_none_quando_quantidade_ausente():
    cvm = _of(qtde_total_registrada=None)
    emi = mapear(cvm)
    assert emi is not None
    assert emi.preco_emissao is None


def test_sem_informe_mensal_vp_e_taxa_sao_none():
    """1ª emissão (fundo ainda não opera): VP/taxa indisponíveis."""
    emi = mapear(_of(), info_mensal=InfoMensalFII({}))
    assert emi is not None
    assert emi.vp_cota_atual is None
    assert emi.taxa_administracao_pct is None
    assert emi.numero_emissao == 1


def test_com_informe_mensal_enriquece_vp_e_taxa():
    info = InfoMensalFII({
        "12.345.678/0001-00": {
            "vp_cota": 105.50,
            "taxa_adm_anual_pct": 0.95,
            "patrimonio_liquido": 500_000_000.0,
            "isin": "BRTESTCTF000",
            "administrador": "BTG Pactual Serviços Financeiros",
            "segmento": "Logística",
        }
    })
    emi = mapear(_of(), info_mensal=info)
    assert emi is not None
    assert emi.vp_cota_atual == 105.50
    assert emi.taxa_administracao_pct == 0.95
    assert emi.ticker == "BRTESTCTF000"
    assert emi.numero_emissao == 2  # FII já listado → emissão subsequente


def test_parse_numero_emissao_do_nome():
    """Regex captura '2ª Emissão', '3a Série', 'X Emissao' (case-insens)."""
    assert _inferir_numero_emissao("ABC FII 2ª Emissão", listado=False) == 2
    assert _inferir_numero_emissao("ABC FII 3a Emissao", listado=False) == 3
    assert _inferir_numero_emissao("ABC FII - 5ª Série", listado=False) == 5
    # Sem match e não listado: assume 1
    assert _inferir_numero_emissao("ABC FII", listado=False) == 1
    # Sem match mas listado (presente no informe): infere 2ª
    assert _inferir_numero_emissao("ABC FII", listado=True) == 2


def test_perfis_gestora_de_agrega_volume_e_n_emissoes():
    emi_a = EmissaoFII(
        id="A", nome_fundo="A", gestora="GESTORA X", volume_total=100.0, numero_emissao=1, fonte="cvm_real",
    )
    emi_b = EmissaoFII(
        id="B", nome_fundo="B", gestora="GESTORA X", volume_total=200.0, numero_emissao=2, fonte="cvm_real",
    )
    emi_c = EmissaoFII(
        id="C", nome_fundo="C", gestora="GESTORA Y", volume_total=50.0, numero_emissao=1, fonte="cvm_real",
    )
    perfis = perfis_gestora_de([emi_a, emi_b, emi_c])
    assert perfis["GESTORA X"]["volume"] == 300.0
    assert perfis["GESTORA X"]["n_emissoes"] == 2
    assert perfis["GESTORA Y"]["volume"] == 50.0
    assert perfis["GESTORA Y"]["n_emissoes"] == 1


def test_mapear_lote_descarta_fora_de_escopo():
    cvms = [
        _of(numero_requerimento="1", valor_mobiliario="Cotas de FII"),
        _of(numero_requerimento="2", valor_mobiliario="Debêntures"),  # descarta
        _of(numero_requerimento="3", valor_mobiliario="Cotas de FIAGRO - FII"),
    ]
    emissoes = mapear_lote(cvms)
    assert len(emissoes) == 2
    assert {e.id for e in emissoes} == {"FII-CVM-1", "FII-CVM-3"}


def test_status_fallback_quando_ausente():
    cvm = _of(status="", em_distribuicao=True)
    emi = mapear(cvm)
    assert emi is not None
    assert emi.status == "Em distribuição"


def test_fonte_sempre_cvm_real():
    emi = mapear(_of())
    assert emi is not None
    assert emi.fonte == "cvm_real"


def test_distribuidor_lider_ausente_nao_quebra():
    cvm = _of(nome_lider=None)
    emi = mapear(cvm)
    assert emi is not None
    assert emi.gestora == "GESTORA TESTE LTDA"  # gestor preservado, líder não afeta


def test_administrador_do_informe_mensal_sobrepoe_quando_r160_ausente():
    info = InfoMensalFII({
        "12.345.678/0001-00": {
            "vp_cota": 100.0,
            "taxa_adm_anual_pct": 1.0,
            "administrador": "Adm Do Informe DTVM",
        }
    })
    cvm = _of(administrador=None)
    emi = mapear(cvm, info_mensal=info)
    assert emi is not None
    assert emi.administrador == "Adm Do Informe DTVM"
