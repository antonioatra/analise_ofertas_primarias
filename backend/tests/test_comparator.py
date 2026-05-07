"""Testes do comparador head-to-head (Diferencial 7)."""
from datetime import date

import pytest

from backend.core.comparator import comparar_ofertas
from backend.core.models import Lastro, Oferta


def _oferta_base(**overrides):
    base = dict(
        id="OF-TEST",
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


class TestEstrutura:
    def test_8_criterios_sempre(self):
        a = _oferta_base(id="OF-A")
        b = _oferta_base(id="OF-B")
        c = comparar_ofertas(a, b)
        assert len(c.criterios) == 8
        nomes = {c.criterio for c in c.criterios}
        assert "Taxa Efetiva Anual (TEA)" in nomes
        assert "Score de Oportunidade" in nomes
        assert "Rating de Crédito" in nomes
        assert "Qualidade do Lastro" in nomes
        assert "Prêmio Primário ↔ Secundário" in nomes
        assert "Janela de Reserva (urgência)" in nomes
        assert "Valor Mínimo" in nomes
        assert "Incentivo Fiscal (IR PF)" in nomes

    def test_score_total_entre_0_e_100(self):
        a = _oferta_base(id="OF-A")
        b = _oferta_base(id="OF-B")
        c = comparar_ofertas(a, b)
        assert 0 <= c.score_a <= 100
        assert 0 <= c.score_b <= 100


class TestVencedor:
    def test_a_vence_com_tea_maior_e_score_maior(self):
        a = _oferta_base(id="OF-A", taxa=8.0, score_oportunidade=95.0, rating="AA+")
        b = _oferta_base(id="OF-B", taxa=5.0, score_oportunidade=55.0, rating="BBB")
        c = comparar_ofertas(a, b)
        assert c.vencedor_geral == "A"
        assert c.score_a > c.score_b

    def test_b_vence_simétrico(self):
        a = _oferta_base(id="OF-A", taxa=5.0, score_oportunidade=55.0, rating="BBB")
        b = _oferta_base(id="OF-B", taxa=8.0, score_oportunidade=95.0, rating="AA+")
        c = comparar_ofertas(a, b)
        assert c.vencedor_geral == "B"
        assert c.score_b > c.score_a

    def test_empate_quando_iguais(self):
        a = _oferta_base(id="OF-A")
        b = _oferta_base(id="OF-B")
        c = comparar_ofertas(a, b)
        assert c.vencedor_geral == "empate"
        assert abs(c.score_a - c.score_b) < 5


class TestCriterios:
    def test_lastro_ignora_quando_ambos_sem(self):
        a = _oferta_base(id="OF-A", tipo="CDB", lastro=None)
        b = _oferta_base(id="OF-B", tipo="CDB", lastro=None)
        c = comparar_ofertas(a, b)
        crit = next(c for c in c.criterios if c.criterio == "Qualidade do Lastro")
        assert crit.vencedor == "n/a"

    def test_lastro_compara_quando_um_tem(self):
        lastro_a = Lastro(
            devedor_principal="Suzano",
            concentracao_pct=100,
            setor="Papel & Celulose",
            rating_lastro="A",
            quality_score=85.0,
            explicacao="ok",
        )
        a = _oferta_base(id="OF-A", tipo="CRA", lastro=lastro_a)
        b = _oferta_base(id="OF-B", tipo="CDB", lastro=None)
        c = comparar_ofertas(a, b)
        crit = next(c for c in c.criterios if c.criterio == "Qualidade do Lastro")
        assert crit.vencedor == "A"

    def test_premio_vence_maior_bps(self):
        a = _oferta_base(id="OF-A", taxa_secundario=5.5, premio_bps=50)
        b = _oferta_base(id="OF-B", taxa_secundario=5.9, premio_bps=10)
        c = comparar_ofertas(a, b)
        crit = next(c for c in c.criterios if c.criterio == "Prêmio Primário ↔ Secundário")
        assert crit.vencedor == "A"

    def test_urgencia_vence_quem_tem_mais_tempo(self):
        # Menor urgency = mais tempo de decisão = vence
        a = _oferta_base(id="OF-A", urgency_score=30.0)
        b = _oferta_base(id="OF-B", urgency_score=85.0)
        c = comparar_ofertas(a, b)
        crit = next(c for c in c.criterios if c.criterio == "Janela de Reserva (urgência)")
        assert crit.vencedor == "A"

    def test_incentivo_fiscal_isenta_vence(self):
        a = _oferta_base(id="OF-A", tipo="Debênture Incentivada")  # isenta
        b = _oferta_base(id="OF-B", tipo="Debênture")              # tributada
        c = comparar_ofertas(a, b)
        crit = next(c for c in c.criterios if c.criterio == "Incentivo Fiscal (IR PF)")
        assert crit.vencedor == "A"

    def test_rating_AAA_vence_BBB(self):
        a = _oferta_base(id="OF-A", rating="AAA")
        b = _oferta_base(id="OF-B", rating="BBB")
        c = comparar_ofertas(a, b)
        crit = next(c for c in c.criterios if c.criterio == "Rating de Crédito")
        assert crit.vencedor == "A"


class TestAlertas:
    def test_alerta_quando_tipos_diferentes(self):
        a = _oferta_base(id="OF-A", tipo="CRA")
        b = _oferta_base(id="OF-B", tipo="CDB")
        c = comparar_ofertas(a, b)
        assert c.alerta_compatibilidade is not None
        assert "tipos diferentes" in c.alerta_compatibilidade.lower()

    def test_alerta_quando_prazos_muito_distintos(self):
        a = _oferta_base(id="OF-A", prazo_meses=6)
        b = _oferta_base(id="OF-B", prazo_meses=84)
        c = comparar_ofertas(a, b)
        assert c.alerta_compatibilidade is not None
        assert "prazo" in c.alerta_compatibilidade.lower()

    def test_sem_alerta_quando_compativeis(self):
        a = _oferta_base(id="OF-A", prazo_meses=24)
        b = _oferta_base(id="OF-B", prazo_meses=36)
        c = comparar_ofertas(a, b)
        assert c.alerta_compatibilidade is None


class TestSintese:
    def test_sintese_menciona_vencedor(self):
        a = _oferta_base(id="OF-A", emissor="Eletrobras", taxa=8.0, score_oportunidade=95.0, rating="AAA")
        b = _oferta_base(id="OF-B", emissor="Suzano", taxa=5.0, score_oportunidade=55.0, rating="BBB")
        c = comparar_ofertas(a, b)
        # vencedor é A (Eletrobras)
        assert "Eletrobras" in c.sintese

    def test_recomendacoes_distinguem_perfis(self):
        a = _oferta_base(id="OF-A", emissor="A", rating="AAA", taxa=5.0, score_oportunidade=55.0)
        b = _oferta_base(id="OF-B", emissor="B", rating="BB", taxa=10.0, score_oportunidade=95.0)
        c = comparar_ofertas(a, b)
        # Conservador prefere A (rating melhor); arrojado prefere B (TEA + score)
        assert "A" in c.recomendacao_conservador or "rating" in c.recomendacao_conservador.lower()
        assert "B" in c.recomendacao_arrojado or "score" in c.recomendacao_arrojado.lower()
