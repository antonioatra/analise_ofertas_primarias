"""Conector BCB — SGS (séries) + Olinda (expectativas Focus).

Fonte real e estável para SELIC, IPCA e CDI. Sem auth em ambos.

- SGS — https://www3.bcb.gov.br/sgspub/ — séries temporais consolidadas.
- Olinda Expectativas — https://olinda.bcb.gov.br/olinda/servico/Expectativas/
  versao/v1 — endpoint oficial das expectativas Focus, OData/JSON.

D4 (parecer sênior 06/05): Focus IPCA migrou da SGS 4188 (heurística
`>= 2.0` que suprimia valores legítimos em ciclo de queda) para o
Olinda `ExpectativasMercadoTop5Anuais`. IPCA 12m acumulado passou a usar
a série SGS 4427 (consolidada pelo próprio BCB) com fallback de composição
sobre a 433.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime
from functools import lru_cache
from typing import Any

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

logger = logging.getLogger(__name__)

BCB_API_BASE = "https://api.bcb.gov.br/dados/serie"
OLINDA_EXPECTATIVAS_BASE = (
    "https://olinda.bcb.gov.br/olinda/servico/Expectativas/versao/v1/odata"
)

# Códigos SGS
SERIE_SELIC_ANUALIZADA = 1178   # SELIC anualizada base 252 (% a.a.) — diário
SERIE_IPCA_MENSAL = 433         # IPCA variação mensal (%) — mensal
# IPCA variação % acumulada 12 meses — mensal.
# Originalmente usávamos SGS 4427 (D4), mas em 22/05/2026 descobrimos que o BCB
# congelou essa série em 12/2014 e o último ponto devolve número-índice
# (195790), não variação %. Trocado para SGS 13522, que mantém o cálculo vivo
# (4.39% em 04/2026). Sanity check no `_ipca_acumulado_12m` rejeita valores
# fora da banda razoável (impede regressão se a série virar índice de novo).
SERIE_IPCA_ACUM_12M = 13522
SERIE_CDI_DIARIO = 12           # Taxa CDI (% a.d.) — diário
SERIE_USD_PTAX_VENDA = 1        # USD/BRL PTAX venda (R$) — diário
SERIE_FOCUS_SELIC_12M = 4189    # Expectativa Focus SELIC fim 12m (% a.a.)
# Focus IPCA agora via Olinda (ExpectativasMercadoTop5Anuais); 4188 desuso.


class BCBConnectorError(RuntimeError):
    """Erro irrecuperável do conector BCB."""


@dataclass(frozen=True)
class MacroSnapshotBCB:
    """Snapshot de macro vindo do BCB SGS (dados reais)."""
    selic_atual: float
    ipca_12m: float
    cdi_anualizado: float
    dolar_venda: float | None         # USD/BRL PTAX venda
    selic_proj_12m: float | None      # expectativa Focus
    ipca_proj_12m: float | None       # expectativa Focus
    data_atualizacao: str             # ISO date da última observação SELIC

    def to_termometro_overrides(self) -> dict[str, Any]:
        """Devolve dict pronto para hidratar `Termometro` do mock.

        Inclui apenas campos com valor não-nulo, pra preservar o mock como
        fallback dos campos que falharem na coleta real.
        """
        ov: dict[str, Any] = {
            "selic_atual": round(self.selic_atual, 2),
            "ipca_12m": round(self.ipca_12m, 2),
        }
        if self.dolar_venda is not None:
            ov["dolar"] = round(self.dolar_venda, 4)
        if self.selic_proj_12m is not None:
            ov["selic_projecao_12m"] = round(self.selic_proj_12m, 2)
        if self.ipca_proj_12m is not None:
            ov["ipca_projecao"] = round(self.ipca_proj_12m, 2)
        return ov


@retry(
    retry=retry_if_exception_type((httpx.HTTPError, httpx.TimeoutException)),
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=0.5, min=1, max=4),
    reraise=True,
)
def _fetch_serie(codigo: int, ultimos_n: int = 1, timeout: float = 5.0) -> list[dict]:
    """Busca últimas N observações de uma série SGS.

    Cada item: {"data": "DD/MM/YYYY", "valor": "string"}.
    """
    url = f"{BCB_API_BASE}/bcdata.sgs.{codigo}/dados/ultimos/{ultimos_n}"
    resp = httpx.get(url, params={"formato": "json"}, timeout=timeout)
    resp.raise_for_status()
    payload = resp.json()
    if not isinstance(payload, list):
        raise BCBConnectorError(f"Resposta inesperada da série {codigo}: {payload!r}")
    return payload


def _selic_atual() -> tuple[float, str]:
    pontos = _fetch_serie(SERIE_SELIC_ANUALIZADA, ultimos_n=1)
    if not pontos:
        raise BCBConnectorError("Série SELIC vazia")
    p = pontos[-1]
    return float(p["valor"]), _to_iso(p["data"])


def _cdi_anualizado() -> float:
    """CDI diário → anualizado base 252.

    Fórmula: (1 + cdi_d/100)^252 - 1.
    """
    pontos = _fetch_serie(SERIE_CDI_DIARIO, ultimos_n=1)
    if not pontos:
        raise BCBConnectorError("Série CDI vazia")
    cdi_diario = float(pontos[-1]["valor"])
    return ((1 + cdi_diario / 100) ** 252 - 1) * 100


def _ipca_acumulado_12m() -> float:
    """IPCA variação % acumulada em 12 meses.

    Primeiro tenta a série SGS consolidada pelo BCB (13522). Se falhar
    /voltar vazia/sair fora da banda esperada (sanity check), cai no
    fallback de composição manual sobre 12 observações da série 433:
    ∏(1 + ipca_mes_i/100) - 1.

    Sanity check (D22-polish.4 — 22/05/2026): IPCA 12m no Brasil moderno
    fica em [-2%, 25%]. Valores fora da banda quase certamente indicam
    que a série virou número-índice (como aconteceu com SGS 4427 quando
    foi descontinuada em 2014 e passou a devolver 195790).
    """
    try:
        pontos = _fetch_serie(SERIE_IPCA_ACUM_12M, ultimos_n=1)
        if pontos:
            valor = float(pontos[-1]["valor"])
            if -2.0 <= valor <= 25.0:
                return valor
            logger.warning(
                "IPCA 12m via SGS %d devolveu %.2f%% (fora da banda razoável "
                "[-2, 25] — provável mudança de unidade no BCB); compondo "
                "manualmente sobre 433.",
                SERIE_IPCA_ACUM_12M, valor,
            )
    except (httpx.HTTPError, httpx.TimeoutException, BCBConnectorError, KeyError, ValueError) as exc:
        logger.info(
            "IPCA 12m via SGS %d falhou (%s); compondo manualmente sobre 433",
            SERIE_IPCA_ACUM_12M, exc,
        )

    pontos = _fetch_serie(SERIE_IPCA_MENSAL, ultimos_n=12)
    if len(pontos) < 12:
        raise BCBConnectorError(f"IPCA: esperava 12 meses, recebi {len(pontos)}")
    acumulado = 1.0
    for p in pontos:
        acumulado *= 1 + float(p["valor"]) / 100
    return (acumulado - 1) * 100


def _dolar_ptax() -> float | None:
    """USD/BRL PTAX venda fim-de-dia (BCB SGS série 1)."""
    try:
        pontos = _fetch_serie(SERIE_USD_PTAX_VENDA, ultimos_n=1)
        return float(pontos[-1]["valor"]) if pontos else None
    except (httpx.HTTPError, BCBConnectorError, KeyError, ValueError) as exc:
        logger.warning("PTAX venda: falhou (%s)", exc)
        return None


def _focus_selic_12m() -> float | None:
    """Expectativa Focus SELIC fim 12m (média da pesquisa Focus)."""
    try:
        pontos = _fetch_serie(SERIE_FOCUS_SELIC_12M, ultimos_n=1)
        return float(pontos[-1]["valor"]) if pontos else None
    except (httpx.HTTPError, BCBConnectorError, KeyError, ValueError) as exc:
        logger.warning("Focus SELIC 12m: falhou (%s)", exc)
        return None


def _focus_ipca_anual(ano: int | None = None) -> float | None:
    """Expectativa Focus IPCA fim-de-ano (Mediana Top 5) via Olinda.

    Endpoint OData `ExpectativasMercadoTop5Anuais`. Filtra Indicador=IPCA
    e DataReferencia=ano corrente, pega a observação mais recente.
    Devolve `Mediana` (best-effort: None em falha de rede/parse).

    Substitui a série SGS 4188 (D4 / parecer sênior 06/05): a 4188 misturava
    projeção mensal e 12m e exigia heurística `>= 2.0` que suprimia valores
    legítimos em ciclo de queda do IPCA.
    """
    ano = ano if ano is not None else date.today().year
    url = f"{OLINDA_EXPECTATIVAS_BASE}/ExpectativasMercadoTop5Anuais"
    params = {
        "$filter": f"Indicador eq 'IPCA' and DataReferencia eq '{ano}'",
        "$orderby": "Data desc",
        "$top": "1",
        "$format": "json",
    }
    try:
        resp = httpx.get(url, params=params, timeout=5.0)
        resp.raise_for_status()
        items = resp.json().get("value") or []
        if not items:
            logger.info("Olinda Focus IPCA %s: sem observações", ano)
            return None
        mediana = items[0].get("Mediana")
        return float(mediana) if mediana is not None else None
    except (httpx.HTTPError, httpx.TimeoutException, ValueError, KeyError, TypeError) as exc:
        logger.warning("Olinda Focus IPCA: falhou (%s)", exc)
        return None


def _to_iso(data_br: str) -> str:
    """Converte 'DD/MM/YYYY' → 'YYYY-MM-DD'."""
    return datetime.strptime(data_br, "%d/%m/%Y").date().isoformat()


# ============================================================
# API pública (com cache e fallback)
# ============================================================

_SNAPSHOT_TTL_S = 15 * 60  # 15min — equilibra "dados frescos" com "não martelar BCB"
_snapshot_cache: tuple[float, MacroSnapshotBCB | None] | None = None


def _snapshot_cache_clear() -> None:
    """Reset do cache em RAM — usado em testes ou pelo endpoint admin."""
    global _snapshot_cache
    _snapshot_cache = None


def fetch_macro_snapshot(_cache_bust: int = 0) -> MacroSnapshotBCB | None:
    """Busca snapshot completo do BCB.

    Cache TTL 15min. Substituiu `lru_cache` em D22-polish.11 — aquele só
    invalidava em restart do processo, daí fixes de schema (IPCA 4427→13522
    em polish.4) precisavam matar o backend pra aparecer. TTL pega no
    máximo 15min após o fix entrar.

    `_cache_bust` força refresh (compat com chamadas que passavam o arg).
    Devolve None em caso de falha (após retries) — chamador usa fallback.
    """
    global _snapshot_cache
    import time as _t
    now = _t.time()
    if (
        _cache_bust == 0
        and _snapshot_cache is not None
        and (now - _snapshot_cache[0]) < _SNAPSHOT_TTL_S
    ):
        return _snapshot_cache[1]
    try:
        selic, data_iso = _selic_atual()
        cdi = _cdi_anualizado()
        ipca = _ipca_acumulado_12m()
        # Os 3 abaixo são best-effort — falham silenciosamente
        dolar = _dolar_ptax()
        selic_proj = _focus_selic_12m()
        ipca_proj = _focus_ipca_anual()
        snap = MacroSnapshotBCB(
            selic_atual=selic,
            ipca_12m=ipca,
            cdi_anualizado=cdi,
            dolar_venda=dolar,
            selic_proj_12m=selic_proj,
            ipca_proj_12m=ipca_proj,
            data_atualizacao=data_iso,
        )
        logger.info(
            "BCB snapshot OK: SELIC=%.2f IPCA12m=%.2f CDI=%.2f USD=%s SELIC12m_focus=%s IPCA12m_focus=%s",
            selic, ipca, cdi, dolar, selic_proj, ipca_proj,
        )
        _snapshot_cache = (now, snap)
        return snap
    except (httpx.HTTPError, httpx.TimeoutException, BCBConnectorError, KeyError, ValueError) as exc:
        logger.warning("BCB snapshot falhou (%s); usando fallback", exc)
        return None


# Backwards-compat: testes existentes chamam `fetch_macro_snapshot.cache_clear()`.
fetch_macro_snapshot.cache_clear = _snapshot_cache_clear  # type: ignore[attr-defined]
