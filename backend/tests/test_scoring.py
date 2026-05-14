"""Testes determinísticos do scoring v2 (D13).

Cobertura:
- Funções estatísticas de `distribuicoes.py` (percentile_rank, confianca_de, …).
- Payload v2 completo em cada critério (CriterioScore com fonte_url, amostra,
  data_coleta, confianca, expressao).
- Variante RF preserva semântica do comparator legado.
- Variante RV: 6 critérios em Follow-on (com cotação + capital), 4 em IPO puro.
- Variante FII: 5 critérios; degradação consciente quando gestora não está no
  R160 36m (flag_curado=True, score neutro, confianca=baixa).
- Renormalização de pesos quando critério N/A sai do denominador.
"""
from __future__ import annotations

from datetime import date

import pytest

from backend.core.distribuicoes import (
    confianca_de,
    desvio_padrao,
    magnitude_anomalia,
    media,
    percentile_rank,
    score_1_5_de_percentil,
    score_1_5_sigmoide,
    score_por_bandas,
    z_score,
)
from backend.core.models import EmissaoFII, Oferta, OfertaRV
from backend.core.scoring import (
    PESOS_FII,
    PESOS_RV,
    comparar_ofertas,
)


# ============================================================
# Fixtures
# ============================================================

def _oferta_rf(**overrides) -> Oferta:
    base = dict(
        id="OF-RF",
        instituicao="Test",
        emissor="Test",
        distribuidor=["BTG"],
        produto="Debênture Inc.",
        tipo="Debênture Incentivada",
        indexador="IPCA+",
        taxa=6.0,
        unidade="%",
        prazo_dias=720,
        prazo_label="2 Anos",
        prazo_meses=24,
        perfil_risco="Moderado",
        rating="AA",
        spread_vs_media=0.0,
        delta_24h=0.0,
        score_oportunidade=70.0,
        veredito="Morna",
        validade_horas=48,
        janela_inicio=date(2026, 5, 4),
        janela_fim=date(2026, 5, 10),
        urgency_score=50.0,
        lastro=None,
        taxa_secundario=None,
        premio_bps=None,
        valor_minimo=1000.0,
    )
    base.update(overrides)
    return Oferta(**base)


def _oferta_rv(**overrides) -> OfertaRV:
    base = dict(
        id="OF-RV",
        emissor="EmpresaX",
        cnpj="11.111.111/0001-11",
        ticker="XXXX3",
        tipo_valor_mobiliario="Ações",
        tipo_oferta="Follow-on",
        setor="Materials",
        coordenador_lider="BTG Pactual",
        cnpj_coordenador_lider="30.306.294/0001-45",
        demais_coordenadores=["XP Investimentos"],
        numero_acoes_ofertadas=10_000_000,
        preco_minimo=20.0,
        preco_maximo=24.0,
        valor_total_ofertado=500_000_000,
        valor_minimo_aplicacao=100.0,
        lockup_meses=6,
        qtd_acoes_existentes=100_000_000,
        data_inicio=date(2026, 5, 1),
        data_fim=date(2026, 5, 20),
        status="Em distribuição",
        cotacao_atual=22.5,
        listada=True,
        fonte="cvm_real",
    )
    base.update(overrides)
    return OfertaRV(**base)


def _emissao_fii(**overrides) -> EmissaoFII:
    base = dict(
        id="FII-001",
        nome_fundo="FII Alpha",
        ticker="ALFA11",
        gestora="Gestora Alpha",
        cnpj_gestora="22.222.222/0001-22",
        administrador="Admin Alpha",
        volume_total=300_000_000,
        preco_emissao=100.0,
        quantidade_cotas=3_000_000,
        vp_cota_atual=102.0,
        cotacao_atual=98.0,
        numero_emissao=3,
        taxa_administracao_pct=1.0,
        custo_estruturacao=5_000_000,
        custo_distribuicao=10_000_000,
        data_inicio=date(2026, 5, 1),
        data_fim=date(2026, 5, 30),
        status="Em distribuição",
        fonte="curado",
    )
    base.update(overrides)
    return EmissaoFII(**base)


