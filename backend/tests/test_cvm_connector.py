"""Testes do parser do CSV R160 da CVM (D22b — campos enriquecidos).

Não baixa nada — exercita `_row_to_oferta` direto contra `pd.Series` fabricado
em memória, cobrindo as colunas novas lidas em D22b.
"""
from __future__ import annotations

import pandas as pd

from backend.ingestion.connectors.cvm import (
    STATUS_RV_EM_DISTRIBUICAO,
    _row_to_oferta,
    _row_to_oferta_rv,
)


def _row(**override) -> pd.Series:
    """Linha base com todas as colunas que `_row_to_oferta` lê."""
    base = {
        # Cabeçalho
        "Numero_Requerimento": "2026-D22B-T",
        "Numero_Processo": "RJ-2026-0001",
        "Valor_Mobiliario": "Certificados de Recebíveis Imobiliários",
        "Nome_Emissor": "LEVERAGE SECURITIZADORA",
        "CNPJ_Emissor": "12.345.678/0001-99",
        "Nome_Lider": "BTG PACTUAL CCTVM S.A.",
        "Tipo_Oferta": "PRIMARIA",
        "Data_requerimento": "2026-04-10",
        "Data_Registro": "2026-05-01",
        "Data_Encerramento": "2099-12-31",
        "Status_Requerimento": "Em distribuição",
        "Qtde_Total_Registrada": "1000000",
        "Valor_Total_Registrado": "100000000.50",
        "Titulo_incentivado": "N",
        "Titulo_classificado_como_sustentavel": "S",
        "Publico_alvo": "Investidores em geral",
        "Gestor": "",
        "Administrador": "",
        # D22b
        "Tipo_lastro": "Concentrado",
        "Descricao_lastro": "3ª emissão de debêntures simples da IZP Haddock.",
        "Descricao_garantias": "Alienação fiduciária + cessão fiduciária.",
        "Avaliador_Risco": "Fitch Ratings",
        "Identificacao_devedores_coobrigados": "IZP HADDOCK S.A.",
        "Endereco_emissor_rede_mundial_computadores": "https://ri.leverage.com.br/",
        "Destinacao_recursos": "Aquisição de debêntures emitidas pela devedora.",
        "Agente_fiduciario": "OLIVEIRA TRUST DTVM",
        "Custodiante": "BANCO BRADESCO S.A.",
        "Escriturador": "ITAÚ CORRETORA",
        "Grupo_Coordenador": "COORDENADOR PLENO",
    }
    base.update(override)
    return pd.Series(base)


def test_row_to_oferta_le_todos_os_campos_d22b():
    of = _row_to_oferta(_row())
    assert of is not None
    assert of.tipo_lastro == "Concentrado"
    assert of.descricao_lastro and "IZP" in of.descricao_lastro
    assert of.descricao_garantias and "fiduciária" in of.descricao_garantias
    assert of.avaliador_risco == "Fitch Ratings"
    assert of.devedores_coobrigados == "IZP HADDOCK S.A."
    assert of.endereco_emissor_url == "https://ri.leverage.com.br/"
    assert of.destinacao_recursos and "Aquisição" in of.destinacao_recursos
    assert of.agente_fiduciario == "OLIVEIRA TRUST DTVM"
    assert of.custodiante == "BANCO BRADESCO S.A."
    assert of.escriturador == "ITAÚ CORRETORA"
    assert of.grupo_coordenador == "COORDENADOR PLENO"


def test_row_to_oferta_campos_d22b_ausentes_viram_none():
    """Campos ausentes (NaN/None/string vazia) precisam virar None — não 'nan'."""
    of = _row_to_oferta(
        _row(
            Tipo_lastro=float("nan"),
            Descricao_lastro=None,
            Descricao_garantias="",
            Avaliador_Risco="   ",
            Identificacao_devedores_coobrigados=float("nan"),
            Endereco_emissor_rede_mundial_computadores=None,
            Destinacao_recursos="",
            Agente_fiduciario="   ",
            Custodiante=None,
            Escriturador="",
            Grupo_Coordenador=float("nan"),
        )
    )
    assert of is not None
    for campo in (
        "tipo_lastro", "descricao_lastro", "descricao_garantias", "avaliador_risco",
        "devedores_coobrigados", "endereco_emissor_url", "destinacao_recursos",
        "agente_fiduciario", "custodiante", "escriturador", "grupo_coordenador",
    ):
        assert getattr(of, campo) is None, f"{campo} deveria virar None"


