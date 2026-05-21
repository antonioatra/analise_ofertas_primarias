"""Testes do gate de qualidade pós-LLM (§4.4 do plano de extração).

Cobre os 6 casos da matriz:
- 0 erros + trecho → confidence='alta', decisao='OK'
- 0 erros sem trecho → confidence='media', decisao='OK'
- 1 erro → decisao='DESCARTAR' (caller não salva)
- 2+ erros → decisao='QUARENTENA'
- Normalização de indexador (DI → CDI, IPCA → IPCA+)
- Mutex spread_pp ↔ percentual_cdi
"""
from __future__ import annotations

from backend.core.prospecto_schemas import TermosEmissaoFII, TermosOfertaRF
from backend.core.prospecto_validador import validar


# ============================================================
# RF — caminho feliz
# ============================================================

def test_rf_extracao_perfeita_vira_alta_com_trecho():
    t = TermosOfertaRF(
        indexador="CDI",
        spread_pp=1.80,
        prazo_meses=84,
        pagina_da_taxa=42,
        trecho_da_taxa="remuneração equivalente a CDI + 1,80% a.a.",
    )
    r = validar(t, "rf")
    assert r.erros == []
    assert r.decisao == "OK"
    assert r.confidence(tem_trecho=True) == "alta"
    assert r.indexador_normalizado == "CDI"


def test_rf_extracao_sem_trecho_vira_media():
    t = TermosOfertaRF(indexador="IPCA+", spread_pp=0.85, prazo_meses=120)
    r = validar(t, "rf")
    assert r.erros == []
    assert r.confidence(tem_trecho=False) == "media"


def test_rf_prefixado_com_taxa_passa():
    t = TermosOfertaRF(indexador="Prefixado", taxa_prefixada_pct=12.5, prazo_meses=60)
    r = validar(t, "rf")
    assert r.erros == []


# ============================================================
# RF — descarte (1 erro)
# ============================================================

def test_rf_spread_fora_do_range_descarta():
    t = TermosOfertaRF(indexador="CDI", spread_pp=99.0, prazo_meses=84)
    r = validar(t, "rf")
    assert r.n_erros == 1
    assert r.decisao == "DESCARTAR"
    assert "spread_pp fora do range" in r.erros[0]


def test_rf_percentual_cdi_fora_do_range_descarta():
    t = TermosOfertaRF(indexador="CDI", percentual_cdi=500.0, prazo_meses=84)
    r = validar(t, "rf")
    assert r.n_erros == 1
    assert r.decisao == "DESCARTAR"


def test_rf_prazo_fora_do_range_descarta():
    t = TermosOfertaRF(indexador="CDI", spread_pp=1.5, prazo_meses=600)
    r = validar(t, "rf")
    assert r.n_erros == 1
    assert "prazo_meses" in r.erros[0]


def test_rf_prefixado_sem_taxa_vai_para_quarentena():
    t = TermosOfertaRF(indexador="Prefixado", prazo_meses=60)
    r = validar(t, "rf")
    # 1 erro: 'indexador=Prefixado exige taxa_prefixada_pct'
    # + 1 erro: 'nenhum campo de remuneração preenchido'
    assert r.n_erros == 2
    assert r.decisao == "QUARENTENA"


def test_rf_sem_remuneracao_descarta():
    t = TermosOfertaRF(prazo_meses=84)  # nenhum campo de taxa
    r = validar(t, "rf")
    assert r.n_erros == 1
    assert "remuneração" in r.erros[0]


# ============================================================
# RF — quarentena (2+ erros)
# ============================================================

def test_rf_dois_erros_vira_quarentena():
    t = TermosOfertaRF(indexador="CDI", spread_pp=99.0, prazo_meses=600)
    r = validar(t, "rf")
    assert r.n_erros == 2
    assert r.decisao == "QUARENTENA"


def test_rf_mutex_spread_e_percentual_cdi_quarentena():
    # mutex viola + spread fora de range → 2 erros
    t = TermosOfertaRF(indexador="CDI", spread_pp=99.0, percentual_cdi=108.0)
    r = validar(t, "rf")
    assert r.n_erros >= 2
    assert any("preenchidos simultaneamente" in e for e in r.erros)


# ============================================================
# FII — caminho feliz
# ============================================================

def test_fii_extracao_perfeita_vira_alta():
    t = TermosEmissaoFII(
        taxa_administracao_anual_pct=1.15,
        segmento_prospecto="Tijolo - Logística",
        politica_distribuicao="mensal, 95% do lucro caixa semestral",
        pagina_da_taxa_adm=8,
        trecho_da_taxa_adm="taxa de administração de 1,15% a.a.",
    )
    r = validar(t, "fii")
    assert r.erros == []
    assert r.decisao == "OK"
    assert r.confidence(tem_trecho=True) == "alta"


def test_fii_sem_termos_principais_descarta():
    t = TermosEmissaoFII(ticket_minimo_brl=1000.0)  # só ticket, sem taxa/segmento/polit
    r = validar(t, "fii")
    assert r.n_erros == 1
    assert r.decisao == "DESCARTAR"


def test_fii_taxa_adm_fora_do_range_descarta():
    t = TermosEmissaoFII(
        taxa_administracao_anual_pct=99.0,
        segmento_prospecto="Tijolo - Logística",
    )
    r = validar(t, "fii")
    assert r.n_erros == 1


def test_fii_custo_negativo_vira_aviso_nao_erro():
    t = TermosEmissaoFII(
        taxa_administracao_anual_pct=1.0,
        custo_estruturacao_brl=-100.0,
    )
    r = validar(t, "fii")
    assert r.n_erros == 0
    assert len(r.avisos) == 1
    assert r.decisao == "OK"