def _distribuicoes_rv() -> dict:
    """Fixture de distribuições históricas para variante RV."""
    return {
        # 25 IPOs/FO de 24m — N≥20 → confianca alta para tamanho
        "volume_ofertas_24m": [
            100e6, 200e6, 250e6, 300e6, 350e6, 400e6, 450e6, 500e6,
            600e6, 700e6, 800e6, 900e6, 1000e6, 1200e6, 1500e6,
            1800e6, 2000e6, 2200e6, 2500e6, 3000e6,
            150e6, 280e6, 420e6, 650e6, 1100e6,
        ],
        # Volume coordenado YTD por CNPJ
        "volume_coordenador_ytd": {
            "30.306.294/0001-45": 8000e6,   # BTG
            "10.000.000/0001-00": 4000e6,
            "20.000.000/0001-00": 2000e6,
            "XP Investimentos": 6000e6,
            "Itaú BBA": 5000e6,
        },
        "excess_return_setor": {
            "Materials": [0.02, 0.04, -0.01, 0.03, 0.05],
            "Financials": [-0.02, -0.01, 0.00, 0.01, 0.02],
        },
        "excess_return_ibov": [0.0] * 25,
    }


def _distribuicoes_fii() -> dict:
    """Fixture de distribuições históricas para variante FII Emissão."""
    return {
        "volume_fii_24m": [100e6, 200e6, 300e6, 400e6, 500e6, 600e6, 700e6, 800e6, 1000e6, 1200e6] * 3,
        "gestora_perfis_36m": {
            "22.222.222/0001-22": {"volume": 1800e6, "n_emissoes": 6, "taxa_conclusao": 0.95},
            "33.333.333/0001-33": {"volume": 900e6, "n_emissoes": 3, "taxa_conclusao": 0.85},
            "44.444.444/0001-44": {"volume": 400e6, "n_emissoes": 2, "taxa_conclusao": 0.70},
            "55.555.555/0001-55": {"volume": 2500e6, "n_emissoes": 9, "taxa_conclusao": 0.98},
            "66.666.666/0001-66": {"volume": 150e6, "n_emissoes": 1, "taxa_conclusao": 0.80},
        },
        "taxa_adm_fii_ativos": [0.5, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3, 1.5, 1.8] * 3,
    }


# ============================================================
# Testes de distribuicoes.py (camada estatística pura)
# ============================================================

class TestDistribuicoes:
    def test_percentile_rank_vazia_neutro(self):
        assert percentile_rank(100, []) == 0.5

    def test_percentile_rank_mediana(self):
        # 100 está exatamente no meio
        assert percentile_rank(100, [0, 50, 100, 150, 200]) == pytest.approx(0.5)

    def test_percentile_rank_acima_de_todos(self):
        assert percentile_rank(999, [0, 50, 100, 150, 200]) == 1.0

    def test_percentile_rank_abaixo_de_todos(self):
        assert percentile_rank(-999, [0, 50, 100, 150, 200]) == 0.0

    def test_media_e_std(self):
        assert media([1, 2, 3, 4, 5]) == 3.0
        # std amostral (ddof=1) de [1..5] ≈ 1.5811
        assert desvio_padrao([1, 2, 3, 4, 5]) == pytest.approx(1.5811, abs=1e-3)

    def test_std_unitaria_eh_zero(self):
        assert desvio_padrao([42]) == 0.0
        assert desvio_padrao([]) == 0.0

    def test_z_score_ok(self):
        z = z_score(7, [1, 2, 3, 4, 5])
        assert z is not None
        assert z > 0

    def test_z_score_std_zero_eh_none(self):
        assert z_score(5, [5, 5, 5]) is None

    def test_confianca_baixa_n_pequeno(self):
        assert confianca_de(3, 365) == "baixa"

    def test_confianca_baixa_janela_curta(self):
        assert confianca_de(50, 30) == "baixa"

    def test_confianca_media(self):
        assert confianca_de(10, 365) == "media"

    def test_confianca_alta(self):
        assert confianca_de(25, 730) == "alta"

    def test_score_1_5_extremos(self):
        assert score_1_5_de_percentil(0.0) == 1.0
        assert score_1_5_de_percentil(1.0) == 5.0
        assert score_1_5_de_percentil(0.5) == 3.0

    def test_score_1_5_sigmoide_centro_neutro(self):
        assert score_1_5_sigmoide(0.0, centro=0.0, escala=1.0) == pytest.approx(3.0)

    def test_score_por_bandas(self):
        bandas = [(0.0, 0.1, 5.0), (0.1, 0.2, 3.0), (0.2, 1e9, 1.0)]
        assert score_por_bandas(0.05, bandas, default=3.0) == 5.0
        assert score_por_bandas(0.15, bandas, default=3.0) == 3.0
        assert score_por_bandas(0.5, bandas, default=3.0) == 1.0

    def test_magnitude_anomalia_thresholds(self):
        assert magnitude_anomalia(2.5) == "moderada"
        assert magnitude_anomalia(-3.2) == "forte"
        assert magnitude_anomalia(4.5) == "extrema"


