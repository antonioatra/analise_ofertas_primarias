"""Testes do mapper CVM → Oferta (D19 — Elevação a CVM real).

Cobre:
- Mapeamento de tipo (Debênture, CRI, CRA, LF, incentivada via flag)
- Inferência de distribuidor pelo `Nome_Lider`
- Estimador de taxa (IPCA+, % CDI, valores conservadores)
- Descarte de tipos fora do schema TipoOferta (FIDC, Notas Comerciais)
- Janela e prazo placeholders, taxa_estimada=True sempre
"""
from __future__ import annotations

from datetime import date

import pytest

from backend.core.cvm_to_oferta import (
    INDEXADOR_PADRAO,
    SPREAD_BASE_PP,
    _mapear_distribuidor,
    _mapear_tipo,
    estimar_taxa,
    mapear,
    mapear_lote,
)
from backend.core.models import OfertaCVM
from backend.ingestion.macro.bcb import MacroSnapshotBCB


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
    numero: str = "2026-1",
    valor_mob: str = "Debêntures",
    emissor: str = "ENGIE",
    lider: str | None = "BTG PACTUAL CCTVM",
    incentivada: bool = False,
    data_reg: date | None = date(2026, 5, 10),
    data_enc: date | None = date(2026, 5, 25),
) -> OfertaCVM:
    return OfertaCVM(
        numero_requerimento=numero,
        valor_mobiliario=valor_mob,
        nome_emissor=emissor,
        nome_lider=lider,
        tipo_oferta="PRIMARIA",
        data_registro=data_reg,
        data_encerramento=data_enc,
        status="Em distribuição",
        titulo_incentivado=incentivada,
        em_distribuicao=True,
    )


# ============================================================
# _mapear_tipo
# ============================================================


def test_mapear_tipo_debenture_simples():
    assert _mapear_tipo(_cvm(valor_mob="Debêntures", incentivada=False)) == "Debênture"


def test_mapear_tipo_debenture_incentivada_pela_flag():
    assert _mapear_tipo(_cvm(valor_mob="Debêntures", incentivada=True)) == "Debênture Incentivada"


def test_mapear_tipo_cri_via_nome_completo():
    assert _mapear_tipo(_cvm(valor_mob="Certificados de Recebíveis Imobiliários")) == "CRI"


def test_mapear_tipo_cra_via_sigla():
    assert _mapear_tipo(_cvm(valor_mob="CRA")) == "CRA"


def test_mapear_tipo_letras_financeiras():
    assert _mapear_tipo(_cvm(valor_mob="Letras Financeiras")) == "LF"


def test_mapear_tipo_fidc():
    """FIDC entrou no schema (expansão pós-D22h §6.2): ~390 ofertas em
    distribuição passam a alimentar o Screener RF com taxa estimada
    (CDI + 2.5pp) até o prospecto ser extraído via D22h."""
    assert _mapear_tipo(_cvm(valor_mob="Cotas de FIDC")) == "FIDC"
    assert _mapear_tipo(_cvm(valor_mob="Cotas de FIDCs")) == "FIDC"


def test_mapear_tipo_notas_comerciais():
    """NC entrou no schema (Lei 14.195/21) — instrumento curto-prazo
    com spread tipico CDI + 3.5pp."""
    assert _mapear_tipo(_cvm(valor_mob="Notas Comerciais")) == "NC"
    assert _mapear_tipo(_cvm(valor_mob="Nota Comercial")) == "NC"


# ============================================================
# _mapear_distribuidor
# ============================================================


def test_distribuidor_vazio_quando_lider_none():
    assert _mapear_distribuidor(None) == []


def test_distribuidor_btg_substring():
    assert _mapear_distribuidor("BTG PACTUAL CCTVM S.A.") == ["BTG"]


def test_distribuidor_xp_substring():
    assert _mapear_distribuidor("XP INVESTIMENTOS CCTVM S.A.") == ["XP"]


def test_distribuidor_sindicato_btg_xp():
    assert _mapear_distribuidor("BTG PACTUAL / XP INVESTIMENTOS") == ["BTG", "XP"]


