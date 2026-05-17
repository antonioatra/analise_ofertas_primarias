"""Testes da Camada 3 (D14.5) — composição score+anomaly → Oportunidade.

Cobre:
- Regra `anomaly AND (score≥mediana OR residual_explicável)`.
- Anomalia com `confianca: baixa` vira indicativa, não acionável.
- Residual com z<0 não é "explicável" (informação privada negativa).
- Sem anomalia → sem oportunidade.
- Ordenação: acionáveis primeiro, depois magnitude, depois score.
- Mediana por tipo com fallback quando N<2 no tipo.
"""
from __future__ import annotations

from datetime import date

from backend.core.anomaly import FATOR_RESIDUAL
from backend.core.models import AnomalyFlag, Oferta, XAIDriver
from backend.core.opportunity import compor_oportunidades, detectar_oportunidades


# ============================================================
# Fixtures
# ============================================================

def _oferta(id_: str, *, score: float = 70.0, **overrides) -> Oferta:
    base = dict(
        id=id_,
        instituicao="EmissorX",
        emissor="EmissorX",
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
        score_oportunidade=score,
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


def _drivers(residual_signed: float) -> list[XAIDriver]:
    if residual_signed >= 0:
        residual = XAIDriver(fator=FATOR_RESIDUAL, impacto=residual_signed, tipo="adicao", explicacao="")
    else:
        residual = XAIDriver(fator=FATOR_RESIDUAL, impacto=-residual_signed, tipo="subtracao", explicacao="")
    return [
        XAIDriver(fator="Curva DI base", impacto=10.5, tipo="base", explicacao=""),
        XAIDriver(fator="Prêmio de crédito (AA)", impacto=0.3, tipo="adicao", explicacao=""),
        residual,
    ]


def _dist_aa(n: int = 20) -> list[float]:
    """N≥5, std≈0.5pp — residual de 1.4pp dá z≈2.8."""
    base = [-0.7, -0.5, -0.4, -0.3, -0.2, -0.1, 0.0, 0.0, 0.1, 0.2,
            0.3, 0.4, 0.5, 0.6, 0.7, -0.6, 0.0, 0.1, -0.1, 0.0]
    return base[:n]


def _dist_spreads_debenture() -> list[float]:
    """N=15, std≈0.4pp — spread 1.5pp dá |z|≥2."""
    return [-0.5, -0.3, -0.2, -0.1, 0.0, 0.0, 0.1, 0.2, 0.3, 0.5,
            -0.4, 0.0, 0.1, 0.2, -0.1]


# ============================================================
# Regra core
# ============================================================

class TestRegraCore:
    def test_sem_anomalia_sem_oportunidade(self):
        ofertas = [_oferta("OF-1", score=90), _oferta("OF-2", score=50)]
        drivers = {"OF-1": _drivers(0.1), "OF-2": _drivers(0.1)}  # residual baixo
        ops = detectar_oportunidades(
            ofertas, drivers,
            distribuicoes={"residual_por_rating": {"AA": _dist_aa()}},
        )
        assert ops == []

    def test_anomalia_com_score_acima_da_mediana_vira_oportunidade(self):
        # Duas ofertas; OF-A com score alto e residual anômalo positivo
        ofertas = [
            _oferta("OF-A", score=90),
            _oferta("OF-B", score=50),
        ]
        drivers = {"OF-A": _drivers(1.4), "OF-B": _drivers(0.0)}
        ops = detectar_oportunidades(
            ofertas, drivers,
            distribuicoes={"residual_por_rating": {"AA": _dist_aa()}},
        )
        assert len(ops) == 1
        op = ops[0]
        assert op.oferta_id == "OF-A"
        assert op.motivo == "ambos"  # score_acima E residual explicável
        assert op.acionavel is True

    def test_anomalia_com_score_abaixo_da_mediana_mas_residual_explicavel(self):
        # OF-A com score baixo mas residual positivo anômalo → explicável
        ofertas = [
            _oferta("OF-A", score=40),
            _oferta("OF-B", score=80),
            _oferta("OF-C", score=85),
        ]
        drivers = {"OF-A": _drivers(1.4), "OF-B": _drivers(0.0), "OF-C": _drivers(0.0)}
        ops = detectar_oportunidades(
            ofertas, drivers,
            distribuicoes={"residual_por_rating": {"AA": _dist_aa()}},
        )
        assert len(ops) == 1
        assert ops[0].motivo == "residual_anomalo_explicavel"

    def test_residual_negativo_nao_e_explicavel(self):
        # Residual signed<0 (TEA abaixo do justo) com score baixo → não vira oportunidade
        ofertas = [
            _oferta("OF-A", score=40),
            _oferta("OF-B", score=80),
            _oferta("OF-C", score=85),
        ]
        drivers = {"OF-A": _drivers(-1.4), "OF-B": _drivers(0.0), "OF-C": _drivers(0.0)}
        ops = detectar_oportunidades(
            ofertas, drivers,
            distribuicoes={"residual_por_rating": {"AA": _dist_aa()}},
        )
        # Anomaly emite flag (z<-2) mas score<mediana E residual não explicável
        assert ops == []

    def test_residual_negativo_com_score_alto_ainda_vira_oportunidade(self):
        # Ramo OR: score ≥ mediana é suficiente (motivo='score_acima_da_mediana')
        ofertas = [
            _oferta("OF-A", score=90),
            _oferta("OF-B", score=50),
        ]
        drivers = {"OF-A": _drivers(-1.4), "OF-B": _drivers(0.0)}
        ops = detectar_oportunidades(
            ofertas, drivers,
            distribuicoes={"residual_por_rating": {"AA": _dist_aa()}},
        )
        assert len(ops) == 1
        assert ops[0].motivo == "score_acima_da_mediana"


# ============================================================
# Confiança baixa → indicativa
# ============================================================

def _flag_baixa_confianca(criterio: str = "spread_vs_tipo::Debênture", z: float = 2.3) -> AnomalyFlag:
    """Constrói AnomalyFlag com confianca=baixa direto (independente da janela viva)."""
    return AnomalyFlag(
        criterio=criterio,
        valor=1.5,
        z_score=z,
        magnitude="moderada",
        confianca="baixa",
        explicacao="Spread anômalo (amostra pequena).",
    )


class TestConfiancaBaixa:
    def test_confianca_baixa_marca_indicativa_nao_acionavel(self):
        # Flag com confianca=baixa fabricada diretamente (cobre o ramo
        # "indicativa" sem depender da janela viva do anomaly).
        oferta = _oferta("OF-A", score=90, tipo="Debênture")
        flag = _flag_baixa_confianca()
        ops = compor_oportunidades(oferta, [flag], mediana_tipo=60.0)
        assert len(ops) == 1
        assert ops[0].acionavel is False
        assert "indicativa" in ops[0].explicacao.lower()

    def test_residual_explicavel_exige_confianca_nao_baixa(self):
        # Score baixo + residual com confianca=baixa → bloqueia ambos os ramos
        # da regra (score<mediana E "explicável" exige confianca≠baixa).
        oferta = _oferta("OF-A", score=40, rating="A", tipo="Debênture")
        flag_residual_baixa = AnomalyFlag(
            criterio="residual_emissor::A",
            valor=2.0,
            z_score=2.5,
            magnitude="moderada",
            confianca="baixa",
            explicacao="Residual positivo (amostra pequena).",
        )
        ops = compor_oportunidades(oferta, [flag_residual_baixa], mediana_tipo=70.0)
        assert ops == []


# ============================================================
# Mediana por tipo
# ============================================================

class TestMedianaPorTipo:
    def test_mediana_calculada_por_tipo(self):
        # Mediana CRI = 50; OF-A é CRI score 60 → score_acima
        ofertas = [
            _oferta("OF-A", score=60, tipo="CRI"),
            _oferta("OF-B", score=40, tipo="CRI"),
            _oferta("OF-C", score=50, tipo="CRI"),
        ]
        drivers = {"OF-A": _drivers(1.4)}
        ops = detectar_oportunidades(
            ofertas, drivers,
            distribuicoes={"residual_por_rating": {"AA": _dist_aa()}},
        )
        assert len(ops) == 1
        assert ops[0].mediana_tipo == 50.0

    def test_tipo_solitario_usa_proprio_score_como_fallback(self):
        # OF-A é o único do tipo "LF" → mediana fallback = próprio score
        # Ramo "score≥mediana" sempre verdadeiro (X≥X); residual explicável também
        ofertas = [_oferta("OF-A", score=40, tipo="LF")]
        drivers = {"OF-A": _drivers(1.4)}
        ops = detectar_oportunidades(
            ofertas, drivers,
            distribuicoes={"residual_por_rating": {"AA": _dist_aa()}},
        )
        assert len(ops) == 1
        assert ops[0].mediana_tipo == 40.0


# ============================================================
# Ordenação
# ============================================================

class TestOrdenacao:
    def test_acionaveis_primeiro_depois_magnitude(self):
        # 2 acionáveis (forte, moderada) reais via detector + 1 indicativa fabricada.
        ofertas_real = [
            _oferta("OF-1", score=90, rating="AA"),  # 2.8σ → moderada
            _oferta("OF-2", score=85, rating="AA"),  # 4σ → extrema
        ]
        drivers = {"OF-1": _drivers(1.4), "OF-2": _drivers(2.0)}
        ops_real = detectar_oportunidades(
            ofertas_real, drivers,
            distribuicoes={"residual_por_rating": {"AA": _dist_aa()}},
        )

        # Indicativa fabricada: confianca=baixa, magnitude=extrema → ainda assim cai por último.
        oferta_ind = _oferta("OF-3", score=90, tipo="Debênture")
        flag_ind = AnomalyFlag(
            criterio="spread_vs_tipo::Debênture", valor=3.0, z_score=4.5,
            magnitude="extrema", confianca="baixa", explicacao="Spread anômalo.",
        )
        ops_ind = compor_oportunidades(oferta_ind, [flag_ind], mediana_tipo=60.0)

        todas = ops_real + ops_ind
        _ORDEM = {"extrema": 0, "forte": 1, "moderada": 2}
        todas.sort(key=lambda o: (not o.acionavel, _ORDEM.get(o.flag.magnitude, 99), -o.score_qualidade))

        assert [o.oferta_id for o in todas[:2]] == ["OF-2", "OF-1"]
        assert todas[-1].oferta_id == "OF-3"
        assert todas[-1].acionavel is False