# ============================================================
# Testes da variante RF (preserva comparator legado)
# ============================================================

class TestVarianteRF:
    def test_estrutura_8_criterios(self):
        a = _oferta_rf(id="OF-A")
        b = _oferta_rf(id="OF-B")
        c = comparar_ofertas(a, b, tipo="rf")
        assert c.tipo == "rf"
        assert len(c.criterios) == 8

    def test_payload_completo_em_todos_criterios(self):
        a = _oferta_rf(id="OF-A")
        b = _oferta_rf(id="OF-B")
        c = comparar_ofertas(a, b, tipo="rf")
        for crit in c.criterios:
            assert crit.criterio
            assert crit.fonte_url.startswith(("http", "prospecto"))
            assert crit.data_coleta  # ISO timestamp
            assert crit.amostra >= 1
            assert crit.confianca in ("baixa", "media", "alta")
            assert 0 <= crit.peso <= 1

    def test_rf_preserva_vencedor_do_comparator(self):
        """Mesma asserção do test_comparator.py para garantir paridade semântica."""
        a = _oferta_rf(id="OF-A", taxa=8.0, score_oportunidade=95.0, rating="AAA")
        b = _oferta_rf(id="OF-B", taxa=5.0, score_oportunidade=55.0, rating="BBB")
        c = comparar_ofertas(a, b, tipo="rf")
        assert c.vencedor_geral == "A"

    def test_rf_exige_oferta(self):
        rv_a = _oferta_rv(id="X")
        rv_b = _oferta_rv(id="Y")
        with pytest.raises(TypeError):
            comparar_ofertas(rv_a, rv_b, tipo="rf")


# ============================================================
# Testes da variante RV (IPO/Follow-on, 6 critérios)
# ============================================================

