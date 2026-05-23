"""Testes do `_fracoes_carteira` (D22-polish.8) — decomposição agregada
da carteira FII a partir do CSV `inf_mensal_fii_ativo_passivo`.

Não toca rede; constrói linhas pandas com o mesmo schema do CSV.
"""
from __future__ import annotations

import pandas as pd
import pytest

from backend.ingestion.connectors.cvm_fii import _fracoes_carteira


def _row(**campos) -> pd.Series:
    """Builda Series-like com defaults zero pras colunas relevantes."""
    base = {
        "Total_Investido": 100.0,
        "Direitos_Bens_Imoveis": 0.0,
        "Outros_Direitos_Reais": 0.0,
        "CRI": 0.0, "CRI_CRA": 0.0,
        "Letras_Hipotecarias": 0.0, "LCI": 0.0, "LCI_LCA": 0.0, "LIG": 0.0,
        "Debentures": 0.0, "Notas_Promissorias": 0.0, "CEPAC": 0.0,
        "FII": 0.0, "FIP": 0.0, "FDIC": 0.0,
        "Fundo_Acoes": 0.0, "Outras_Cotas_FI": 0.0,
        "Disponibilidades": 0.0, "Titulos_Publicos": 0.0,
        "Titulos_Privados": 0.0, "Fundos_Renda_Fixa": 0.0,
    }
    base.update(campos)
    return pd.Series(base)


class TestFracoesCarteira:
    def test_tijolo_puro_classifica_como_tijolo(self):
        row = _row(Direitos_Bens_Imoveis=95.0, Disponibilidades=5.0)
        r = _fracoes_carteira(row)
        assert r is not None
        assert r["pct_tijolo"] == pytest.approx(0.95)
        assert r["pct_caixa"] == pytest.approx(0.05)
        assert r["segmento_inferido"] == "Tijolo"

    def test_papel_classifica_como_recebiveis(self):
        # CRI 60% + CRA 15% = 75% papel → "Recebíveis"
        row = _row(CRI=60.0, CRI_CRA=15.0, Disponibilidades=25.0)
        r = _fracoes_carteira(row)
        assert r["pct_papel"] == pytest.approx(0.75)
        assert r["segmento_inferido"] == "Recebíveis"

    def test_fof_classifica_como_fundo_de_fundos(self):
        # 50% em outros FIIs já passa o limiar de 40%
        row = _row(FII=50.0, Disponibilidades=50.0)
        r = _fracoes_carteira(row)
        assert r["pct_fof"] == pytest.approx(0.50)
        assert r["segmento_inferido"] == "Fundo de Fundos"

    def test_hibrido_quando_nenhuma_categoria_predomina(self):
        # 40% tijolo + 35% papel + 25% caixa — sem maioria
        row = _row(Direitos_Bens_Imoveis=40.0, CRI=35.0, Disponibilidades=25.0)
        r = _fracoes_carteira(row)
        assert r["segmento_inferido"] == "Híbrido"
        assert r["pct_tijolo"] == pytest.approx(0.40)
        assert r["pct_papel"] == pytest.approx(0.35)

    def test_total_investido_zero_devolve_none(self):
        row = _row(Total_Investido=0.0)
        assert _fracoes_carteira(row) is None

    def test_total_investido_nan_devolve_none(self):
        row = _row(Total_Investido=float("nan"))
        assert _fracoes_carteira(row) is None

    def test_soma_papel_agrega_multiplos_instrumentos(self):
        # CRI + CRA + LCI + LIG + Debêntures + NP + CEPAC = 70% → Recebíveis
        row = _row(
            CRI=10, CRI_CRA=10, LCI=10, LIG=10,
            Debentures=10, Notas_Promissorias=10, CEPAC=10,
            Disponibilidades=30,
        )
        r = _fracoes_carteira(row)
        assert r["pct_papel"] == pytest.approx(0.70)
        assert r["segmento_inferido"] == "Recebíveis"

    def test_caixa_agrega_disp_titulos_pub_priv_fundos_rf(self):
        row = _row(
            Disponibilidades=25, Titulos_Publicos=25,
            Titulos_Privados=25, Fundos_Renda_Fixa=25,
        )
        r = _fracoes_carteira(row)
        assert r["pct_caixa"] == pytest.approx(1.0)
        # Caixa não tem regra de segmento — não atinge 60% tijolo/papel nem 40% fof.
        assert r["segmento_inferido"] == "Híbrido"

    def test_arredondamento_4_casas(self):
        row = _row(Direitos_Bens_Imoveis=33.3333)
        r = _fracoes_carteira(row)
        # 33.3333 / 100 = 0.333333 → arredonda para 0.3333
        assert r["pct_tijolo"] == 0.3333

    def test_colunas_ausentes_tratadas_como_zero(self):
        """Se o CSV mudar e perder colunas, função não quebra."""
        row = pd.Series({"Total_Investido": 100.0, "Direitos_Bens_Imoveis": 80.0})
        r = _fracoes_carteira(row)
        assert r is not None
        assert r["pct_tijolo"] == pytest.approx(0.80)
        assert r["pct_papel"] == 0.0
        assert r["segmento_inferido"] == "Tijolo"

    def test_outros_direitos_reais_soma_com_tijolo(self):
        # Direitos_Bens + Outros_Direitos_Reais somados como tijolo
        row = _row(Direitos_Bens_Imoveis=40.0, Outros_Direitos_Reais=25.0)
        r = _fracoes_carteira(row)
        assert r["pct_tijolo"] == pytest.approx(0.65)
        assert r["segmento_inferido"] == "Tijolo"
