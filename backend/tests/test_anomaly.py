"""Testes determinísticos da camada de anomalia (D13.5).

Cobertura:
- Detector 1 (residual XAI): positivo, negativo, dentro do threshold (sem flag).
- Detector 2 (spread vs tipo): emite por tipo correto, suprime para tipo
  ausente na distribuição.
- Detector 3 (top decil prêmio secundário): emite no P90+, suprime abaixo.
- Magnitudes: moderada, forte, extrema.
- Distribuição vazia/N pequeno → sem flag (sem falso positivo).
- Confiança propagada do N+janela.
"""
from __future__ import annotations

from datetime import date

import pytest

from backend.core.anomaly import (
    FATOR_RESIDUAL,
    N_MINIMO_PARA_Z,
    THRESHOLD_Z_DEFAULT,
    detectar_anomalias,
)
from backend.core.models import Oferta, XAIDriver


# ============================================================
# Fixtures
# ============================================================

def _oferta(**overrides) -> Oferta:
    base = dict(
        id="OF-TEST",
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


def _driver_residual(valor_signed: float) -> XAIDriver:
    """Constrói XAIDriver de residual emissor com o sinal correto."""
    if valor_signed >= 0:
        return XAIDriver(fator=FATOR_RESIDUAL, impacto=valor_signed, tipo="adicao", explicacao="")
    return XAIDriver(fator=FATOR_RESIDUAL, impacto=-valor_signed, tipo="subtracao", explicacao="")


def _drivers_normais(residual_signed: float = 0.0) -> list[XAIDriver]:
    return [
        XAIDriver(fator="Curva DI base (vértice equivalente)", impacto=10.5, tipo="base", explicacao=""),
        XAIDriver(fator="Prêmio de prazo", impacto=0.45, tipo="adicao", explicacao=""),
        XAIDriver(fator="Prêmio de crédito (AA)", impacto=0.3, tipo="adicao", explicacao=""),
        _driver_residual(residual_signed),
    ]


def _dist_residuais_aa() -> list[float]:
    """N=20, média 0, std ≈ 0.5pp — calibrada para residual=1.2pp dar z≈2.4."""
    return [-0.7, -0.5, -0.4, -0.3, -0.2, -0.1, 0.0, 0.0, 0.1, 0.2,
             0.3, 0.4, 0.5, 0.6, 0.7, -0.6, 0.0, 0.1, -0.1, 0.0]


def _dist_spreads_debenture() -> list[float]:
    """N=15, média ≈ 0, std ≈ 0.4pp."""
    return [-0.5, -0.3, -0.2, -0.1, 0.0, 0.0, 0.1, 0.2, 0.3, 0.5,
            -0.4, 0.0, 0.1, 0.2, -0.1]


def _dist_premios_bps() -> list[float]:
    """N=20 prêmios; P90 ≈ 80bps."""
    return [-30, -10, 5, 10, 15, 20, 25, 30, 35, 40,
             45, 50, 55, 60, 65, 70, 75, 80, 95, 120]


# ============================================================
# Detector 1 — Residual XAI
# ============================================================

class TestDetectorResidual:
    def test_residual_alto_positivo_emite_flag(self):
        oferta = _oferta(rating="AA")
        drivers = _drivers_normais(residual_signed=1.4)  # ~2.8σ acima
        flags = detectar_anomalias(
            oferta, drivers,
            distribuicoes={"residual_por_rating": {"AA": _dist_residuais_aa()}},
        )
        assert len(flags) == 1
        f = flags[0]
        assert f.criterio == "residual_emissor::AA"
        assert f.valor == 1.4
        assert f.z_score > 2.0

    def test_residual_alto_negativo_emite_flag(self):
        oferta = _oferta(rating="AA")
        drivers = _drivers_normais(residual_signed=-1.4)
        flags = detectar_anomalias(
            oferta, drivers,
            distribuicoes={"residual_por_rating": {"AA": _dist_residuais_aa()}},
        )
        assert len(flags) == 1
        f = flags[0]
        assert f.z_score < -2.0
        assert "informação privada" in f.explicacao.lower()

    def test_residual_dentro_do_threshold_nao_emite(self):
        oferta = _oferta(rating="AA")
        drivers = _drivers_normais(residual_signed=0.3)  # ~0.6σ
        flags = detectar_anomalias(
            oferta, drivers,
            distribuicoes={"residual_por_rating": {"AA": _dist_residuais_aa()}},
        )
        assert flags == []

    def test_dist_vazia_para_rating_nao_quebra(self):
        oferta = _oferta(rating="AAA")  # sem distribuição registrada
        drivers = _drivers_normais(residual_signed=2.0)
        flags = detectar_anomalias(
            oferta, drivers,
            distribuicoes={"residual_por_rating": {"AA": _dist_residuais_aa()}},
        )
        assert flags == []

    def test_dist_pequena_suprime_flag(self):
        oferta = _oferta(rating="A")
        drivers = _drivers_normais(residual_signed=5.0)  # muito alto
        flags = detectar_anomalias(
            oferta, drivers,
            distribuicoes={"residual_por_rating": {"A": [0.0, 0.1]}},  # N<5
        )
        assert flags == []

    def test_driver_residual_ausente_nao_emite(self):
        oferta = _oferta(rating="AA")
        drivers = [  # sem o driver de residual
            XAIDriver(fator="Curva DI base", impacto=10.5, tipo="base", explicacao=""),
            XAIDriver(fator="Prêmio de crédito", impacto=0.5, tipo="adicao", explicacao=""),
        ]
        flags = detectar_anomalias(
            oferta, drivers,
            distribuicoes={"residual_por_rating": {"AA": _dist_residuais_aa()}},
        )
        assert flags == []


# ============================================================
# Detector 2 — Spread vs tipo
# ============================================================

class TestDetectorSpread:
    def test_spread_anomalo_emite_flag(self):
        oferta = _oferta(tipo="Debênture", spread_vs_media=1.5)
        flags = detectar_anomalias(
            oferta, [],
            distribuicoes={"spread_por_tipo": {"Debênture": _dist_spreads_debenture()}},
        )
        # Deve emitir Detector 2 (sem residual, sem premio)
        assert len(flags) == 1
        f = flags[0]
        assert f.criterio == "spread_vs_tipo::Debênture"
        assert abs(f.z_score) >= THRESHOLD_Z_DEFAULT

    def test_spread_normal_nao_emite(self):
        oferta = _oferta(tipo="Debênture", spread_vs_media=0.1)
        flags = detectar_anomalias(
            oferta, [],
            distribuicoes={"spread_por_tipo": {"Debênture": _dist_spreads_debenture()}},
        )
        assert flags == []

    def test_tipo_ausente_na_dist_suprime(self):
        oferta = _oferta(tipo="LF", spread_vs_media=5.0)
        flags = detectar_anomalias(
            oferta, [],
            distribuicoes={"spread_por_tipo": {"Debênture": _dist_spreads_debenture()}},
        )
        assert flags == []


# ============================================================
# Detector 3 — Prêmio secundário top decil
# ============================================================

class TestDetectorPremio:
    def test_premio_top_decil_emite(self):
        oferta = _oferta(premio_bps=100)  # acima do P90=80
        flags = detectar_anomalias(
            oferta, [],
            distribuicoes={"premio_secundario_dist": _dist_premios_bps()},
        )
        assert len(flags) == 1
        f = flags[0]
        assert f.criterio == "premio_secundario_top_decil"
        assert f.valor == 100.0
        assert "top decil" in f.explicacao.lower()

    def test_premio_mediana_nao_emite(self):
        oferta = _oferta(premio_bps=40)  # mediana
        flags = detectar_anomalias(
            oferta, [],
            distribuicoes={"premio_secundario_dist": _dist_premios_bps()},
        )
        assert flags == []

    def test_premio_sem_dado_nao_emite(self):
        oferta = _oferta(premio_bps=None)
        flags = detectar_anomalias(
            oferta, [],
            distribuicoes={"premio_secundario_dist": _dist_premios_bps()},
        )
        assert flags == []

    def test_amostra_pequena_para_decil_suprime(self):
        oferta = _oferta(premio_bps=1000)
        flags = detectar_anomalias(
            oferta, [],
            distribuicoes={"premio_secundario_dist": [10, 20, 30]},  # N<10
        )
        assert flags == []


# ============================================================
# Magnitudes e confiança
# ============================================================

class TestMagnitudeEConfianca:
    def test_magnitude_moderada(self):
        oferta = _oferta(rating="AA")
        drivers = _drivers_normais(residual_signed=1.1)  # ~2.3σ → moderada
        flags = detectar_anomalias(
            oferta, drivers,
            distribuicoes={"residual_por_rating": {"AA": _dist_residuais_aa()}},
        )
        assert len(flags) == 1
        assert flags[0].magnitude == "moderada"

    def test_magnitude_extrema(self):
        oferta = _oferta(rating="AA")
        drivers = _drivers_normais(residual_signed=2.5)  # ~5σ → extrema
        flags = detectar_anomalias(
            oferta, drivers,
            distribuicoes={"residual_por_rating": {"AA": _dist_residuais_aa()}},
        )
        assert len(flags) == 1
        assert flags[0].magnitude == "extrema"

    def test_confianca_alta_com_N_grande(self):
        oferta = _oferta(rating="AA")
        drivers = _drivers_normais(residual_signed=1.4)
        flags = detectar_anomalias(
            oferta, drivers,
            distribuicoes={"residual_por_rating": {"AA": _dist_residuais_aa()}},  # N=20
        )
        assert flags[0].confianca == "alta"

    def test_confianca_media_com_N_intermediario(self):
        oferta = _oferta(rating="A")
        drivers = _drivers_normais(residual_signed=2.0)
        dist = [-0.5, -0.2, 0.0, 0.1, 0.2, 0.3, 0.5, -0.1, 0.0, 0.4]  # N=10
        flags = detectar_anomalias(
            oferta, drivers,
            distribuicoes={"residual_por_rating": {"A": dist}},
        )
        assert flags[0].confianca == "media"


# ============================================================
# Integração — múltiplos detectores
# ============================================================

class TestIntegracao:
    def test_dois_detectores_emitindo(self):
        oferta = _oferta(
            rating="AA", tipo="Debênture",
            spread_vs_media=1.5, premio_bps=100,
        )
        drivers = _drivers_normais(residual_signed=1.4)
        flags = detectar_anomalias(
            oferta, drivers,
            distribuicoes={
                "residual_por_rating": {"AA": _dist_residuais_aa()},
                "spread_por_tipo": {"Debênture": _dist_spreads_debenture()},
                "premio_secundario_dist": _dist_premios_bps(),
            },
        )
        assert len(flags) == 3
        criterios = {f.criterio for f in flags}
        assert criterios == {
            "residual_emissor::AA",
            "spread_vs_tipo::Debênture",
            "premio_secundario_top_decil",
        }

    def test_threshold_custom_mais_estrito(self):
        """Com threshold=3.5, residual 1.25pp (~3.2σ na fixture) não dispara."""
        oferta = _oferta(rating="AA")
        drivers = _drivers_normais(residual_signed=1.25)  # ~3.2σ
        flags = detectar_anomalias(
            oferta, drivers,
            distribuicoes={"residual_por_rating": {"AA": _dist_residuais_aa()}},
            threshold_z=3.5,
        )
        assert flags == []

    def test_sem_distribuicoes_nao_quebra(self):
        oferta = _oferta()
        flags = detectar_anomalias(oferta, [])
        assert flags == []

    def test_constante_n_minimo_consistente(self):
        """N_MINIMO_PARA_Z deve ser ≥ 2 (mínimo para std definido)."""
        assert N_MINIMO_PARA_Z >= 2