class TestVarianteRV:
    def test_follow_on_completo_tem_7_subitens(self):
        """Follow-on: 5 critérios base + desconto + diluicao = 7 sub-itens.

        Manual §3 conta 6 critérios conceituais, com 'desconto/diluição' como
        critério dual; a impl explode em 2 payloads (fonte+fórmula próprias),
        cada um com peso 0.125 (somando 0.25).
        """
        a = _oferta_rv(id="OF-A")
        b = _oferta_rv(id="OF-B")
        c = comparar_ofertas(a, b, tipo="rv", distribuicoes=_distribuicoes_rv())
        assert c.tipo == "rv"
        assert len(c.criterios) == 7
        nomes = {x.criterio for x in c.criterios}
        assert nomes == {
            "tamanho_normalizado",
            "score_coordenador",
            "amplitude_faixa_preco",
            "lockup_controladores",
            "excess_return_setor_12m",
            "desconto_vs_tela",
            "diluicao",
        }

    def test_ipo_puro_renormaliza(self):
        """IPO puro: sem cotação D-1 + sem capital existente → 5 critérios."""
        a = _oferta_rv(
            id="OF-A", tipo_oferta="IPO", cotacao_atual=None,
            qtd_acoes_existentes=None, listada=False,
        )
        b = _oferta_rv(
            id="OF-B", tipo_oferta="IPO", cotacao_atual=None,
            qtd_acoes_existentes=None, listada=False,
        )
        c = comparar_ofertas(a, b, tipo="rv", distribuicoes=_distribuicoes_rv())
        assert len(c.criterios) == 5
        nomes = {x.criterio for x in c.criterios}
        assert nomes == {
            "tamanho_normalizado",
            "score_coordenador",
            "amplitude_faixa_preco",
            "lockup_controladores",
            "excess_return_setor_12m",
        }
        # score válido em [0, 100]
        assert 0 <= c.score_a <= 100
        assert 0 <= c.score_b <= 100

    def test_tamanho_payload(self):
        a = _oferta_rv(id="OF-A", valor_total_ofertado=2_500_000_000)  # topo
        b = _oferta_rv(id="OF-B", valor_total_ofertado=150_000_000)    # piso
        c = comparar_ofertas(a, b, tipo="rv", distribuicoes=_distribuicoes_rv())
        tam = next(x for x in c.criterios if x.criterio == "tamanho_normalizado")
        assert tam.vencedor == "A"
        assert tam.confianca == "alta"  # N=25 ≥ 20 e 24m
        assert tam.amostra == 25
        assert "percentile_rank" in tam.expressao

    def test_coordenador_desconhecido_flag_curado(self):
        a = _oferta_rv(
            id="OF-A",
            coordenador_lider="Banco Estreante",
            cnpj_coordenador_lider="99.999.999/0001-99",
            demais_coordenadores=[],
        )
        b = _oferta_rv(id="OF-B")
        c = comparar_ofertas(a, b, tipo="rv", distribuicoes=_distribuicoes_rv())
        coord = next(x for x in c.criterios if x.criterio == "score_coordenador")
        assert coord.flag_curado is True
        assert coord.confianca == "baixa"

    def test_amplitude_estreita_vence(self):
        a = _oferta_rv(id="OF-A", preco_minimo=20.0, preco_maximo=21.0)  # 5%
        b = _oferta_rv(id="OF-B", preco_minimo=20.0, preco_maximo=30.0)  # 40%
        c = comparar_ofertas(a, b, tipo="rv", distribuicoes=_distribuicoes_rv())
        amp = next(x for x in c.criterios if x.criterio == "amplitude_faixa_preco")
        assert amp.vencedor == "A"

    def test_lockup_longo_vence(self):
        a = _oferta_rv(id="OF-A", lockup_meses=12)
        b = _oferta_rv(id="OF-B", lockup_meses=2)
        c = comparar_ofertas(a, b, tipo="rv", distribuicoes=_distribuicoes_rv())
        lock = next(x for x in c.criterios if x.criterio == "lockup_controladores")
        assert lock.vencedor == "A"

    def test_excess_return_fallback_ibov(self):
        a = _oferta_rv(id="OF-A", setor="Setor Inexistente")
        b = _oferta_rv(id="OF-B", setor=None)
        c = comparar_ofertas(a, b, tipo="rv", distribuicoes=_distribuicoes_rv())
        er = next(x for x in c.criterios if x.criterio == "excess_return_setor_12m")
        assert er.flag_curado is True  # ambos usaram fallback IBOV

    def test_desconto_vs_tela_zona_doce(self):
        # A com desconto 5% (zona doce), B com prêmio
        a = _oferta_rv(id="OF-A", cotacao_atual=23.0, preco_minimo=20.0, preco_maximo=24.0)  # mid=22, desc≈4.3%
        b = _oferta_rv(id="OF-B", cotacao_atual=20.0, preco_minimo=22.0, preco_maximo=26.0)  # mid=24, prêmio
        c = comparar_ofertas(a, b, tipo="rv", distribuicoes=_distribuicoes_rv())
        desc = next((x for x in c.criterios if x.criterio == "desconto_vs_tela"), None)
        assert desc is not None
        assert desc.vencedor == "A"


