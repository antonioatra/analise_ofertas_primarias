"""Testes do D9-D10: calendário macro real (COPOM, IPCA IBGE, Tesouro).

Sem rede: monkeypatch dos fetchers internos com payloads sintéticos
representativos dos formatos públicos. O cronograma do Tesouro é estático,
então testamos a estrutura/filtros sem mock.
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest

from backend.core.models import EventoMacro
from backend.ingestion.macro import calendar as cal


# ============================================================
# Fixtures
# ============================================================

@pytest.fixture(autouse=True)
def _isola_cache(monkeypatch, tmp_path):
    """Aponta CACHE_DIR para tmp e limpa lru_cache entre testes."""
    monkeypatch.setattr(cal, "CACHE_DIR", tmp_path)
    cal.fetch_eventos_proximos.cache_clear()
    yield
    cal.fetch_eventos_proximos.cache_clear()


# ============================================================
# 1. COPOM
# ============================================================

class TestCopom:
    def test_parseia_payload_oficial(self, monkeypatch):
        # Formato real da BCB conteudo: {"conteudo": [...]}
        amanha = (date.today() + timedelta(days=5)).isoformat()
        depois = (date.today() + timedelta(days=50)).isoformat()
        payload = [
            {"Reuniao": "284ª", "Data": f"{amanha}T18:30:00Z"},
            {"Reuniao": "285ª", "Data": f"{depois}T18:30:00Z"},
        ]
        monkeypatch.setattr(cal, "_fetch_copom_raw", lambda: payload)

        eventos = cal.fetch_copom_eventos()
        assert len(eventos) == 2
        assert all(e.relevancia == "alta" for e in eventos)
        assert "COPOM 284ª" in eventos[0].nome
        assert eventos[0].data.isoformat() == amanha

    def test_aceita_formatos_alternativos_de_data(self, monkeypatch):
        hoje = date.today()
        payload = [
            {"Reuniao": "1ª", "DataReuniao": hoje.strftime("%d/%m/%Y")},
            {"Reuniao": "2ª", "data": hoje.strftime("%Y-%m-%d")},
        ]
        monkeypatch.setattr(cal, "_fetch_copom_raw", lambda: payload)
        eventos = cal.fetch_copom_eventos()
        assert len(eventos) == 2

    def test_descarta_itens_sem_data_parseavel(self, monkeypatch):
        monkeypatch.setattr(cal, "_fetch_copom_raw", lambda: [
            {"Reuniao": "ok", "Data": "2026-12-01"},
            {"Reuniao": "ruim", "Data": "lixo-sem-formato"},
            {"Reuniao": "vazio"},
        ])
        eventos = cal.fetch_copom_eventos()
        assert len(eventos) == 1

    def test_falha_de_rede_devolve_vazio(self, monkeypatch):
        def _erro():
            raise httpx.HTTPError("simulated")
        monkeypatch.setattr(cal, "_fetch_copom_raw", _erro)
        assert cal.fetch_copom_eventos() == []

    def test_usa_cache_disco_quando_valido(self, monkeypatch, tmp_path):
        # Grava cache "fresco" diretamente; _fetch_copom_raw NÃO deve ser chamado.
        cache_file = cal._cache_path("copom")
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(
            '[{"Reuniao": "cached", "Data": "2026-12-01"}]',
            encoding="utf-8",
        )

        def _nao_chamar():
            raise AssertionError("não deveria buscar — cache válido")
        monkeypatch.setattr(cal, "_fetch_copom_raw", _nao_chamar)

        eventos = cal.fetch_copom_eventos()
        assert len(eventos) == 1
        assert "cached" in eventos[0].nome


# ============================================================
# 2. IPCA IBGE
# ============================================================

class TestIPCA:
    def test_parseia_calendario_ibge(self, monkeypatch):
        d1 = (date.today() + timedelta(days=3)).strftime("%d/%m/%Y")
        d2 = (date.today() + timedelta(days=20)).strftime("%d/%m/%Y")
        payload = [
            {"titulo": "IPCA - março 2026", "data_divulgacao": f"{d1} 09:00", "produto_id": 9256},
            {"titulo": "IPCA-15 - abril 2026", "data_divulgacao": f"{d2} 09:00", "produto_id": 9260},
        ]
        monkeypatch.setattr(cal, "_fetch_ipca_raw", lambda: payload)

        eventos = cal.fetch_ipca_eventos()
        assert len(eventos) == 2
        nomes = {e.nome for e in eventos}
        assert any("IPCA-15" in n for n in nomes)
        assert any("IPCA — divulgação mensal" in n for n in nomes)
        assert all(e.relevancia == "alta" for e in eventos)

    def test_aceita_formato_iso(self, monkeypatch):
        iso = (date.today() + timedelta(days=2)).isoformat() + "T09:00:00"
        monkeypatch.setattr(cal, "_fetch_ipca_raw", lambda: [
            {"titulo": "IPCA", "dataDivulgacao": iso},
        ])
        eventos = cal.fetch_ipca_eventos()
        assert len(eventos) == 1

    def test_falha_de_rede_devolve_vazio(self, monkeypatch):
        def _erro():
            raise httpx.HTTPError("offline")
        monkeypatch.setattr(cal, "_fetch_ipca_raw", _erro)
        assert cal.fetch_ipca_eventos() == []


# ============================================================
# 3. Tesouro (cronograma estático)
# ============================================================

class TestTesouro:
    def test_devolve_lista_nao_vazia(self):
        eventos = cal.fetch_tesouro_eventos()
        assert len(eventos) >= 10
        assert all(isinstance(e, EventoMacro) for e in eventos)
        assert all(e.relevancia == "media" for e in eventos)

    def test_todos_eventos_seguem_padrao_de_nome(self):
        for e in cal.fetch_tesouro_eventos():
            assert e.nome.startswith("Leilão ")
            assert "Tesouro" in e.nome

    def test_datas_em_ordem_crescente_no_snapshot(self):
        datas = [e.data for e in cal.fetch_tesouro_eventos()]
        assert datas == sorted(datas)


# ============================================================
# 4. Agregador (fetch_eventos_proximos)
# ============================================================

class TestAgregador:
    def _patch_fontes(self, monkeypatch, copom=None, ipca=None, tesouro=None):
        monkeypatch.setattr(cal, "fetch_copom_eventos", lambda: copom or [])
        monkeypatch.setattr(cal, "fetch_ipca_eventos", lambda: ipca or [])
        monkeypatch.setattr(cal, "fetch_tesouro_eventos", lambda: tesouro or [])

    def test_combina_tres_fontes(self, monkeypatch):
        hoje = date.today()
        self._patch_fontes(
            monkeypatch,
            copom=[EventoMacro(data=hoje + timedelta(days=5), nome="COPOM", relevancia="alta")],
            ipca=[EventoMacro(data=hoje + timedelta(days=8), nome="IPCA", relevancia="alta")],
            tesouro=[EventoMacro(data=hoje + timedelta(days=2), nome="Leilão", relevancia="media")],
        )
        eventos = cal.fetch_eventos_proximos(dias=30)
        assert len(eventos) == 3

    def test_filtra_fora_da_janela(self, monkeypatch):
        hoje = date.today()
        self._patch_fontes(
            monkeypatch,
            copom=[
                EventoMacro(data=hoje + timedelta(days=10), nome="dentro", relevancia="alta"),
                EventoMacro(data=hoje + timedelta(days=60), nome="fora_futuro", relevancia="alta"),
                EventoMacro(data=hoje - timedelta(days=5), nome="fora_passado", relevancia="alta"),
            ],
        )
        eventos = cal.fetch_eventos_proximos(dias=30)
        assert [e.nome for e in eventos] == ["dentro"]

    def test_ordena_por_data_e_depois_relevancia(self, monkeypatch):
        hoje = date.today()
        d = hoje + timedelta(days=5)
        self._patch_fontes(
            monkeypatch,
            tesouro=[EventoMacro(data=d, nome="médio", relevancia="media")],
            copom=[EventoMacro(data=d, nome="alto", relevancia="alta")],
        )
        eventos = cal.fetch_eventos_proximos(dias=30)
        # mesma data → alta antes de media
        assert [e.nome for e in eventos] == ["alto", "médio"]

    def test_fonte_individual_falha_nao_quebra_agregado(self, monkeypatch):
        hoje = date.today()
        self._patch_fontes(
            monkeypatch,
            copom=[EventoMacro(data=hoje + timedelta(days=3), nome="COPOM ok", relevancia="alta")],
            ipca=[],  # simula falha → vazio
            tesouro=[EventoMacro(data=hoje + timedelta(days=4), nome="Leilão ok", relevancia="media")],
        )
        eventos = cal.fetch_eventos_proximos(dias=30)
        assert len(eventos) == 2

    def test_todas_fontes_falham_devolve_vazio(self, monkeypatch):
        self._patch_fontes(monkeypatch)
        assert cal.fetch_eventos_proximos(dias=30) == []