def test_distribuidor_itau_com_acento():
    assert _mapear_distribuidor("ITAÚ BBA") == ["Itaú"]


def test_distribuidor_itau_sem_acento():
    assert _mapear_distribuidor("ITAU UNIBANCO") == ["Itaú"]


def test_distribuidor_bradesco():
    assert _mapear_distribuidor("BRADESCO BBI") == ["Bradesco"]


def test_distribuidor_inter():
    assert _mapear_distribuidor("BANCO INTER") == ["Inter"]


def test_distribuidor_fora_do_escopo_lista_vazia():
    """Bancos regionais / family offices não estão no escopo — UI mostra 'outros'."""
    assert _mapear_distribuidor("SAFRA / SANTANDER") == []


# ============================================================
# estimar_taxa
# ============================================================


def test_estimar_taxa_ipca_retorna_spread_real(snap: MacroSnapshotBCB):
    """Para IPCA+, taxa = spread real em pp, unidade '%'."""
    taxa, unidade = estimar_taxa("CRI", "IPCA+", snap.cdi_anualizado, snap.ipca_12m)
    assert unidade == "%"
    assert 0.5 <= taxa <= 1.2  # spread real típico de CRI IPCA+


def test_estimar_taxa_cdi_retorna_percentual_cdi(snap: MacroSnapshotBCB):
    """Para CDI, taxa = % CDI equivalente, unidade '% CDI'."""
    taxa, unidade = estimar_taxa("Debênture", "CDI", snap.cdi_anualizado, snap.ipca_12m)
    assert unidade == "% CDI"
    assert taxa > 100  # CDI + spread positivo → > 100% CDI
    assert taxa < 130


def test_estimar_taxa_cdi_zerado_devolve_100pct():
    """Edge case: CDI nulo → devolve 100% CDI (não divide por zero)."""
    taxa, unidade = estimar_taxa("Debênture", "CDI", 0.0, 4.87)
    assert (taxa, unidade) == (100.0, "% CDI")


def test_estimar_taxa_debenture_incentivada_spread_conservador(snap: MacroSnapshotBCB):
    """Debêntures incentivadas têm spread real médio mais baixo (Lei 12.431)."""
    taxa_inc, _ = estimar_taxa("Debênture Incentivada", "IPCA+", snap.cdi_anualizado, snap.ipca_12m)
    taxa_cri, _ = estimar_taxa("CRI", "IPCA+", snap.cdi_anualizado, snap.ipca_12m)
    assert taxa_inc < taxa_cri  # incentivada < CRI por construção


# ============================================================
# mapear (end-to-end)
# ============================================================


def test_mapear_oferta_estrutural_real_taxa_estimada(snap: MacroSnapshotBCB):
    oferta = mapear(_cvm(numero="2026-99999", emissor="ENGIE", incentivada=True), snap, hoje=date(2026, 5, 18))
    assert oferta is not None
    # ID derivado do número de requerimento
    assert oferta.id == "CVM-2026-99999"
    # Estrutura real
    assert oferta.emissor == "ENGIE"
    assert oferta.tipo == "Debênture Incentivada"
    assert oferta.distribuidor == ["BTG"]
    # Heurística aplicada
    assert oferta.indexador == "IPCA+"
    assert oferta.taxa_estimada is True
    # B7 — prazo_label coerente com prazo_meses (Deb. Incentivada=84m=7a).
    assert oferta.prazo_label == "~7a (estimado)"
    assert oferta.prazo_meses == 84
    # Janela vinda das datas reais da CVM
    assert oferta.janela_inicio == date(2026, 5, 10)
    assert oferta.janela_fim == date(2026, 5, 25)


def test_mapear_fidc_gera_oferta(snap: MacroSnapshotBCB):
    """FIDC agora vira Oferta no schema RF: indexador CDI default, prazo
    mediano 60m, taxa estimada (sobrescrita pelo prospecto via D22h)."""
    o = mapear(_cvm(valor_mob="Cotas de FIDC"), snap, hoje=date(2026, 5, 18))
    assert o is not None
    assert o.tipo == "FIDC"
    assert o.indexador == "CDI"
    assert o.prazo_meses == 60
    assert o.taxa_estimada is True  # vira False quando D22h extrai


