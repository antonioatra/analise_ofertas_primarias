"""Testes do conector CNPJ → setor (D22-polish.9).

Cobre o mapeamento CNAE→setor puro e o caminho de cache (sem rede).
"""
from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from backend.ingestion.connectors import cnpj as cnpj_mod
from backend.ingestion.connectors.cnpj import (
    _normalizar_cnpj,
    fetch_cadastro_cnpj,
    fetch_setor,
    setor_de_cnae,
)


# ============================================================
# Mapeamento CNAE → Setor (puro, sem I/O)
# ============================================================

class TestSetorDeCnae:
    @pytest.mark.parametrize("cnae,esperado", [
        (3514000, "Energia"),         # Distribuição de energia elétrica
        (600001, "Energia"),          # Extração de petróleo
        (4221903, "Infraestrutura"),  # Construção de redes (divisão 42)
        (6810002, "Imobiliário"),     # Atividades imobiliárias
        (6492100, "Financeiro"),      # Securitização de créditos
        (4711301, "Varejo"),          # Hipermercado
        (4930202, "Logística"),       # Transporte rodoviário de carga
        (100001, "Agronegócio"),      # Cultivo de cereais
        (1011201, "Alimentos"),       # Abate de bovinos
        (6110801, "Telecom"),         # Telefonia
        (3600601, "Saneamento"),      # Captação e tratamento de água
        (7711000, "Locação"),         # Locação de automóveis
    ])
    def test_cnaes_conhecidos(self, cnae, esperado):
        assert setor_de_cnae(cnae) == esperado

    def test_cnae_none_retorna_none(self):
        assert setor_de_cnae(None) is None

    def test_cnae_invalido_retorna_none(self):
        assert setor_de_cnae("abc") is None
        assert setor_de_cnae(0) is None
        assert setor_de_cnae(-1) is None

    def test_cnae_fora_da_tabela_retorna_none(self):
        # Divisão 99 (Organismos internacionais) não está na tabela.
        assert setor_de_cnae(9900800) is None

    def test_cnae_com_zero_leading(self):
        """CNAEs de divisões 01–09 voltam sem zero à esquerda como int.

        Ex.: Petrobras (extração de petróleo) é 06.00-0-01 e a BrasilAPI
        devolve 600001 (sem zero leading). O parser precisa pad para 7
        dígitos antes de pegar a divisão.
        """
        assert setor_de_cnae(600001) == "Energia"      # 06.00-0-01
        assert setor_de_cnae(100001) == "Agronegócio"  # 01.11-3-01


# ============================================================
# Normalização
# ============================================================

def test_normalizar_cnpj_remove_pontuacao():
    assert _normalizar_cnpj("16.670.085/0001-55") == "16670085000155"
    assert _normalizar_cnpj("16670085000155") == "16670085000155"
    assert _normalizar_cnpj("") == ""
    assert _normalizar_cnpj(None) == ""  # type: ignore[arg-type]


# ============================================================
# Cache em disco + fetch (monkeypatch HTTP — zero rede)
# ============================================================

class TestFetchComCache:
    @pytest.fixture(autouse=True)
    def _cache_tmp(self, tmp_path, monkeypatch):
        """Redireciona CACHE_DIR pra um tmp por teste — isolamento total."""
        monkeypatch.setattr(cnpj_mod, "CACHE_DIR", tmp_path)

    def test_cnpj_invalido_retorna_none(self, monkeypatch):
        # Sem chamar rede — comprimento errado.
        chamadas: list[str] = []
        monkeypatch.setattr(cnpj_mod, "_fetch_brasilapi", lambda c, **kw: chamadas.append(c))
        assert fetch_cadastro_cnpj("123") is None
        assert chamadas == []  # não chegou na rede

    def test_cache_hit_pula_rede(self, monkeypatch, tmp_path):
        cnpj_norm = "16670085000155"
        (tmp_path / f"{cnpj_norm}.json").write_text(
            json.dumps({"cnae_fiscal": 3514000, "cnae_fiscal_descricao": "Energia"}),
            encoding="utf-8",
        )
        chamadas: list[str] = []
        monkeypatch.setattr(cnpj_mod, "_fetch_brasilapi", lambda c, **kw: chamadas.append(c) or {})
        cad = fetch_cadastro_cnpj(cnpj_norm)
        assert cad == {"cnae_fiscal": 3514000, "cnae_fiscal_descricao": "Energia"}
        assert chamadas == []

    def test_cache_miss_chama_api_e_grava(self, monkeypatch, tmp_path):
        cnpj_norm = "02302100000106"
        payload = {"cnae_fiscal": 3514000, "cnae_fiscal_descricao": "Distribuição"}
        monkeypatch.setattr(cnpj_mod, "_fetch_brasilapi", lambda c, **kw: payload)
        cad = fetch_cadastro_cnpj(cnpj_norm)
        assert cad == payload
        # Verifica cache em disco
        cached = json.loads((tmp_path / f"{cnpj_norm}.json").read_text())
        assert cached == payload

    def test_404_retorna_none_com_cache_negativo(self, monkeypatch, tmp_path):
        """D22-polish.13: 404/429 grava cache negativo (TTL curto) para
        evitar que CNPJs que falham fiquem batendo API a cada request.

        Antes do polish.13, miss não cacheava → 2ª chamada com 100 CNPJs
        ruins gastava 7s em vão.
        """
        cnpj_norm = "00000000000000"
        chamadas: list[str] = []
        def fake(c, **kw):
            chamadas.append(c)
            return None
        monkeypatch.setattr(cnpj_mod, "_fetch_brasilapi", fake)

        # 1ª chamada bate API e cacheia o miss
        assert fetch_cadastro_cnpj(cnpj_norm) is None
        assert (tmp_path / f"{cnpj_norm}.json").exists()
        assert len(chamadas) == 1

        # 2ª chamada usa cache negativo — nada de API
        assert fetch_cadastro_cnpj(cnpj_norm) is None
        assert len(chamadas) == 1

    def test_excecao_de_rede_silencia(self, monkeypatch):
        def boom(c, **kw):
            raise httpx.HTTPError("offline")
        monkeypatch.setattr(cnpj_mod, "_fetch_brasilapi", boom)
        assert fetch_cadastro_cnpj("16670085000155") is None


class TestFetchSetorAtalho:
    @pytest.fixture(autouse=True)
    def _no_cache(self, tmp_path, monkeypatch):
        monkeypatch.setattr(cnpj_mod, "CACHE_DIR", tmp_path)

    def test_resolve_setor_e_descricao(self, monkeypatch):
        monkeypatch.setattr(
            cnpj_mod, "_fetch_brasilapi",
            lambda c, **kw: {
                "cnae_fiscal": 3514000,
                "cnae_fiscal_descricao": "Distribuição de energia elétrica",
            },
        )
        setor, desc = fetch_setor("02.302.100/0001-06")
        assert setor == "Energia"
        assert desc == "Distribuição de energia elétrica"

    def test_cnpj_sem_cadastro_retorna_par_none(self, monkeypatch):
        monkeypatch.setattr(cnpj_mod, "_fetch_brasilapi", lambda c, **kw: None)
        assert fetch_setor("00000000000000") == (None, None)
