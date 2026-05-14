"""Testes de `backend.ml.xai_explainer` e da agregação 30d em
`sentiment_analyzer.sentiment_emissor_30d`.

Política v4: drivers numéricos vêm de math determinístico — nenhum
teste aqui deve precisar do Ollama rodando. O LLM é mockado.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from backend.core.models import Noticia, Oferta
from backend.ml import sentiment_analyzer as sent_mod
from backend.ml import xai_explainer as xai
from backend.ml.llm_client import OllamaUnavailable
from backend.ml.sentiment_analyzer import (
    SentimentAgregado,
    sentiment_emissor_30d,
)


# ============================================================
# Fixtures
# ============================================================

def _oferta(
    *,
    taxa: float = 13.5,
    indexador: str = "Prefixado",
    unidade: str = "%",
    prazo_meses: int = 24,
    rating: str = "AA",
    emissor: str = "Petrobras",
    premio_bps: int | None = 30,
) -> Oferta:
    return Oferta(
        id="OF-TST",
        instituicao=emissor,
        emissor=emissor,
        distribuidor=["BTG"],
        produto="Debênture",
        tipo="Debênture",
        indexador=indexador,
        taxa=taxa,
        unidade=unidade,
        prazo_dias=prazo_meses * 30,
        prazo_label=f"{prazo_meses//12} Anos" if prazo_meses >= 12 else f"{prazo_meses} Meses",
        prazo_meses=prazo_meses,
        perfil_risco="Moderado",
        rating=rating,
        spread_vs_media=0.5,
        delta_24h=0.1,
        score_oportunidade=80.0,
        veredito="Morna",
        validade_horas=72,
        janela_inicio=date(2026, 5, 10),
        janela_fim=date(2026, 5, 20),
        urgency_score=75.0,
        lastro=None,
        taxa_secundario=13.2,
        premio_bps=premio_bps,
        valor_minimo=1000.0,
    )


def _noticia(url: str, *, titulo: str = "Petrobras anuncia resultado", idade_dias: float = 0.0) -> Noticia:
    base = datetime(2026, 5, 14, 12, 0, tzinfo=timezone.utc)
    return Noticia(
        titulo=titulo,
        fonte="Brazil Journal",
        publicada_em=base - timedelta(days=idade_dias),
        url=url,
        resumo="Resumo da matéria.",
        emissores_match=["Petrobras"],
    )


@pytest.fixture(autouse=True)
def _reset_caches():
    sent_mod.clear_cache()
    yield
    sent_mod.clear_cache()


# ============================================================
# sentiment_emissor_30d — agregação ponderada por recência
# ============================================================

class TestSentimentEmissor30d:
    HOJE = datetime(2026, 5, 14, 12, 0, tzinfo=timezone.utc)

    def test_emissor_vazio_devolve_none(self):
        assert sentiment_emissor_30d("") is None

    def test_sem_noticias_devolve_none(self, monkeypatch):
        monkeypatch.setattr(
            sent_mod, "score_sentiment", lambda _t: pytest.fail("LLM não devia ser chamado")
        )
        out = sentiment_emissor_30d(
            "Petrobras", hoje=self.HOJE, fetch_fn=lambda **_kw: []
        )
        assert out is None

    def test_notica_fora_da_janela_descartada(self, monkeypatch):
        # 1 dentro (5d) e 1 fora (40d, > janela 30d)
        n1 = _noticia("u1", idade_dias=5)
        n2 = _noticia("u2", idade_dias=40)
        chamadas: list[str] = []

        def fake(texto):
            chamadas.append(texto)
            return 0.6

        monkeypatch.setattr(sent_mod, "score_sentiment", fake)

        out = sentiment_emissor_30d(
            "Petrobras", hoje=self.HOJE, fetch_fn=lambda **_kw: [n1, n2]
        )
        assert out is not None
        assert out.n_noticias == 1, "fora-da-janela não pode entrar"
        assert len(chamadas) == 1

    def test_media_pondera_por_recencia(self, monkeypatch):
        # Notícia de hoje (peso ~1.0) com score +1.0
        # Notícia de 30 dias atrás (peso 0.0) com score -1.0 → deve ser ignorada
        # Notícia de 15 dias atrás (peso 0.5) com score 0.0
        n_hoje = _noticia("u1", idade_dias=0)
        n_15 = _noticia("u2", idade_dias=15)
        n_30 = _noticia("u3", idade_dias=29.99)  # quase fora, peso ~0

        scores = {"u1": 1.0, "u2": 0.0, "u3": -1.0}
        called = iter(["u1", "u2", "u3"])

        def fake_score(_texto):
            return scores[next(called)]

        monkeypatch.setattr(sent_mod, "score_sentiment", fake_score)

        out = sentiment_emissor_30d(
            "Petrobras",
            hoje=self.HOJE,
            fetch_fn=lambda **_kw: [n_hoje, n_15, n_30],
        )
        assert out is not None
        # peso(0)=1.0 * 1.0=1.0; peso(15)=0.5 * 0=0; peso(~30)=~0 * -1=~0
        # total_peso ≈ 1.0 + 0.5 + 0 = 1.5 ; total_valor ≈ 1.0
        # media ≈ 1.0 / 1.5 ≈ 0.667
        assert 0.6 < out.media < 0.7

    def test_todas_falham_no_llm_devolve_none(self, monkeypatch):
        n1 = _noticia("u1", idade_dias=2)
        n2 = _noticia("u2", idade_dias=5)

        def raiser(_t):
            raise OllamaUnavailable("offline")

        monkeypatch.setattr(sent_mod, "score_sentiment", raiser)

        out = sentiment_emissor_30d(
            "Petrobras", hoje=self.HOJE, fetch_fn=lambda **_kw: [n1, n2]
        )
        assert out is None

    def test_clamp_em_minus_1_e_plus_1(self, monkeypatch):
        # Score do LLM volta com valor fora da banda — score_sentiment já clampa,
        # mas a média final também deve respeitar [-1, +1] por defesa.
        n1 = _noticia("u1", idade_dias=1)
        monkeypatch.setattr(sent_mod, "score_sentiment", lambda _t: 0.9)

        out = sentiment_emissor_30d(
            "Petrobras", hoje=self.HOJE, fetch_fn=lambda **_kw: [n1]
        )
        assert out is not None
        assert -1.0 <= out.media <= 1.0


# ============================================================
# explain_oferta_rf — drivers numéricos
# ============================================================

class TestExplainOfertaRF:
    CDI = 11.20
    IPCA = 4.50

    def test_drivers_sem_sentiment_omitem_driver_sentiment(self):
        oferta = _oferta(taxa=13.5)
        drivers = xai.explain_oferta_rf(
            oferta, cdi_anual=self.CDI, ipca_anual=self.IPCA, sentiment=None
        )
        fatores = [d.fator for d in drivers]
        assert not any("Sentiment" in f for f in fatores)
        # base + prazo + crédito + residual = 4 drivers
        assert len(drivers) == 4

    def test_drivers_com_sentiment_incluem_driver(self):
        oferta = _oferta(taxa=13.5)
        sent = SentimentAgregado(
            emissor="Petrobras", media=-0.4, n_noticias=5, periodo_dias=30
        )
        drivers = xai.explain_oferta_rf(
            oferta, cdi_anual=self.CDI, ipca_anual=self.IPCA, sentiment=sent
        )
        fatores = [d.fator for d in drivers]
        assert any("Sentiment" in f for f in fatores)
        assert len(drivers) == 5

    def test_decomposicao_fecha_tea(self):
        """A soma com sinais dos drivers deve dar a TEA da oferta."""
        oferta = _oferta(taxa=13.5, indexador="Prefixado", prazo_meses=36, rating="AA")
        drivers = xai.explain_oferta_rf(
            oferta, cdi_anual=self.CDI, ipca_anual=self.IPCA, sentiment=None
        )
        soma = 0.0
        for d in drivers:
            if d.tipo == "subtracao":
                soma -= d.impacto
            else:
                soma += d.impacto
        # TEA de prefixado é a própria taxa
        assert soma == pytest.approx(13.5, abs=0.01)

    def test_decomposicao_fecha_tea_com_sentiment(self):
        oferta = _oferta(taxa=13.5)
        sent = SentimentAgregado(
            emissor="Petrobras", media=0.5, n_noticias=3, periodo_dias=30
        )
        drivers = xai.explain_oferta_rf(
            oferta, cdi_anual=self.CDI, ipca_anual=self.IPCA, sentiment=sent
        )
        soma = sum(
            d.impacto if d.tipo != "subtracao" else -d.impacto for d in drivers
        )
        assert soma == pytest.approx(13.5, abs=0.01)

    def test_sentiment_negativo_amplia_premio(self):
        """Sentiment -0.5 → driver 'adicao' (negativo aumenta prêmio exigido)."""
        oferta = _oferta(taxa=13.5)
        sent = SentimentAgregado(
            emissor="Petrobras", media=-0.5, n_noticias=3, periodo_dias=30
        )
        drivers = xai.explain_oferta_rf(
            oferta, cdi_anual=self.CDI, ipca_anual=self.IPCA, sentiment=sent
        )
        sent_driver = next(d for d in drivers if "Sentiment" in d.fator)
        assert sent_driver.tipo == "adicao"
        # impacto = -media * 0.30 = 0.15
        assert sent_driver.impacto == pytest.approx(0.15, abs=0.001)

    def test_sentiment_positivo_reduz_premio(self):
        oferta = _oferta(taxa=13.5)
        sent = SentimentAgregado(
            emissor="Petrobras", media=0.5, n_noticias=3, periodo_dias=30
        )
        drivers = xai.explain_oferta_rf(
            oferta, cdi_anual=self.CDI, ipca_anual=self.IPCA, sentiment=sent
        )
        sent_driver = next(d for d in drivers if "Sentiment" in d.fator)
        assert sent_driver.tipo == "subtracao"
        assert sent_driver.impacto == pytest.approx(0.15, abs=0.001)

    def test_base_usa_cdi_real(self):
        oferta = _oferta()
        drivers = xai.explain_oferta_rf(
            oferta, cdi_anual=12.75, ipca_anual=self.IPCA
        )
        base = drivers[0]
        assert base.tipo == "base"
        assert base.impacto == 12.75

    def test_ipca_oferta_normaliza_via_to_tea(self):
        """Para IPCA+, a TEA é a composição multiplicativa (1+real)*(1+ipca)-1."""
        oferta = _oferta(taxa=6.2, indexador="IPCA+", prazo_meses=84)
        drivers = xai.explain_oferta_rf(
            oferta, cdi_anual=self.CDI, ipca_anual=4.5, sentiment=None
        )
        soma = sum(
            d.impacto if d.tipo != "subtracao" else -d.impacto for d in drivers
        )
        # to_tea("IPCA+", 6.2, ipca=4.5) ≈ 10.979
        assert soma == pytest.approx(10.98, abs=0.01)

    def test_rating_aaa_zera_premio_credito(self):
        oferta = _oferta(rating="AAA")
        drivers = xai.explain_oferta_rf(
            oferta, cdi_anual=self.CDI, ipca_anual=self.IPCA, sentiment=None
        )
        cred = next(d for d in drivers if "crédito" in d.fator.lower())
        assert cred.impacto == 0.0

    def test_rating_desconhecido_usa_default(self):
        oferta = _oferta(rating="ZZZ")
        drivers = xai.explain_oferta_rf(
            oferta, cdi_anual=self.CDI, ipca_anual=self.IPCA, sentiment=None
        )
        cred = next(d for d in drivers if "crédito" in d.fator.lower())
        assert cred.impacto == 6.0

    def test_prazo_curto_zera_premio_prazo(self):
        oferta = _oferta(prazo_meses=3)
        drivers = xai.explain_oferta_rf(
            oferta, cdi_anual=self.CDI, ipca_anual=self.IPCA, sentiment=None
        )
        prazo = next(d for d in drivers if "prazo" in d.fator.lower())
        assert prazo.impacto == 0.0

    def test_prazo_capado(self):
        """Prazo gigante satura no cap de 3.5pp."""
        oferta = _oferta(prazo_meses=240)  # 20 anos
        drivers = xai.explain_oferta_rf(
            oferta, cdi_anual=self.CDI, ipca_anual=self.IPCA, sentiment=None
        )
        prazo = next(d for d in drivers if "prazo" in d.fator.lower())
        assert prazo.impacto == 3.5

    def test_residual_sempre_presente(self):
        oferta = _oferta()
        drivers = xai.explain_oferta_rf(
            oferta, cdi_anual=self.CDI, ipca_anual=self.IPCA, sentiment=None
        )
        residual = drivers[-1]
        assert "residual" in residual.fator.lower()

    def test_explain_com_sentiment_wrapper_chama_agregador(self, monkeypatch):
        """`explain_oferta_rf_com_sentiment` deve invocar `sentiment_emissor_30d`."""
        chamadas: list[str] = []

        def fake_agg(emissor, **_kw):
            chamadas.append(emissor)
            return SentimentAgregado(
                emissor=emissor, media=-0.2, n_noticias=2, periodo_dias=30
            )

        monkeypatch.setattr(xai, "sentiment_emissor_30d", fake_agg)
        oferta = _oferta(emissor="Vale")

        drivers = xai.explain_oferta_rf_com_sentiment(
            oferta, cdi_anual=self.CDI, ipca_anual=self.IPCA
        )
        assert chamadas == ["Vale"]
        assert any("Sentiment" in d.fator for d in drivers)

    def test_explain_com_sentiment_resiliente_a_excecao(self, monkeypatch):
        """Se a agregação 30d levantar, drivers ainda saem (sem sentiment)."""
        def raiser(_e, **_kw):
            raise RuntimeError("fonte de notícias caiu")

        monkeypatch.setattr(xai, "sentiment_emissor_30d", raiser)
        oferta = _oferta()

        drivers = xai.explain_oferta_rf_com_sentiment(
            oferta, cdi_anual=self.CDI, ipca_anual=self.IPCA
        )
        assert not any("Sentiment" in d.fator for d in drivers)
