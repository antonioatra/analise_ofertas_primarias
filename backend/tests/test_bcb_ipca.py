"""Testes do bcb.py — foco no D4 (IPCA 12m via 4427 e Focus via Olinda).

Não bate em rede: monkeypatch de `_fetch_serie` (SGS) e `httpx.get`
(Olinda OData) por fakes controlados.
"""
from __future__ import annotations

from datetime import date

import httpx
import pytest

from backend.ingestion.macro import bcb


# ============================================================
# Helpers
# ============================================================

class _FakeResponse:
    """Resposta httpx mínima — apenas o que `_focus_ipca_anual` usa."""

    def __init__(self, *, json_data=None, status_code: int = 200, raise_status: Exception | None = None):
        self._json = json_data
        self.status_code = status_code
        self._raise = raise_status

    def raise_for_status(self) -> None:
        if self._raise is not None:
            raise self._raise

    def json(self):
        if self._json is None:
            raise ValueError("payload sem JSON")
        return self._json


def _fake_get(*, response: _FakeResponse | None = None, raise_call: Exception | None = None):
    """Constrói um httpx.get fake. Captura args para asserts."""
    calls: list[dict] = []

    def get(url, params=None, timeout=None, **kw):
        calls.append({"url": url, "params": params, "timeout": timeout})
        if raise_call is not None:
            raise raise_call
        return response

    get.calls = calls  # type: ignore[attr-defined]
    return get


@pytest.fixture(autouse=True)
def _clear_snapshot_cache():
    """fetch_macro_snapshot é lru_cache; limpamos entre testes."""
    bcb.fetch_macro_snapshot.cache_clear()
    yield
    bcb.fetch_macro_snapshot.cache_clear()


# ============================================================
# _ipca_acumulado_12m — caminho 4427 → fallback 433
# ============================================================

class TestIpcaAcumulado12m:
    def test_usa_serie_4427_quando_disponivel(self, monkeypatch):
        """Caminho feliz: 4427 retorna valor; 433 nem é consultada."""
        chamadas: list[int] = []

        def fake_fetch(codigo, ultimos_n=1, timeout=5.0):
            chamadas.append(codigo)
            if codigo == bcb.SERIE_IPCA_ACUM_12M:
                return [{"data": "01/04/2026", "valor": "4.23"}]
            raise AssertionError(f"não deveria consultar série {codigo}")

        monkeypatch.setattr(bcb, "_fetch_serie", fake_fetch)
        assert bcb._ipca_acumulado_12m() == pytest.approx(4.23)
        assert chamadas == [bcb.SERIE_IPCA_ACUM_12M], "deveria pular o fallback"

    def test_fallback_para_composicao_quando_4427_falha(self, monkeypatch):
        """4427 estoura HTTPError → cai na composição sobre 12 meses da 433."""
        # 12 meses com 0,5% cada → (1.005)^12 - 1 ≈ 6,1678%
        mensal = [{"data": f"{i:02d}/01/2026", "valor": "0.5"} for i in range(1, 13)]

        def fake_fetch(codigo, ultimos_n=1, timeout=5.0):
            if codigo == bcb.SERIE_IPCA_ACUM_12M:
                raise httpx.HTTPError("4427 fora do ar")
            if codigo == bcb.SERIE_IPCA_MENSAL:
                assert ultimos_n == 12
                return mensal
            raise AssertionError(codigo)

        monkeypatch.setattr(bcb, "_fetch_serie", fake_fetch)
        result = bcb._ipca_acumulado_12m()
        assert result == pytest.approx(6.1678, abs=1e-3)

    def test_fallback_quando_4427_volta_vazia(self, monkeypatch):
        """Resposta `[]` da 4427 também cai pro fallback (não levanta)."""
        mensal = [{"data": f"{i:02d}/01/2026", "valor": "0.4"} for i in range(1, 13)]

        def fake_fetch(codigo, ultimos_n=1, timeout=5.0):
            if codigo == bcb.SERIE_IPCA_ACUM_12M:
                return []
            return mensal

        monkeypatch.setattr(bcb, "_fetch_serie", fake_fetch)
        assert bcb._ipca_acumulado_12m() == pytest.approx(4.9070, abs=1e-3)

    def test_propaga_quando_fallback_433_tem_menos_de_12_meses(self, monkeypatch):
        """Se 4427 falhar e 433 vier curta, levanta BCBConnectorError."""
        def fake_fetch(codigo, ultimos_n=1, timeout=5.0):
            if codigo == bcb.SERIE_IPCA_ACUM_12M:
                raise httpx.HTTPError("fora do ar")
            return [{"data": "01/01/2026", "valor": "0.3"}] * 5  # só 5 meses

        monkeypatch.setattr(bcb, "_fetch_serie", fake_fetch)
        with pytest.raises(bcb.BCBConnectorError, match="esperava 12 meses"):
            bcb._ipca_acumulado_12m()

    def test_sanity_check_rejeita_valor_fora_da_banda(self, monkeypatch):
        """D22-polish.4 — Se a série 12m devolver valor fora de [-2, 25], cai
        no fallback. Reproduz o caso real onde SGS 4427 foi descontinuada e
        passou a devolver número-índice (195790)."""
        mensal = [{"data": f"{i:02d}/01/2026", "valor": "0.3"} for i in range(1, 13)]

        def fake_fetch(codigo, ultimos_n=1, timeout=5.0):
            if codigo == bcb.SERIE_IPCA_ACUM_12M:
                # número-índice impossível como variação 12m
                return [{"data": "01/12/2014", "valor": "195790"}]
            if codigo == bcb.SERIE_IPCA_MENSAL:
                return mensal
            raise AssertionError(codigo)

        monkeypatch.setattr(bcb, "_fetch_serie", fake_fetch)
        # 12 × 0,3% compostos ≈ 3,66% (dentro da banda razoável)
        assert bcb._ipca_acumulado_12m() == pytest.approx(3.6597, abs=1e-3)


