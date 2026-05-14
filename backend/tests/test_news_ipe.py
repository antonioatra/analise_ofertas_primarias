"""Testes do D8: conector CVM IPE + dedupe Levenshtein-like no collector.

Não bate em rede: o teste do IPE monkeypatch-a `_garantir_csv` para apontar
para um CSV fixture em `tmp_path`; o teste do collector monkeypatch-a o
fetcher de RSS e o de IPE com listas determinísticas.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

from backend.core.models import Noticia
from backend.ingestion.news import collector, ipe


# ============================================================
# Fixtures CSV
# ============================================================

CSV_HEADER = (
    "Nome_Companhia;CNPJ_Companhia;Categoria;Tipo;Especie;Assunto;"
    "Data_Referencia;Data_Entrega;Link_Download;Versao\n"
)


def _csv_row(nome, categoria, assunto, data_entrega, url="http://x"):
    return (
        f"{nome};00.000.000/0001-00;{categoria};-;-;{assunto};"
        f"{data_entrega};{data_entrega};{url};1\n"
    )


def _escrever_csv(path: Path, linhas: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(CSV_HEADER + "".join(linhas), encoding="latin-1")


# ============================================================
# IPE
# ============================================================

class TestIPEConnector:
    def test_filtra_apenas_categorias_de_noticia(self, monkeypatch, tmp_path):
        hoje = date.today().strftime("%Y-%m-%d")
        csv = tmp_path / "ipe.csv"
        _escrever_csv(csv, [
            _csv_row("PETROBRAS S.A.", "Fato Relevante", "Pagamento de dividendos", hoje),
            _csv_row("VALE S.A.", "Formulário Cadastral", "Atualização anual", hoje),
            _csv_row("ELETROBRAS", "Comunicado ao Mercado", "Aprovação follow-on", hoje),
            _csv_row("AMBEV", "DFP", "Demonstrações 2025", hoje),
        ])
        monkeypatch.setattr(ipe, "_garantir_csv", lambda ano: csv)

        out = ipe.fetch_ipe(ano=2026, desde=date.today() - timedelta(days=1))

        categorias = sorted({n.titulo.split("]")[0].lstrip("[") for n in out})
        assert categorias == ["Comunicado ao Mercado", "Fato Relevante"]
        assert all(n.fonte == "CVM IPE" for n in out)

    def test_filtra_por_desde(self, monkeypatch, tmp_path):
        velho = (date.today() - timedelta(days=90)).strftime("%Y-%m-%d")
        recente = (date.today() - timedelta(days=5)).strftime("%Y-%m-%d")
        csv = tmp_path / "ipe.csv"
        _escrever_csv(csv, [
            _csv_row("VELHA SA", "Fato Relevante", "Antigo", velho),
            _csv_row("NOVA SA", "Fato Relevante", "Recente", recente),
        ])
        monkeypatch.setattr(ipe, "_garantir_csv", lambda ano: csv)

        out = ipe.fetch_ipe(ano=2026, desde=date.today() - timedelta(days=30))
        assert len(out) == 1
        assert "NOVA SA" in out[0].titulo

    def test_titulo_formatado(self, monkeypatch, tmp_path):
        hoje = date.today().strftime("%Y-%m-%d")
        csv = tmp_path / "ipe.csv"
        _escrever_csv(csv, [
            _csv_row("BANCO INTER S.A.", "Fato Relevante", "Aquisição da subsidiária X", hoje),
        ])
        monkeypatch.setattr(ipe, "_garantir_csv", lambda ano: csv)

        out = ipe.fetch_ipe(ano=2026, desde=date.today() - timedelta(days=1))
        assert out[0].titulo == "[Fato Relevante] BANCO INTER S.A. — Aquisição da subsidiária X"

    def test_csv_indisponivel_devolve_vazio(self, monkeypatch):
        import httpx

        def _erro(ano):
            raise httpx.HTTPError("simulated")

        monkeypatch.setattr(ipe, "_garantir_csv", _erro)
        out = ipe.fetch_ipe(ano=2026)
        assert out == []


# ============================================================
# Dedupe Levenshtein-like + score
# ============================================================

def _n(titulo, fonte="G1 Economia", *, dia=10, resumo="", emissores=None):
    return Noticia(
        titulo=titulo,
        fonte=fonte,
        publicada_em=datetime(2026, 5, dia, 9, 0, 0),
        url=f"http://x/{titulo[:10]}",
        resumo=resumo,
        emissores_match=emissores or [],
    )


class TestDedupe:
    def test_titulos_similares_acima_do_ratio_deduplicam(self):
        a = _n("Petrobras anuncia dividendos extraordinários de R$ 5 bilhões")
        b = _n("Petrobras anuncia dividendos extraordinarios de R$5 bilhoes")
        out = collector.deduplicar([a, b])
        assert len(out) == 1

    def test_titulos_distintos_nao_deduplicam(self):
        a = _n("Petrobras anuncia dividendos extraordinários")
        b = _n("Vale aprova plano de recompra de ações")
        out = collector.deduplicar([a, b])
        assert len(out) == 2

    def test_dedupe_prefere_cvm_ipe_quando_similar(self):
        rss = _n("Eletrobras aprova follow-on de R$ 15 bilhões", fonte="InfoMoney", dia=11)
        oficial = _n(
            "Eletrobras aprova follow-on de R$15 bilhoes",
            fonte="CVM IPE",
            dia=10,  # mais antigo, mas fonte tem prioridade
        )
        out = collector.deduplicar([rss, oficial])
        assert len(out) == 1
        assert out[0].fonte == "CVM IPE"

    def test_dedupe_em_empate_de_fonte_pega_mais_recente(self):
        a = _n("Vale paga dividendos extraordinários em maio", fonte="G1 Economia", dia=8)
        b = _n("Vale paga dividendos extraordinarios em maio", fonte="G1 Economia", dia=10)
        out = collector.deduplicar([a, b])
        assert len(out) == 1
        assert out[0].publicada_em.day == 10


class TestScoreMatchEmissor:
    def test_titulo_pontua_mais_que_resumo(self):
        n = _n("Petrobras divulga dividendos", resumo="Empresa de óleo")
        assert collector.score_match_emissor(n, "Petrobras") >= 0.6

    def test_apenas_resumo_nao_atinge_default(self):
        n = _n("Mercado em alta", resumo="Petrobras lidera ganhos do dia")
        # Resumo (0.3) sozinho fica abaixo do score_minimo default 0.6
        assert collector.score_match_emissor(n, "Petrobras") < 0.6

    def test_emissores_match_soma_ao_score(self):
        n = _n("Setor de energia em destaque", resumo="Resumo", emissores=["Eletrobras"])
        assert collector.score_match_emissor(n, "Eletrobras") == 0.1

    def test_word_boundary_evita_falso_positivo(self):
        n = _n("Estratégia de internet das coisas avança no setor")
        assert collector.score_match_emissor(n, "Inter") == 0.0


class TestFetchNoticiasIntegracao:
    def test_dedupe_aplicado_antes_do_filtro(self, monkeypatch):
        rss_inter = _n("Eletrobras aprova follow-on de R$ 15 bi", fonte="InfoMoney", dia=11)
        ipe_oficial = _n(
            "Eletrobras aprova follow-on de R$15 bi",
            fonte="CVM IPE",
            dia=10,
            resumo="Aprovação do follow-on",
            emissores=["Eletrobras"],
        )
        outro = _n("Mercado abre em alta", fonte="G1 Economia", dia=12)

        monkeypatch.setattr(
            collector, "_cached_or_fetch",
            lambda url, fonte: [rss_inter] if fonte == "InfoMoney" else
                               [outro] if fonte == "G1 Economia" else []
        )
        monkeypatch.setattr(collector, "_cached_ipe", lambda: [ipe_oficial])

        out = collector.fetch_noticias(emissor="Eletrobras")
        assert len(out) == 1
        assert out[0].fonte == "CVM IPE"

    def test_fontes_disponiveis_inclui_ipe(self):
        assert "CVM IPE" in collector.fontes_disponiveis()
