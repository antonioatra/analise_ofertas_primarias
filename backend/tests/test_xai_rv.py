"""Testes do `explain_oferta_rv` (D15) — waterfall de atratividade RV.

Cobre:
- Drivers retornados na ordem certa.
- Degradação consciente: sem distribuições → drivers neutros, confiança baixa.
- Cada driver muda o sinal conforme percentil/banda.
- Soma dos drivers (com sinais) fecha na âncora (IPO=55, FO=60).
- Sentiment opcional: omitido se None, presente se dado.
"""
from __future__ import annotations

from datetime import date

import pytest

from backend.core.models import OfertaRV
from backend.ml.sentiment_analyzer import SentimentAgregado
from backend.ml.xai_explainer import explain_oferta_rv


# ============================================================
# Fixtures
# ============================================================

def _oferta_rv(
    *,
    tipo_oferta: str = "IPO",
    valor_total: float | None = 1_000_000_000,  # 1bi
    preco_min: float | None = 18.0,
    preco_max: float | None = 22.0,
    coordenador: str | None = "BTG Pactual",
    cnpj_coord: str | None = "30306294000145",
    setor: str | None = "Bancário",
    emissor: str = "EmissorX",
) -> OfertaRV:
    return OfertaRV(
        id="RV-TST",
        emissor=emissor,
        cnpj="00000000000000",
        ticker=None,
        tipo_valor_mobiliario="Ações",
        tipo_oferta=tipo_oferta,  # type: ignore[arg-type]
        setor=setor,
        coordenador_lider=coordenador,
        cnpj_coordenador_lider=cnpj_coord,
        demais_coordenadores=[],
        valor_total_ofertado=valor_total,
        preco_minimo=preco_min,
        preco_maximo=preco_max,
        status="Em distribuição",
        data_inicio=date(2026, 5, 10),
        data_fim=date(2026, 5, 25),
    )


def _dist_volumes_24m(n: int = 20) -> list[float]:
    """24m de volumes ofertados R$ — distribuição com mediana ~500M."""
    return [
        100e6, 150e6, 200e6, 250e6, 300e6,
        350e6, 400e6, 450e6, 500e6, 550e6,
        600e6, 700e6, 800e6, 900e6, 1.0e9,
        1.2e9, 1.5e9, 2.0e9, 2.5e9, 3.0e9,
    ][:n]


def _dist_coord_ytd() -> dict[str, float]:
    """Volume coordenado YTD por CNPJ — BTG é alto, outros baixos."""
    return {
        "30306294000145": 5e9,   # BTG (líder)
        "60872504000123": 4e9,   # Itaú
        "33172537000198": 3e9,   # Bradesco
        "61024352000171": 1e9,   # XP
        "07237373000220": 0.5e9, # Banco menor
    }


# ============================================================
# Estrutura
# ============================================================

class TestEstrutura:
    def test_retorna_seis_drivers_sem_sentiment(self):
        # base + tamanho + coordenador + amplitude + excess_return + residual
        drivers = explain_oferta_rv(_oferta_rv())
        assert len(drivers) == 6
        assert drivers[0].tipo == "base"
        assert drivers[0].fator.startswith("Atratividade-base")
        assert drivers[-1].fator.startswith("Idiossincrasias")

    def test_inclui_sentiment_quando_passado(self):
        sent = SentimentAgregado(emissor="X", media=0.4, n_noticias=8, periodo_dias=30)
        drivers = explain_oferta_rv(_oferta_rv(), sentiment=sent)
        assert len(drivers) == 7
        sent_d = next(d for d in drivers if "Sentiment" in d.fator)
        assert sent_d.tipo == "adicao"  # média positiva ⇒ delta positivo

    def test_ordem_dos_drivers(self):
        drivers = explain_oferta_rv(_oferta_rv())
        nomes = [d.fator for d in drivers]
        assert "Atratividade-base" in nomes[0]
        assert "Tamanho" in nomes[1]
        assert "coordenador" in nomes[2].lower()
        assert "Amplitude" in nomes[3]
        assert "Excess return" in nomes[4]
        assert "Idiossincrasias" in nomes[-1]


# ============================================================
# Degradação consciente
# ============================================================

class TestDegradacao:
    def test_sem_distribuicoes_drivers_neutros_e_baixos(self):
        drivers = explain_oferta_rv(_oferta_rv())
        # Sem distribuições, todos os drivers derivados de R160 vão pra confianca baixa
        for d in drivers:
            if d.fator.startswith(("Tamanho", "Qualidade", "Excess")):
                assert d.confianca == "baixa"
                assert d.impacto == 0.0  # delta neutro

    def test_amplitude_e_alta_mesmo_sem_distribuicoes(self):
        # Amplitude vem do próprio prospecto — não depende de R160.
        drivers = explain_oferta_rv(_oferta_rv(preco_min=18.0, preco_max=22.0))
        amp = next(d for d in drivers if "Amplitude" in d.fator)
        assert amp.confianca == "alta"

    def test_faixa_ausente_marca_baixa(self):
        drivers = explain_oferta_rv(_oferta_rv(preco_min=None, preco_max=None))
        amp = next(d for d in drivers if "Amplitude" in d.fator)
        assert amp.confianca == "baixa"
        assert amp.impacto == 0.0


