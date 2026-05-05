"""Testes unitários do motor matemático financeiro."""
from datetime import date

import pytest

from backend.core.math_engine import (
    calcular_premio_bps,
    calcular_spread,
    calcular_urgency_score,
    cdi_pct_para_tea,
    cdi_spread_para_tea,
    dias_corridos_para_uteis,
    dias_uteis_para_corridos,
    ipca_para_tea,
    normalizar_prazo_label,
    pre_para_tea,
    to_tea,
    vertice_di_por_data,
    vertice_di_por_prazo_meses,
)


# ============================================================
# Conversões TEA
# ============================================================

class TestCDIPercentual:
    def test_110_pct_cdi_a_10_5(self):
        assert cdi_pct_para_tea(110.0, cdi_anual=10.5) == 11.55

    def test_100_pct_cdi_e_identidade(self):
        assert cdi_pct_para_tea(100.0, cdi_anual=10.5) == 10.5

    def test_85_pct_cdi(self):
        # LCI/LCA típico: 85% CDI
        assert cdi_pct_para_tea(85.0, cdi_anual=10.5) == 8.925


class TestCDISpread:
    def test_cdi_mais_1_8(self):
        assert cdi_spread_para_tea(1.8, cdi_anual=10.5) == 12.3

    def test_cdi_mais_zero(self):
        assert cdi_spread_para_tea(0.0, cdi_anual=10.5) == 10.5


class TestIPCA:
    def test_ipca_mais_6_2(self):
        # (1.062)*(1.045) - 1 = 0.10979
        assert ipca_para_tea(6.20, ipca_anual=4.50) == pytest.approx(10.979, abs=0.001)

    def test_ipca_zero_real_e_apenas_inflacao(self):
        assert ipca_para_tea(0.0, ipca_anual=4.50) == pytest.approx(4.50, abs=0.001)

    def test_composicao_multiplicativa_correta(self):
        # Validação contra cálculo manual: IPCA+5% com IPCA=10%
        # (1.05)*(1.10) - 1 = 0.155 = 15.5%
        assert ipca_para_tea(5.0, ipca_anual=10.0) == pytest.approx(15.5, abs=0.001)


class TestPre:
    def test_pre_e_identidade(self):
        assert pre_para_tea(13.50) == 13.5
        assert pre_para_tea(0.0) == 0.0


class TestToTeaDispatcher:
    def test_dispatch_pre(self):
        assert to_tea("Prefixado", 13.5) == 13.5

    def test_dispatch_cdi(self):
        assert to_tea("CDI", 110.0, cdi_anual=10.5) == 11.55

    def test_dispatch_ipca(self):
        assert to_tea("IPCA+", 6.2, ipca_anual=4.5) == pytest.approx(10.979, abs=0.001)

    def test_indexador_invalido_levanta(self):
        with pytest.raises(ValueError, match="Indexador desconhecido"):
            to_tea("Bitcoin", 100.0)


# ============================================================
# Conversões de Prazo
# ============================================================

class TestPrazoConversoes:
    def test_365dc_para_252du(self):
        assert dias_corridos_para_uteis(365) == 252

    def test_180dc_para_du(self):
        # 180 * 252/365 = 124.27 → 124
        assert dias_corridos_para_uteis(180) == 124

    def test_252du_para_365dc(self):
        assert dias_uteis_para_corridos(252) == 365

    def test_round_trip_aproximacao(self):
        # Round-trip em valores múltiplos de 365 é exato
        for dc in [365, 730, 1095]:
            assert dias_uteis_para_corridos(dias_corridos_para_uteis(dc)) == dc


class TestPrazoLabel:
    @pytest.mark.parametrize("dias,esperado", [
        (30, "3 Meses"),
        (90, "3 Meses"),
        (91, "6 Meses"),
        (180, "6 Meses"),
        (360, "1 Ano"),
        (720, "2 Anos"),
        (1080, "3 Anos"),
        (1800, "5 Anos"),
        (2520, "7 Anos"),
        (3650, "+7 Anos"),
    ])
    def test_label_canonico(self, dias, esperado):
        assert normalizar_prazo_label(dias) == esperado


# ============================================================
# Vértices DI
# ============================================================

class TestVerticeDI:
    def test_janeiro_2026(self):
        assert vertice_di_por_data(date(2026, 1, 15)) == "DI1F26"

    def test_junho_2027(self):
        assert vertice_di_por_data(date(2027, 6, 30)) == "DI1M27"

    def test_dezembro_2030(self):
        assert vertice_di_por_data(date(2030, 12, 1)) == "DI1Z30"

    def test_por_prazo_meses_12(self):
        assert vertice_di_por_prazo_meses(12, hoje=date(2026, 5, 4)) == "DI1K27"

    def test_por_prazo_meses_zero(self):
        # 0 meses = mês corrente
        assert vertice_di_por_prazo_meses(0, hoje=date(2026, 5, 4)) == "DI1K26"

    def test_por_prazo_meses_atravessa_ano(self):
        # Maio + 9 meses = Fevereiro do ano seguinte
        assert vertice_di_por_prazo_meses(9, hoje=date(2026, 5, 4)) == "DI1G27"


# ============================================================
# Spreads e prêmios
# ============================================================

class TestSpread:
    def test_spread_positivo(self):
        assert calcular_spread(13.5, 11.2) == 2.3

    def test_spread_negativo(self):
        assert calcular_spread(11.0, 13.0) == -2.0


class TestPremioBps:
    def test_agio_40_bps(self):
        assert calcular_premio_bps(6.20, 5.80) == 40

    def test_desconto_50_bps(self):
        assert calcular_premio_bps(13.0, 13.5) == -50

    def test_alinhado_zero_bps(self):
        assert calcular_premio_bps(10.0, 10.0) == 0


# ============================================================
# Urgency Score (Diferencial 3)
# ============================================================

class TestUrgencyScore:
    def test_janela_4_dias_score_90(self):
        # dias_restantes=4, urgencia_tempo=100-4*100/14=71.43, score=0.5*71.43+0.5*90=80.71
        u = calcular_urgency_score(date(2026, 5, 8), 90, hoje=date(2026, 5, 4))
        assert u == 80.7

    def test_janela_amanha_score_alto(self):
        u = calcular_urgency_score(date(2026, 5, 5), 90, hoje=date(2026, 5, 4))
        assert u == 91.4

    def test_janela_no_limite_zero_dias(self):
        # Hoje = janela_fim → urgência tempo máxima
        u = calcular_urgency_score(date(2026, 5, 4), 50, hoje=date(2026, 5, 4))
        # urgencia_tempo = 100, score = 0.5*100 + 0.5*50 = 75
        assert u == 75.0

    def test_janela_passada_zera_componente_temporal(self):
        u = calcular_urgency_score(date(2026, 5, 1), 50, hoje=date(2026, 5, 4))
        # dias_restantes = 0, urgencia_tempo = 100, score = 75
        assert u == 75.0

    def test_score_nunca_excede_100(self):
        u = calcular_urgency_score(date(2026, 5, 4), 100, hoje=date(2026, 5, 4))
        assert u == 100.0