# ============================================================
# Testes da variante FII Emissão (5 critérios)
# ============================================================

class TestVarianteFII:
    def test_fii_listado_tem_5_criterios(self):
        """Emissão de FII já listado tem premio_vp; 5 critérios totais."""
        a = _emissao_fii(id="FII-A")
        b = _emissao_fii(id="FII-B")
        c = comparar_ofertas(a, b, tipo="fii_emissao", distribuicoes=_distribuicoes_fii())
        assert c.tipo == "fii_emissao"
        assert len(c.criterios) == 5
        nomes = {x.criterio for x in c.criterios}
        assert nomes == {
            "tamanho_emissao_fii",
            "score_gestora_fii",
            "taxa_administracao_fii",
            "premio_desconto_vp",
            "custos_distribuicao_fii",
        }

    def test_fii_primeira_emissao_renormaliza(self):
        """Primeira emissão (sem VP atual) → premio_vp some, 4 critérios."""
        a = _emissao_fii(id="FII-A", ticker=None, vp_cota_atual=None, numero_emissao=1)
        b = _emissao_fii(id="FII-B")
        c = comparar_ofertas(a, b, tipo="fii_emissao", distribuicoes=_distribuicoes_fii())
        nomes = {x.criterio for x in c.criterios}
        assert "premio_desconto_vp" not in nomes
        assert len(c.criterios) == 4

    def test_gestora_desconhecida_neutro(self):
        a = _emissao_fii(
            id="FII-A",
            gestora="Gestora Estreante",
            cnpj_gestora="99.999.999/0001-99",
        )
        b = _emissao_fii(id="FII-B")
        c = comparar_ofertas(a, b, tipo="fii_emissao", distribuicoes=_distribuicoes_fii())
        gest = next(x for x in c.criterios if x.criterio == "score_gestora_fii")
        assert gest.flag_curado is True
        assert gest.confianca == "baixa"

    def test_taxa_adm_baixa_vence(self):
        a = _emissao_fii(id="FII-A", taxa_administracao_pct=0.6)   # bem baixa
        b = _emissao_fii(id="FII-B", taxa_administracao_pct=1.8)   # alta
        c = comparar_ofertas(a, b, tipo="fii_emissao", distribuicoes=_distribuicoes_fii())
        ta = next(x for x in c.criterios if x.criterio == "taxa_administracao_fii")
        assert ta.vencedor == "A"

    def test_desconto_vp_vence(self):
        a = _emissao_fii(id="FII-A", preco_emissao=90.0, vp_cota_atual=100.0)   # -10%
        b = _emissao_fii(id="FII-B", preco_emissao=110.0, vp_cota_atual=100.0)  # +10%
        c = comparar_ofertas(a, b, tipo="fii_emissao", distribuicoes=_distribuicoes_fii())
        pv = next(x for x in c.criterios if x.criterio == "premio_desconto_vp")
        assert pv.vencedor == "A"

    def test_custos_baixos_vencem(self):
        a = _emissao_fii(
            id="FII-A", volume_total=300e6,
            custo_estruturacao=3e6, custo_distribuicao=4e6,  # 2.3%
        )
        b = _emissao_fii(
            id="FII-B", volume_total=300e6,
            custo_estruturacao=10e6, custo_distribuicao=15e6,  # 8.3%
        )
        c = comparar_ofertas(a, b, tipo="fii_emissao", distribuicoes=_distribuicoes_fii())
        cu = next(x for x in c.criterios if x.criterio == "custos_distribuicao_fii")
        assert cu.vencedor == "A"