# ============================================================
# _focus_ipca_anual — Olinda OData
# ============================================================

class TestFocusIpcaAnual:
    def test_devolve_mediana_quando_olinda_responde(self, monkeypatch):
        payload = {
            "@odata.context": "...",
            "value": [
                {"Indicador": "IPCA", "Data": "2026-05-09",
                 "DataReferencia": "2026", "Mediana": 4.15, "Media": 4.21},
            ],
        }
        fake = _fake_get(response=_FakeResponse(json_data=payload))
        monkeypatch.setattr(bcb.httpx, "get", fake)

        assert bcb._focus_ipca_anual(ano=2026) == pytest.approx(4.15)

    def test_chama_endpoint_olinda_top5(self, monkeypatch):
        """Sanity: URL e filtro OData estão certos."""
        fake = _fake_get(response=_FakeResponse(json_data={"value": []}))
        monkeypatch.setattr(bcb.httpx, "get", fake)

        bcb._focus_ipca_anual(ano=2027)

        assert len(fake.calls) == 1
        call = fake.calls[0]
        assert "ExpectativasMercadoTop5Anuais" in call["url"]
        assert call["url"].startswith(bcb.OLINDA_EXPECTATIVAS_BASE)
        assert call["params"]["$filter"] == "Indicador eq 'IPCA' and DataReferencia eq '2027'"
        assert call["params"]["$top"] == "1"
        assert call["params"]["$orderby"] == "Data desc"
        assert call["params"]["$format"] == "json"

    def test_usa_ano_corrente_quando_ano_nao_informado(self, monkeypatch):
        fake = _fake_get(response=_FakeResponse(json_data={"value": []}))
        monkeypatch.setattr(bcb.httpx, "get", fake)

        bcb._focus_ipca_anual()
        ano_atual = date.today().year
        assert f"DataReferencia eq '{ano_atual}'" in fake.calls[0]["params"]["$filter"]

    def test_devolve_None_quando_olinda_responde_vazio(self, monkeypatch):
        fake = _fake_get(response=_FakeResponse(json_data={"value": []}))
        monkeypatch.setattr(bcb.httpx, "get", fake)
        assert bcb._focus_ipca_anual(ano=2026) is None

    def test_devolve_None_quando_mediana_null(self, monkeypatch):
        payload = {"value": [{"Indicador": "IPCA", "Mediana": None}]}
        fake = _fake_get(response=_FakeResponse(json_data=payload))
        monkeypatch.setattr(bcb.httpx, "get", fake)
        assert bcb._focus_ipca_anual(ano=2026) is None

    def test_devolve_None_em_http_error(self, monkeypatch):
        """Best-effort: falha de rede vira None, não levanta."""
        fake = _fake_get(raise_call=httpx.ConnectError("DNS"))
        monkeypatch.setattr(bcb.httpx, "get", fake)
        assert bcb._focus_ipca_anual(ano=2026) is None

    def test_devolve_None_em_status_4xx_5xx(self, monkeypatch):
        resp = _FakeResponse(
            status_code=503,
            raise_status=httpx.HTTPStatusError(
                "503", request=httpx.Request("GET", "http://x"),
                response=httpx.Response(503),
            ),
        )
        fake = _fake_get(response=resp)
        monkeypatch.setattr(bcb.httpx, "get", fake)
        assert bcb._focus_ipca_anual(ano=2026) is None

    def test_nao_aplica_heuristica_de_2_pct(self, monkeypatch):
        """Crítica do parecer: valor < 2% deve aparecer (sem heurística).

        Em ciclo de queda do IPCA, mediana legítima pode cair < 2%.
        A 4188 com `if valor >= 2.0` suprimia esse número — a substituição
        por Olinda elimina o filtro.
        """
        payload = {"value": [{"Mediana": 1.85}]}
        fake = _fake_get(response=_FakeResponse(json_data=payload))
        monkeypatch.setattr(bcb.httpx, "get", fake)
        assert bcb._focus_ipca_anual(ano=2026) == pytest.approx(1.85)