def test_mapear_notas_comerciais_gera_oferta(snap: MacroSnapshotBCB):
    """NC agora vira Oferta no schema RF: prazo curto (24m mediano)."""
    o = mapear(_cvm(valor_mob="Notas Comerciais"), snap, hoje=date(2026, 5, 18))
    assert o is not None
    assert o.tipo == "NC"
    assert o.indexador == "CDI"
    assert o.prazo_meses == 24


def test_mapear_indexador_padrao_por_tipo(snap: MacroSnapshotBCB):
    """Mapping types → indexadores deve corresponder ao calibrado em INDEXADOR_PADRAO."""
    casos = [
        (_cvm(valor_mob="Debêntures", incentivada=True), "Debênture Incentivada"),
        (_cvm(valor_mob="Debêntures", incentivada=False), "Debênture"),
        (_cvm(valor_mob="CRI"), "CRI"),
        (_cvm(valor_mob="CRA"), "CRA"),
        (_cvm(valor_mob="Letras Financeiras"), "LF"),
    ]
    for cvm, tipo_esperado in casos:
        oferta = mapear(cvm, snap, hoje=date(2026, 5, 18))
        assert oferta is not None
        assert oferta.tipo == tipo_esperado
        assert oferta.indexador == INDEXADOR_PADRAO[tipo_esperado]


def test_mapear_fallback_quando_data_encerramento_ausente(snap: MacroSnapshotBCB):
    """Sem data_encerramento, janela_fim deve fallback a hoje+5d."""
    oferta = mapear(
        _cvm(data_reg=None, data_enc=None),
        snap,
        hoje=date(2026, 5, 18),
    )
    assert oferta is not None
    assert oferta.janela_inicio == date(2026, 5, 18)
    assert (oferta.janela_fim - oferta.janela_inicio).days == 5


def test_mapear_corrige_janela_invertida(snap: MacroSnapshotBCB):
    """Se data_registro > data_encerramento (dado sujo), corrigir."""
    oferta = mapear(
        _cvm(data_reg=date(2026, 6, 1), data_enc=date(2026, 5, 25)),
        snap,
        hoje=date(2026, 5, 18),
    )
    assert oferta is not None
    assert oferta.janela_inicio <= oferta.janela_fim


# ============================================================
# mapear_lote
# ============================================================


def test_mapear_lote_inclui_todos_os_tipos_do_schema(snap: MacroSnapshotBCB):
    """Pós-expansão D22h §6.2: FIDC e NC entram no schema. Lote integral
    sai do mapeador (escopo `MAPA_VALOR_MOBILIARIO`). Tipos legitimamente
    fora do schema (e.g. "BDR", "Ações", "Cotas de FII") continuam None."""
    lote = [
        _cvm(numero="1", valor_mob="Debêntures"),
        _cvm(numero="2", valor_mob="CRI"),
        _cvm(numero="3", valor_mob="Cotas de FIDC"),
        _cvm(numero="4", valor_mob="Notas Comerciais"),
        _cvm(numero="5", valor_mob="CRA"),
        _cvm(numero="6", valor_mob="BDR"),                 # ainda descartado
    ]
    out = mapear_lote(lote, snap, hoje=date(2026, 5, 18))
    assert len(out) == 5
    assert {o.tipo for o in out} == {"Debênture", "CRI", "FIDC", "NC", "CRA"}


def test_mapear_lote_preserva_ordem(snap: MacroSnapshotBCB):
    lote = [_cvm(numero=str(i), valor_mob="Debêntures") for i in range(5)]
    out = mapear_lote(lote, snap, hoje=date(2026, 5, 18))
    assert [o.id for o in out] == [f"CVM-{i}" for i in range(5)]


# ============================================================
# Garantias de schema (todas as ofertas mapeadas precisam validar Pydantic)
# ============================================================