# ============================================================
# Direção do delta
# ============================================================

class TestDirecaoDelta:
    def test_volume_grande_aumenta_atratividade(self):
        dist = _dist_volumes_24m()
        of = _oferta_rv(valor_total=3.0e9)  # topo da dist
        drivers = explain_oferta_rv(of, distribuicoes={"volume_ofertas_24m": dist})
        d = next(x for x in drivers if "Tamanho" in x.fator)
        assert d.tipo == "adicao"
        assert d.impacto > 0

    def test_volume_pequeno_reduz_atratividade(self):
        dist = _dist_volumes_24m()
        of = _oferta_rv(valor_total=100e6)  # base da dist
        drivers = explain_oferta_rv(of, distribuicoes={"volume_ofertas_24m": dist})
        d = next(x for x in drivers if "Tamanho" in x.fator)
        assert d.tipo == "subtracao"
        assert d.impacto > 0  # módulo positivo, tipo já informa o sinal

    def test_coordenador_top_aumenta_atratividade(self):
        of = _oferta_rv(cnpj_coord="30306294000145")  # BTG
        drivers = explain_oferta_rv(
            of, distribuicoes={"volume_coordenador_ytd": _dist_coord_ytd()}
        )
        d = next(x for x in drivers if "coordenador" in x.fator.lower())
        assert d.tipo == "adicao"

    def test_faixa_estreita_aumenta(self):
        # amplitude < 10% ⇒ score 5 ⇒ delta positivo
        of = _oferta_rv(preco_min=19.0, preco_max=21.0)  # amp = 10% boundary; use 9.5%
        of = _oferta_rv(preco_min=19.5, preco_max=20.5)  # amp = 5%
        drivers = explain_oferta_rv(of)
        d = next(x for x in drivers if "Amplitude" in x.fator)
        assert d.tipo == "adicao"

    def test_faixa_larga_reduz(self):
        of = _oferta_rv(preco_min=15.0, preco_max=25.0)  # amp = 50%
        drivers = explain_oferta_rv(of)
        d = next(x for x in drivers if "Amplitude" in x.fator)
        assert d.tipo == "subtracao"


# ============================================================
# Âncora de soma
# ============================================================

class TestAncora:
    def test_soma_drivers_fecha_em_55_para_ipo(self):
        drivers = explain_oferta_rv(_oferta_rv(tipo_oferta="IPO"))
        soma = sum(d.impacto * (1 if d.tipo in ("base", "adicao") else -1) for d in drivers)
        assert soma == pytest.approx(55.0, abs=0.05)

    def test_soma_drivers_fecha_em_60_para_followon(self):
        drivers = explain_oferta_rv(_oferta_rv(tipo_oferta="Follow-on"))
        soma = sum(d.impacto * (1 if d.tipo in ("base", "adicao") else -1) for d in drivers)
        assert soma == pytest.approx(60.0, abs=0.05)

    def test_residual_baixa_confianca(self):
        drivers = explain_oferta_rv(_oferta_rv())
        residual = next(d for d in drivers if "Idiossincrasias" in d.fator)
        assert residual.confianca == "baixa"


# ============================================================
# Sentiment
# ============================================================

class TestSentiment:
    def test_sentiment_negativo_subtrai(self):
        sent = SentimentAgregado(emissor="X", media=-0.5, n_noticias=12, periodo_dias=30)
        drivers = explain_oferta_rv(_oferta_rv(), sentiment=sent)
        d = next(x for x in drivers if "Sentiment" in x.fator)
        assert d.tipo == "subtracao"

    def test_sentiment_alto_n_marca_alta_confianca(self):
        sent = SentimentAgregado(emissor="X", media=0.2, n_noticias=15, periodo_dias=30)
        drivers = explain_oferta_rv(_oferta_rv(), sentiment=sent)
        d = next(x for x in drivers if "Sentiment" in x.fator)
        assert d.confianca == "alta"

    def test_sentiment_baixo_n_marca_baixa_confianca(self):
        sent = SentimentAgregado(emissor="X", media=0.2, n_noticias=2, periodo_dias=30)
        drivers = explain_oferta_rv(_oferta_rv(), sentiment=sent)
        d = next(x for x in drivers if "Sentiment" in x.fator)
        assert d.confianca == "baixa"