# ============================================================
# Renormalização & consolidação
# ============================================================

class TestConsolidacao:
    def test_score_total_entre_0_e_100(self):
        a = _oferta_rv(id="OF-A")
        b = _oferta_rv(id="OF-B")
        c = comparar_ofertas(a, b, tipo="rv", distribuicoes=_distribuicoes_rv())
        assert 0 <= c.score_a <= 100
        assert 0 <= c.score_b <= 100

    def test_empate_quando_iguais(self):
        a = _oferta_rv(id="OF-A")
        b = _oferta_rv(id="OF-B")  # mesmos valores
        c = comparar_ofertas(a, b, tipo="rv", distribuicoes=_distribuicoes_rv())
        assert c.vencedor_geral == "empate"

    def test_renormalizacao_pesos_quando_premio_vp_na(self):
        """Sem premio_vp, os 4 pesos restantes devem somar 1.0 implicitamente.

        Garantido por `peso_total = sum(pesos com vencedor != n/a)`. Aqui só
        validamos que o score continua coerente.
        """
        a = _emissao_fii(id="FII-A", vp_cota_atual=None, numero_emissao=1, ticker=None)
        b = _emissao_fii(id="FII-B", vp_cota_atual=None, numero_emissao=1, ticker=None)
        c = comparar_ofertas(a, b, tipo="fii_emissao", distribuicoes=_distribuicoes_fii())
        # Pesos remanescentes (sem premio_vp) = 0.15+0.25+0.25+0.15 = 0.80
        peso_total = sum(x.peso for x in c.criterios if x.vencedor != "n/a")
        assert peso_total == pytest.approx(
            PESOS_FII["tamanho"] + PESOS_FII["gestora"] + PESOS_FII["taxa_adm"] + PESOS_FII["custos"]
        )

    def test_sintese_menciona_ambos(self):
        a = _oferta_rv(id="OF-A", emissor="EmpresaA", valor_total_ofertado=2_500_000_000)
        b = _oferta_rv(id="OF-B", emissor="EmpresaB", valor_total_ofertado=150_000_000)
        c = comparar_ofertas(a, b, tipo="rv", distribuicoes=_distribuicoes_rv())
        assert "EmpresaA" in c.sintese
        assert "EmpresaB" in c.sintese

    def test_distribuicoes_vazias_nao_quebra(self):
        """Robustez: ausência de distribuição não derruba o scoring."""
        a = _oferta_rv(id="OF-A")
        b = _oferta_rv(id="OF-B")
        c = comparar_ofertas(a, b, tipo="rv", distribuicoes={})
        assert c.tipo == "rv"
        # Tamanho cai pra confianca=baixa (N=0)
        tam = next(x for x in c.criterios if x.criterio == "tamanho_normalizado")
        assert tam.confianca == "baixa"
        assert tam.amostra == 0

    def test_tipo_invalido_levanta(self):
        a = _oferta_rf(id="OF-A")
        b = _oferta_rf(id="OF-B")
        with pytest.raises(ValueError):
            comparar_ofertas(a, b, tipo="xyz")  # type: ignore[arg-type]


# ============================================================
# Pesos somam ~1.0 (manual §3 e §4)
# ============================================================

class TestPesos:
    def test_pesos_rv_somam_aproximadamente_1(self):
        # tamanho + coord + amplitude + lockup + excess + (desconto+diluicao)
        total = (
            PESOS_RV["tamanho"] + PESOS_RV["coordenador"] +
            PESOS_RV["amplitude_faixa"] + PESOS_RV["lockup"] +
            PESOS_RV["excess_return_setor"] +
            PESOS_RV["desconto_tela"] + PESOS_RV["diluicao"]
        )
        assert total == pytest.approx(1.0)

    def test_pesos_fii_somam_1(self):
        total = sum(PESOS_FII.values())
        assert total == pytest.approx(1.0)