def test_mapear_lote_resultado_satisfaz_schema_oferta(snap: MacroSnapshotBCB):
    """Cada `Oferta` produzida pelo mapper precisa passar pelos `Field(ge=...)`."""
    lote = [
        _cvm(numero="1", valor_mob="Debêntures", incentivada=True),
        _cvm(numero="2", valor_mob="CRI"),
        _cvm(numero="3", valor_mob="CRA"),
        _cvm(numero="4", valor_mob="Letras Financeiras"),
    ]
    out = mapear_lote(lote, snap, hoje=date(2026, 5, 18))
    for o in out:
        assert o.prazo_dias >= 1
        assert o.prazo_meses >= 1
        assert 0 <= o.score_oportunidade <= 100
        assert 0 <= o.urgency_score <= 100
        assert o.valor_minimo >= 0
        assert o.taxa_estimada is True
        assert o.id.startswith("CVM-")


# ============================================================
# D22b — Enriquecimento R160 (lastro, garantias, devedores, rating)
# ============================================================


def _cvm_enriquecido(**override) -> OfertaCVM:
    """Helper: OfertaCVM com todos os campos D22b preenchidos (para regressão)."""
    base = dict(
        numero_requerimento="2026-D22B",
        valor_mobiliario="Certificados de Recebíveis Imobiliários",
        nome_emissor="LEVERAGE SECURITIZADORA",
        nome_lider="BTG PACTUAL CCTVM S.A.",
        tipo_oferta="PRIMARIA",
        data_registro=date(2026, 5, 10),
        data_encerramento=date(2026, 5, 25),
        status="Em distribuição",
        em_distribuicao=True,
        tipo_lastro="Concentrado",
        descricao_lastro="3ª emissão de debêntures simples da IZP Haddock.",
        descricao_garantias="Alienação fiduciária de imóveis e cessão de recebíveis.",
        avaliador_risco="Fitch Ratings",
        devedores_coobrigados="IZP HADDOCK EMPREENDIMENTOS IMOBILIÁRIOS S.A.",
        endereco_emissor_url="https://ri.leverage.com.br/",
        destinacao_recursos="Aquisição de debêntures emitidas pela devedora.",
        agente_fiduciario="OLIVEIRA TRUST DTVM",
        custodiante="BANCO BRADESCO S.A.",
        escriturador="ITAÚ CORRETORA",
        grupo_coordenador="COORDENADOR PLENO",
    )
    base.update(override)
    return OfertaCVM(**base)


def test_mapear_propaga_campos_enriquecidos_r160(snap: MacroSnapshotBCB):
    """D22b — mapper deve copiar os campos novos do R160 para `Oferta`."""
    cvm = _cvm_enriquecido()
    oferta = mapear(cvm, snap, hoje=date(2026, 5, 18))
    assert oferta is not None
    assert oferta.tipo_lastro == "Concentrado"
    assert oferta.lastro_descricao and "IZP Haddock" in oferta.lastro_descricao
    assert oferta.garantias and "Alienação fiduciária" in oferta.garantias
    assert oferta.rating_agencia == "Fitch Ratings"
    assert oferta.devedores and "IZP HADDOCK" in oferta.devedores
    assert oferta.destinacao_recursos and "Aquisição" in oferta.destinacao_recursos
    assert oferta.agente_fiduciario == "OLIVEIRA TRUST DTVM"
    assert oferta.custodiante == "BANCO BRADESCO S.A."
    assert oferta.escriturador == "ITAÚ CORRETORA"
    assert oferta.site_emissor == "https://ri.leverage.com.br/"


def test_mapear_campos_enriquecidos_sao_none_quando_csv_vazio(snap: MacroSnapshotBCB):
    """Backward compat — ofertas sem os campos novos continuam mapeando, com None."""
    cvm = _cvm(valor_mob="Debêntures")  # fixture original sem campos D22b
    oferta = mapear(cvm, snap, hoje=date(2026, 5, 18))
    assert oferta is not None
    # Todos os campos D22b devem ficar None — não quebra o consumidor.
    for campo in (
        "tipo_lastro", "lastro_descricao", "garantias", "rating_agencia",
        "devedores", "destinacao_recursos", "agente_fiduciario",
        "custodiante", "escriturador", "site_emissor",
    ):
        assert getattr(oferta, campo) is None, f"{campo} deveria ser None quando o R160 não preenche"