def test_row_to_oferta_contrato_antigo_preservado():
    """Backward compat — os campos D19 (e anteriores) continuam funcionando."""
    of = _row_to_oferta(_row(Titulo_incentivado="S"))
    assert of is not None
    assert of.numero_requerimento == "2026-D22B-T"
    assert of.nome_emissor == "LEVERAGE SECURITIZADORA"
    assert of.cnpj_emissor == "12.345.678/0001-99"
    assert of.tipo_oferta == "PRIMARIA"
    assert of.titulo_incentivado is True
    assert of.titulo_sustentavel is True
    assert of.em_distribuicao is True  # encerramento futuro
    assert of.valor_total_registrado == 100_000_000.50


# ============================================================
# D22d-rv — Bug A + Bug B (parser RV)
# ============================================================

def _row_rv(**override) -> pd.Series:
    base = {
        "Numero_Requerimento": "2026-RV-001",
        "Valor_Mobiliario": "Ações Ordinárias",
        "Nome_Emissor": "AZUL S.A.",
        "CNPJ_Emissor": "09.305.994/0001-29",
        "Nome_Lider": "BTG PACTUAL",
        "Tipo_Oferta": "PRIMARIA",
        "Data_Registro": "2026-04-01",
        "Data_Encerramento": "2025-12-31",  # passado — Bug A: não deve filtrar pelo data_fim
        "Status_Requerimento": "Em distribuição",
        "Qtde_Total_Registrada": "100000000",
        "Valor_Total_Registrado": "500000000",
    }
    base.update(override)
    return pd.Series(base)


def test_rv_classifica_via_cadastro_cia_aberta(monkeypatch):
    """D22-polish.10: classificação IPO×Follow-on×Re-IPO via cadastro CVM
    (não mais via BRAPI search, que caiu no paywall pra ilíquidos).

    Aqui monkeypatch garante AUSENTE → IPO; testes da resolução real
    estão em test_cad_cia_aberta.py."""
    from backend.ingestion.connectors import cad_cia_aberta
    monkeypatch.setattr(cad_cia_aberta, "situacao_cia", lambda c: "AUSENTE")
    of = _row_to_oferta_rv(_row_rv())
    assert of is not None
    assert of.ticker is None
    assert of.tipo_oferta == "IPO"
    assert of.listada is False


def test_rv_classifica_follow_on_quando_cia_ativa(monkeypatch):
    """CNPJ no cadastro CVM como ATIVO → Follow-on (não importa o ticker)."""
    from backend.ingestion.connectors import cad_cia_aberta
    monkeypatch.setattr(cad_cia_aberta, "situacao_cia", lambda c: "ATIVO")
    of = _row_to_oferta_rv(_row_rv())
    assert of is not None
    assert of.tipo_oferta == "Follow-on"


def test_rv_classifica_re_ipo_quando_cia_cancelada(monkeypatch):
    """CNPJ no cadastro CVM como CANCELADA (deslistada) → Re-IPO. Caso GOL
    pós-Chapter 11."""
    from backend.ingestion.connectors import cad_cia_aberta
    monkeypatch.setattr(cad_cia_aberta, "situacao_cia", lambda c: "CANCELADA")
    of = _row_to_oferta_rv(_row_rv())
    assert of is not None
    assert of.tipo_oferta == "Re-IPO"


def test_rv_bdr_classificado_como_listagem_bdr():
    of = _row_to_oferta_rv(_row_rv(Valor_Mobiliario="BDR", Nome_Emissor="APPLE INC BDR"))
    assert of is not None
    assert of.tipo_valor_mobiliario == "BDR"
    assert of.tipo_oferta == "Listagem BDR"


def test_rv_propaga_status_requerimento_direto():
    """Bug A: status não é derivado de data_fim; vem direto do CSV."""
    of = _row_to_oferta_rv(_row_rv(Status_Requerimento="Registro Concedido"))
    assert of is not None
    assert of.status == "Registro Concedido"


def test_rv_status_em_distribuicao_inclui_estados_vivos():
    """Bug A (D22d-rv) + D22-polish.5: filtro `apenas_em_distribuicao` aceita
    os 4 status vivos. Aguardando Bookbuilding entrou em polish.5 quando
    estendemos o filtro de status para RF e FII também."""
    assert STATUS_RV_EM_DISTRIBUICAO == {
        "Em distribuição",
        "Em análise",
        "Registro Concedido",
        "Aguardando Bookbuilding",
    }


def test_rv_propaga_valor_e_qtd_para_colunas_da_ui():
    """Bug C: UI passa a mostrar valor_total_ofertado / numero_acoes_ofertadas."""
    of = _row_to_oferta_rv(_row_rv(
        Qtde_Total_Registrada="180000000",
        Valor_Total_Registrado="513000000",
    ))
    assert of is not None
    assert of.numero_acoes_ofertadas == 180_000_000
    assert of.valor_total_ofertado == 513_000_000
    assert of.coordenador_lider == "BTG PACTUAL"
    assert of.data_inicio is not None
