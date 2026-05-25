"""Gate de qualidade pós-LLM para extração de prospecto (§4.4 do plano).

Antes de promover uma extração para `status='OK'` (e portanto fazer
`taxa_estimada=False` no Screener), validamos:

- **Range numérico** — rejeita hallucination grosseira do LLM (taxa
  fora de [-2pp, +15pp], % CDI fora de [50%, 200%], prazo fora de
  [6, 360]).
- **Whitelist de indexador** — só permitimos "CDI", "IPCA+", "Prefixado".
  Garantida pelo `Literal` no schema Pydantic (caller invariável).
- **Coerência entre campos** — não pode ter `spread_pp` e
  `percentual_cdi` ao mesmo tempo; `Prefixado` exige `taxa_prefixada_pct`.

Regra de decisão final (decidida no caller pipeline):

- 0 erros + `trecho_da_taxa` não-vazio → `confidence='alta'`, `status='OK'`.
- 0 erros + sem trecho → `confidence='media'`, `status='OK'`.
- 1 erro → descarta extração, mantém estimativa (não vai pro DB).
- 2+ erros → `status='QUARENTENA'` (vai pro DB para auditoria, não é usado).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from backend.core.prospecto_schemas import (
    TermosEmissaoFII,
    TermosOfertaRF,
    TermosOfertaRV,
)

TipoOferta = Literal["rf", "fii", "rv"]


# ============================================================
# Ranges canônicos
# ============================================================

# Spread sobre indexador (pp/ano). Negativo só faz sentido em distorção
# grave de mercado — aceitamos até -2pp por margem; acima disso é hallucination.
RANGE_SPREAD_PP = (-2.0, 15.0)

# % CDI: emissões reais ficam tipicamente entre 80% (high grade) e 150% (high yield).
# Margem de tolerância: 50%–200%.
RANGE_PERCENTUAL_CDI = (50.0, 200.0)

# Prefixado: faixa larga porque cobre vintage 2020 (≈4%) até pico de Selic 2026 (≈15%).
# Aceitamos 4–25%.
RANGE_TAXA_PREFIXADA = (4.0, 25.0)

# Prazo: emissões reais brasileiras vão de 1.5 anos (18m) a 30 anos (CRI longo).
# Aceitamos [6, 360] como no plano.
RANGE_PRAZO_MESES = (6, 360)

# Taxa de administração FII: tipicamente 0.5%–2.0% a.a. Margem 0.1%–5%.
RANGE_TAXA_ADM_FII = (0.1, 5.0)

# RV (6.1) — ranges para faixa indicativa, lock-up, free float, lote.
RANGE_PRECO_BRL = (0.10, 10_000.0)         # ações típicas R$ 1–500; BDR pode bater milhares
RANGE_LOCKUP_MESES = (0, 60)                # lock-up típico 6–18m; teto 5 anos
RANGE_FREE_FLOAT_PCT = (0.0, 100.0)
RANGE_LOTE_PCT = (0.0, 50.0)                # greenshoe e hot issue raramente > 35%
RANGE_QTD_ACOES = (1e3, 1e12)               # 1 mil a 1 trilhão de ações (cobre todos os emissores brasileiros)


# Whitelist de indexador. O schema Pydantic já trava (Literal) — esta lista
# vive aqui pra documentar e para o caller poder importar.
INDEXADORES_OK = {"CDI", "IPCA+", "Prefixado"}


# ============================================================
# Resultado da validação
# ============================================================

@dataclass(frozen=True)
class ValidationResult:
    """Saída da validação. `decisao` resume o status sugerido para o repo."""

    erros: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)
    indexador_normalizado: str | None = None

    @property
    def n_erros(self) -> int:
        return len(self.erros)

    @property
    def decisao(self) -> Literal["OK", "DESCARTAR", "QUARENTENA"]:
        if self.n_erros == 0:
            return "OK"
        if self.n_erros == 1:
            return "DESCARTAR"
        return "QUARENTENA"

    def confidence(self, *, tem_trecho: bool) -> Literal["alta", "media", "baixa"]:
        if self.n_erros > 0:
            return "baixa"
        return "alta" if tem_trecho else "media"


# ============================================================
# API pública
# ============================================================

def validar(
    termos: TermosOfertaRF | TermosEmissaoFII | TermosOfertaRV,
    tipo: TipoOferta,
) -> ValidationResult:
    """Roda os checks do §4.4 sobre o objeto Pydantic.

    Não muta `termos` — devolve o indexador em
    `result.indexador_normalizado` (mero passthrough; o `Literal` do
    Pydantic já garante a whitelist).
    """
    if tipo == "rf":
        return _validar_rf(termos)  # type: ignore[arg-type]
    if tipo == "rv":
        return _validar_rv(termos)  # type: ignore[arg-type]
    return _validar_fii(termos)  # type: ignore[arg-type]


# ============================================================
# Implementação RF
# ============================================================

def _validar_rf(t: TermosOfertaRF) -> ValidationResult:
    erros: list[str] = []
    avisos: list[str] = []

    # 1. Indexador — Pydantic Literal já valida; aqui só passamos adiante
    #    para o caller usar no DB.
    indexador_norm: str | None = t.indexador

    # 2. Mutex spread_pp vs percentual_cdi
    if t.spread_pp is not None and t.percentual_cdi is not None:
        erros.append(
            "spread_pp e percentual_cdi preenchidos simultaneamente — "
            "a remuneração é uma OU outra, não as duas."
        )

    # 3. Range spread_pp
    if t.spread_pp is not None and not _in_range(t.spread_pp, RANGE_SPREAD_PP):
        erros.append(
            f"spread_pp fora do range esperado {RANGE_SPREAD_PP}: {t.spread_pp}"
        )

    # 4. Range percentual_cdi
    if t.percentual_cdi is not None and not _in_range(
        t.percentual_cdi, RANGE_PERCENTUAL_CDI
    ):
        erros.append(
            f"percentual_cdi fora do range esperado {RANGE_PERCENTUAL_CDI}: "
            f"{t.percentual_cdi}"
        )

    # 5. Range taxa_prefixada_pct
    if t.taxa_prefixada_pct is not None and not _in_range(
        t.taxa_prefixada_pct, RANGE_TAXA_PREFIXADA
    ):
        erros.append(
            f"taxa_prefixada_pct fora do range {RANGE_TAXA_PREFIXADA}: "
            f"{t.taxa_prefixada_pct}"
        )

    # 6. Coerência indexador ↔ campo da taxa
    if indexador_norm == "Prefixado" and t.taxa_prefixada_pct is None:
        erros.append(
            "indexador='Prefixado' exige taxa_prefixada_pct preenchido"
        )
    if indexador_norm == "IPCA+" and t.spread_pp is None:
        avisos.append(
            "indexador='IPCA+' sem spread_pp — extração incompleta, mas não bloqueia"
        )
    if indexador_norm == "CDI" and t.spread_pp is None and t.percentual_cdi is None:
        avisos.append(
            "indexador='CDI' sem spread_pp nem percentual_cdi — extração incompleta"
        )

    # 7. Range prazo
    if t.prazo_meses is not None and not _in_range_int(t.prazo_meses, RANGE_PRAZO_MESES):
        erros.append(
            f"prazo_meses fora do range {RANGE_PRAZO_MESES}: {t.prazo_meses}"
        )

    # 8. Pelo menos um termo de remuneração presente — senão a extração não
    #    serve para o screener (taxa_estimada continua True por falta de input).
    sem_remuneracao = (
        t.spread_pp is None
        and t.percentual_cdi is None
        and t.taxa_prefixada_pct is None
    )
    if sem_remuneracao:
        erros.append(
            "nenhum campo de remuneração preenchido (spread_pp, percentual_cdi, "
            "taxa_prefixada_pct) — extração não serve ao screener"
        )

    return ValidationResult(
        erros=erros,
        avisos=avisos,
        indexador_normalizado=indexador_norm,
    )


# ============================================================
# Implementação FII
# ============================================================

def _validar_fii(t: TermosEmissaoFII) -> ValidationResult:
    erros: list[str] = []
    avisos: list[str] = []

    # 1. Range taxa de administração
    if t.taxa_administracao_anual_pct is not None and not _in_range(
        t.taxa_administracao_anual_pct, RANGE_TAXA_ADM_FII
    ):
        erros.append(
            f"taxa_administracao_anual_pct fora do range {RANGE_TAXA_ADM_FII}: "
            f"{t.taxa_administracao_anual_pct}"
        )

    # 2. Pelo menos um termo principal — senão extração não acrescenta vs estimativa
    sem_principais = (
        t.taxa_administracao_anual_pct is None
        and t.segmento_prospecto is None
        and t.politica_distribuicao is None
    )
    if sem_principais:
        erros.append(
            "nenhum termo principal de FII preenchido (taxa_adm, segmento, política) — "
            "extração não acrescenta vs estimativa"
        )

    # 3. Custos absolutos coerentes (>0 quando presentes)
    if t.custo_estruturacao_brl is not None and t.custo_estruturacao_brl <= 0:
        avisos.append(
            f"custo_estruturacao_brl não-positivo: {t.custo_estruturacao_brl}"
        )
    if t.custo_distribuicao_brl is not None and t.custo_distribuicao_brl <= 0:
        avisos.append(
            f"custo_distribuicao_brl não-positivo: {t.custo_distribuicao_brl}"
        )

    return ValidationResult(erros=erros, avisos=avisos, indexador_normalizado=None)


# ============================================================
# Implementação RV (6.1)
# ============================================================

def _validar_rv(t: TermosOfertaRV) -> ValidationResult:
    erros: list[str] = []
    avisos: list[str] = []

    # 1. Ranges de preço
    for nome, valor in (
        ("preco_minimo", t.preco_minimo),
        ("preco_maximo", t.preco_maximo),
        ("preco_definido", t.preco_definido),
    ):
        if valor is not None and not _in_range(valor, RANGE_PRECO_BRL):
            erros.append(f"{nome} fora do range {RANGE_PRECO_BRL}: {valor}")

    # 2. Coerência preco_min ≤ preco_max
    if (
        t.preco_minimo is not None
        and t.preco_maximo is not None
        and t.preco_minimo > t.preco_maximo
    ):
        erros.append(
            f"preco_minimo ({t.preco_minimo}) > preco_maximo ({t.preco_maximo})"
        )

    # 3. Lock-up
    if t.lockup_meses is not None and not _in_range_int(t.lockup_meses, RANGE_LOCKUP_MESES):
        erros.append(f"lockup_meses fora do range {RANGE_LOCKUP_MESES}: {t.lockup_meses}")

    # 4. Free float
    if t.free_float_pos_pct is not None and not _in_range(
        t.free_float_pos_pct, RANGE_FREE_FLOAT_PCT
    ):
        erros.append(
            f"free_float_pos_pct fora do range {RANGE_FREE_FLOAT_PCT}: {t.free_float_pos_pct}"
        )

    # 5. Lote suplementar/adicional
    for nome, valor in (
        ("lote_suplementar_pct", t.lote_suplementar_pct),
        ("lote_adicional_pct", t.lote_adicional_pct),
    ):
        if valor is not None and not _in_range(valor, RANGE_LOTE_PCT):
            erros.append(f"{nome} fora do range {RANGE_LOTE_PCT}: {valor}")

    # 6. Qtd de ações existentes
    if t.qtd_acoes_existentes is not None and not _in_range(
        t.qtd_acoes_existentes, RANGE_QTD_ACOES
    ):
        erros.append(
            f"qtd_acoes_existentes fora do range {RANGE_QTD_ACOES}: {t.qtd_acoes_existentes}"
        )

    # 7. Pelo menos um campo principal — senão a extração não acrescenta vs cadastro CVM.
    sem_principais = (
        t.preco_minimo is None
        and t.preco_maximo is None
        and t.preco_definido is None
        and t.lockup_meses is None
        and t.qtd_acoes_existentes is None
        and t.destinacao_recursos is None
    )
    if sem_principais:
        erros.append(
            "nenhum termo principal de RV preenchido (faixa, lock-up, diluição, destinação) "
            "— extração não acrescenta vs cadastro CVM"
        )

    return ValidationResult(erros=erros, avisos=avisos, indexador_normalizado=None)


# ============================================================
# Helpers
# ============================================================

def _in_range(valor: float, intervalo: tuple[float, float]) -> bool:
    lo, hi = intervalo
    return lo <= valor <= hi


def _in_range_int(valor: int, intervalo: tuple[int, int]) -> bool:
    lo, hi = intervalo
    return lo <= valor <= hi