# ============================================================
# fetch_macro_snapshot — integra tudo, garante que campos novos descem
# ============================================================

class TestSnapshotIntegra:
    def test_snapshot_usa_focus_anual_em_vez_de_4188(self, monkeypatch):
        """Garantia de wiring: snapshot.ipca_proj_12m vem do Olinda."""
        def fake_fetch(codigo, ultimos_n=1, timeout=5.0):
            if codigo == bcb.SERIE_SELIC_ANUALIZADA:
                return [{"data": "10/05/2026", "valor": "10.50"}]
            if codigo == bcb.SERIE_CDI_DIARIO:
                return [{"data": "10/05/2026", "valor": "0.0395"}]
            if codigo == bcb.SERIE_IPCA_ACUM_12M:
                return [{"data": "01/04/2026", "valor": "4.10"}]
            if codigo == bcb.SERIE_USD_PTAX_VENDA:
                return [{"data": "10/05/2026", "valor": "5.0721"}]
            if codigo == bcb.SERIE_FOCUS_SELIC_12M:
                return [{"data": "10/05/2026", "valor": "9.50"}]
            raise AssertionError(f"chamada inesperada à série {codigo}")

        olinda_get = _fake_get(response=_FakeResponse(
            json_data={"value": [{"Mediana": 3.92}]},
        ))
        monkeypatch.setattr(bcb, "_fetch_serie", fake_fetch)
        monkeypatch.setattr(bcb.httpx, "get", olinda_get)

        snap = bcb.fetch_macro_snapshot()

        assert snap is not None
        assert snap.ipca_12m == pytest.approx(4.10)
        assert snap.ipca_proj_12m == pytest.approx(3.92)
        assert "ExpectativasMercadoTop5Anuais" in olinda_get.calls[0]["url"]

    def test_snapshot_sobrevive_quando_olinda_cai(self, monkeypatch):
        """Focus IPCA é best-effort: Olinda offline não derruba o snapshot."""
        def fake_fetch(codigo, ultimos_n=1, timeout=5.0):
            mapping = {
                bcb.SERIE_SELIC_ANUALIZADA: [{"data": "10/05/2026", "valor": "10.50"}],
                bcb.SERIE_CDI_DIARIO: [{"data": "10/05/2026", "valor": "0.0395"}],
                bcb.SERIE_IPCA_ACUM_12M: [{"data": "01/04/2026", "valor": "4.10"}],
                bcb.SERIE_USD_PTAX_VENDA: [{"data": "10/05/2026", "valor": "5.07"}],
                bcb.SERIE_FOCUS_SELIC_12M: [{"data": "10/05/2026", "valor": "9.50"}],
            }
            return mapping[codigo]

        olinda_get = _fake_get(raise_call=httpx.ConnectError("Olinda down"))
        monkeypatch.setattr(bcb, "_fetch_serie", fake_fetch)
        monkeypatch.setattr(bcb.httpx, "get", olinda_get)

        snap = bcb.fetch_macro_snapshot()
        assert snap is not None
        assert snap.ipca_proj_12m is None
        assert snap.ipca_12m == pytest.approx(4.10)  # SGS continua OK
