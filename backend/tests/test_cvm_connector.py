"""Testes do parser do CSV R160 da CVM (D22b — campos enriquecidos).

Não baixa nada — exercita `_row_to_oferta` direto contra `pd.Series` fabricado
em memória, cobrindo as colunas novas lidas em D22b.
"""
from __future__ import annotations

import pandas as pd

from backend.ingestion.connectors.cvm import _row_to_oferta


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
