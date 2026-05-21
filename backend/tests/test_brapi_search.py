"""Testes do search_ticker_by_name (D22d-rv Bug B).

Não tocam a rede: monkeypatch do `httpx.get` dentro de `brapi`.
"""
from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from backend.ingestion.macro import brapi
from backend.ingestion.macro.brapi import (
    _filtrar_por_match_de_nome,
    _normalizar_nome,
    _ranque_ticker,
    search_ticker_by_name,
)


@pytest.fixture(autouse=True)
def _limpar_cache():
    brapi._CACHE.clear()
    yield
    brapi._CACHE.clear()


def test_normaliza_dropa_sufixos_e_acentos():
    assert _normalizar_nome("GOL Linhas Aéreas Inteligentes S.A.") == "GOL LINHAS AEREAS INTELIGENTES"
    assert _normalizar_nome("Banco Pine S/A") == "BANCO PINE"
    assert _normalizar_nome("JBS S.A.") == "JBS"


def test_normaliza_string_vazia():
    assert _normalizar_nome("") == ""
    assert _normalizar_nome("   ") == ""


def test_ranque_prefere_on_sobre_pn():
    stocks = [
        {"stock": "BRAP4", "name": "Bradespar PN"},
        {"stock": "BRAP3", "name": "Bradespar ON"},
        {"stock": "BRAP11", "name": "Bradespar UNIT"},
    ]
    assert _ranque_ticker(stocks) == "BRAP3"


def test_ranque_unit_acima_de_pn():
    stocks = [
        {"stock": "SANB4", "name": "Santander PN"},
        {"stock": "SANB11", "name": "Santander UNIT"},
    ]
    assert _ranque_ticker(stocks) == "SANB11"


def test_ranque_lista_vazia_devolve_none():
    assert _ranque_ticker([]) is None


def test_search_devolve_ticker_quando_brapi_acha(monkeypatch):
    resp = MagicMock(status_code=200)
    resp.json.return_value = {"stocks": [{"stock": "AZUL4", "name": "AZUL SA PN"}]}
    monkeypatch.setattr(brapi.httpx, "get", lambda *a, **k: resp)

    assert search_ticker_by_name("AZUL S.A.") == "AZUL4"


def test_search_filtra_falso_positivo_por_match_de_nome(monkeypatch):
    """BRAPI ?search=GOL devolve GOLD11/AURO11 (ETFs de ouro), não a Gol Linhas.
    O filtro de match de nome exige overlap real de tokens com o emissor."""
    resp = MagicMock(status_code=200)
    resp.json.return_value = {"stocks": [
        {"stock": "GOLD11", "name": "GOLD11"},
        {"stock": "BIAU39", "name": "ISHARES GOLD TRUST"},
        {"stock": "AURO11", "name": "AURO11"},
    ]}
    monkeypatch.setattr(brapi.httpx, "get", lambda *a, **k: resp)

    assert search_ticker_by_name("GOL LINHAS AÉREAS INTELIGENTES S.A.") is None


def test_filtrar_por_match_aceita_unico_token_emissor():
    """Emissor curto ('AZUL') exige só 1 token em comum."""
    stocks = [{"stock": "AZUL4", "name": "AZUL SA PN"}]
    aprovados = _filtrar_por_match_de_nome(stocks, {"AZUL"})
    assert len(aprovados) == 1


def test_filtrar_por_match_rejeita_quando_nao_compartilha_token():
    """GOLD11 não compartilha nenhum token distintivo com 'GOL LINHAS AÉREAS'."""
    stocks = [{"stock": "GOLD11", "name": "GOLD11"}]
    aprovados = _filtrar_por_match_de_nome(
        stocks, {"GOL", "LINHAS", "AEREAS", "INTELIGENTES"},
    )
    assert aprovados == []


def test_filtrar_por_match_aceita_match_de_token_unico_distintivo():
    """BRAPI abrevia 'BANCO'→'BCO'; só PINE casa, e deve bastar."""
    stocks = [{"stock": "PINE3", "name": "BCO PINE S.A."}]
    aprovados = _filtrar_por_match_de_nome(stocks, {"BANCO", "PINE"})
    assert len(aprovados) == 1


def test_filtrar_ignora_stop_word_compartilhada():
    """Match apenas em 'E' (stop word) não deve aprovar."""
    stocks = [{"stock": "FOO3", "name": "ALPHA E BETA SA"}]
    aprovados = _filtrar_por_match_de_nome(stocks, {"GAMMA", "E", "DELTA"})
    assert aprovados == []


def test_search_devolve_none_quando_brapi_vazio(monkeypatch):
    resp = MagicMock(status_code=200)
    resp.json.return_value = {"stocks": []}
    monkeypatch.setattr(brapi.httpx, "get", lambda *a, **k: resp)

    assert search_ticker_by_name("EMPRESA INEXISTENTE LTDA") is None


def test_search_devolve_none_em_429(monkeypatch):
    resp = MagicMock(status_code=429)
    monkeypatch.setattr(brapi.httpx, "get", lambda *a, **k: resp)

    assert search_ticker_by_name("AZUL S.A.") is None


def test_search_devolve_none_em_falha_de_rede(monkeypatch):
    def _boom(*a, **k):
        raise brapi.httpx.ConnectError("dns")
    monkeypatch.setattr(brapi.httpx, "get", _boom)

    assert search_ticker_by_name("AZUL S.A.") is None


def test_search_usa_cache_na_2a_chamada(monkeypatch):
    chamadas = {"n": 0}

    def _fake_get(*a, **k):
        chamadas["n"] += 1
        resp = MagicMock(status_code=200)
        resp.json.return_value = {"stocks": [
            {"stock": "GOLL4", "name": "GOL LINHAS AEREAS PN"},
        ]}
        return resp

    monkeypatch.setattr(brapi.httpx, "get", _fake_get)
    assert search_ticker_by_name("GOL LINHAS AÉREAS S.A.") == "GOLL4"
    assert search_ticker_by_name("Gol Linhas Aereas SA") == "GOLL4"  # mesma chave normalizada
    assert chamadas["n"] == 1


def test_search_cai_para_termo_mais_curto_quando_completo_falha(monkeypatch):
    """CVM publica nome jurídico; BRAPI indexa short name. Cascade resolve isto."""
    termos_vistos: list[str] = []

    def _fake_get(url, params=None, **k):
        termo = params["search"] if params else ""
        termos_vistos.append(termo)
        resp = MagicMock(status_code=200)
        if termo == "GOL":
            resp.json.return_value = {"stocks": [
                {"stock": "GOLL4", "name": "GOL LINHAS AEREAS PN"},
            ]}
        else:
            resp.json.return_value = {"stocks": []}
        return resp

    monkeypatch.setattr(brapi.httpx, "get", _fake_get)
    assert search_ticker_by_name("GOL LINHAS AEREAS INTELIGENTES S.A.") == "GOLL4"
    assert termos_vistos == [
        "GOL LINHAS AEREAS INTELIGENTES",
        "GOL LINHAS",
        "GOL",
    ]
