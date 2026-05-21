"""Mapper OfertaCVM → Oferta com taxa estimada (D19 — Elevação a CVM real).

A CVM Resolução 160 publica a **estrutura** da oferta (emissor, CNPJ, tipo,
coordenador líder, datas, volume, flags `incentivada`/`sustentável`), mas
**não** publica taxa, indexador, prazo final, rating nem lastro detalhado —
esses só ficam firmes no prospecto/bookbuilding.

Este módulo preenche a lacuna com heurísticas **tipadas e auditáveis**:

- Indexador: padrão por tipo, calibrado contra a distribuição empírica
  brasileira 2024-2026 (debêntures incentivadas → IPCA+ por Lei 12.431;
  comuns → CDI; CRI/CRA → IPCA+; LF → CDI).
- Taxa: spread médio do tipo aplicado sobre `cdi_anualizado` do
  `MacroSnapshotBCB` (CDI ao vivo) ou expresso como spread real (IPCA+).
- Prazo: mediana empírica por tipo, com label `"n/d — ver prospecto"`.

Toda `Oferta` produzida aqui sai com `taxa_estimada=True`. A UI deve
renderizar o selo "Taxa estimada — ver prospecto" e o Raio-X deve degradar
a confiança final do waterfall para `baixa`.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta

from backend.core.math_engine import calcular_urgency_score
from backend.core.models import (
    Distribuidor,
    Indexador,
    Oferta,
    OfertaCVM,
    PerfilRisco,
    TipoOferta,
    Veredito,
)
from backend.ingestion.macro.bcb import MacroSnapshotBCB

logger = logging.getLogger(__name__)


# Indexador padrão por tipo (calibrado contra distribuição empírica 2024-2026).
INDEXADOR_PADRAO: dict[TipoOferta, Indexador] = {
    "Debênture Incentivada": "IPCA+",  # Lei 12.431 condiciona isenção ao IPCA+
    "Debênture": "CDI",
    "CRI": "IPCA+",
    "CRA": "IPCA+",
    "LF": "CDI",
}

# Spread médio por (tipo, indexador) em pontos percentuais anuais.
# Valores conservadores, centrais da distribuição observada no R160.
SPREAD_BASE_PP: dict[tuple[TipoOferta, Indexador], float] = {
    ("Debênture Incentivada", "IPCA+"): 0.60,  # IPCA + ~0,5–0,8%
    ("Debênture", "CDI"): 1.80,                # CDI + ~1,5–2,0%
    ("CRI", "IPCA+"): 0.85,                    # IPCA + ~0,7–1,0%
    ("CRA", "IPCA+"): 0.80,
    ("LF", "CDI"): 1.20,                       # CDI + ~1,0–1,5%
}

# Prazo mediano por tipo (meses). CVM não publica prazo da oferta; este é
# o ponto central da distribuição empírica.
PRAZO_MEDIANO_MESES: dict[TipoOferta, int] = {
    "Debênture Incentivada": 84,   # 7 anos típico
    "Debênture": 60,               # 5 anos
    "CRI": 96,                     # 8 anos
    "CRA": 84,
    "LF": 24,
}

# Mapeamento CVM `Valor_Mobiliario` → `TipoOferta`. FIDC e Notas Comerciais
# ficam fora porque `TipoOferta` (schema) não os contempla — entram em v1.
MAPA_VALOR_MOBILIARIO: dict[str, TipoOferta] = {
    "Debêntures": "Debênture",  # incentivada é resolvida via flag titulo_incentivado
    "CRI": "CRI",
    "Certificados de Recebíveis Imobiliários": "CRI",
    "CRA": "CRA",
    "Certificados de Recebíveis do Agronegócio": "CRA",
    "Letras Financeiras": "LF",
}


def _mapear_tipo(cvm: OfertaCVM) -> TipoOferta | None:
    """Resolve Valor_Mobiliario + flag de incentivada → TipoOferta canônico."""
    base = MAPA_VALOR_MOBILIARIO.get(cvm.valor_mobiliario.strip())
    if base is None:
        return None
    if base == "Debênture" and cvm.titulo_incentivado:
        return "Debênture Incentivada"
    return base


def _mapear_distribuidor(nome_lider: str | None) -> list[Distribuidor]:
    """Identifica os 5 distribuidores do escopo no `Nome_Lider` da CVM.

    Retorna lista vazia se o coordenador não está no escopo (ex: bancos
    regionais, family offices). UI mostra "outros" nesse caso.
    """
    if not nome_lider:
        return []
    nl = nome_lider.upper()
    distrs: list[Distribuidor] = []
    if "BTG" in nl:
        distrs.append("BTG")
    if "XP" in nl:
        distrs.append("XP")
    if "ITAU" in nl or "ITAÚ" in nl:
        distrs.append("Itaú")
    if "BRADESCO" in nl:
        distrs.append("Bradesco")
    if "INTER" in nl:
        distrs.append("Inter")
    return distrs


def estimar_taxa(
    tipo: TipoOferta,
    indexador: Indexador,
    cdi_anual: float,
    ipca_12m: float,
) -> tuple[float, str]:
    """Retorna (taxa, unidade) estimada para o (tipo, indexador) dado o macro.

    - `IPCA+`: taxa é o **spread real** (ex.: 0.85 → "IPCA + 0,85%"), unidade "%".
    - `CDI`: taxa é o **% CDI equivalente** ao CDI + spread_pp anual, unidade "% CDI".
    - `Prefixado`: somatório direto (não inferido hoje; placeholder).
    """
    spread = SPREAD_BASE_PP.get((tipo, indexador), 1.0)
    if indexador == "IPCA+":
        return (round(spread, 2), "%")
    if indexador == "CDI":
        if cdi_anual <= 0:
            return (100.0, "% CDI")
        pct_cdi = (cdi_anual + spread) / cdi_anual * 100.0
        return (round(pct_cdi, 1), "% CDI")
    # Prefixado (raramente inferível sem prospecto): proxy via CDI nominal + spread
    return (round(cdi_anual + spread, 2), "%")


def mapear(
    cvm: OfertaCVM,
    snap: MacroSnapshotBCB,
    hoje: date | None = None,
) -> Oferta | None:
    """Converte uma `OfertaCVM` em `Oferta` com taxa estimada.

    Retorna None se o `valor_mobiliario` está fora do mapa (FIDC, Notas
    Comerciais) — esses tipos voltam em v1 quando o schema for ampliado.
    """
    base = hoje or date.today()
    tipo = _mapear_tipo(cvm)
    if tipo is None:
        return None

    indexador = INDEXADOR_PADRAO.get(tipo)
    if indexador is None:
        return None

    taxa, unidade = estimar_taxa(tipo, indexador, snap.cdi_anualizado, snap.ipca_12m)

    # Janela: data_registro → data_encerramento. Fallback 5 dias se faltar.
    janela_inicio = cvm.data_registro or base
    janela_fim = cvm.data_encerramento or (base + timedelta(days=5))
    if janela_inicio > janela_fim:
        janela_inicio = janela_fim - timedelta(days=5)

    distribuidor = _mapear_distribuidor(cvm.nome_lider)

    # Score / veredito placeholder (sem prospecto não dá pra qualificar).
    # D14.5 vai compor score real quando prospecto vier em v1.
    score = 55.0
    veredito: Veredito = "Morna"
    perfil_risco: PerfilRisco = "Moderado"
    urgency = calcular_urgency_score(janela_fim, score, hoje=base)

    prazo_meses = PRAZO_MEDIANO_MESES.get(tipo, 60)
    prazo_dias = prazo_meses * 30  # aproximação para o filtro do screener
    prazo_label = "n/d — ver prospecto"

    produto_display = "Debênture Inc." if tipo == "Debênture Incentivada" else tipo

    # Validade em horas a partir de hoje até janela_fim (mínimo 24h).
    horas_ate_fim = max(1, (janela_fim - base).days) * 24

    return Oferta(
        id=f"CVM-{cvm.numero_requerimento}",
        instituicao=cvm.nome_emissor,
        emissor=cvm.nome_emissor,
        distribuidor=distribuidor,
        produto=produto_display,
        tipo=tipo,
        indexador=indexador,
        taxa=taxa,
        unidade=unidade,
        prazo_dias=prazo_dias,
        prazo_label=prazo_label,
        prazo_meses=prazo_meses,
        perfil_risco=perfil_risco,
        rating="n/d",
        spread_vs_media=0.0,
        delta_24h=0.0,
        score_oportunidade=score,
        veredito=veredito,
        validade_horas=horas_ate_fim,
        janela_inicio=janela_inicio,
        janela_fim=janela_fim,
        urgency_score=urgency,
        lastro=None,                 # CVM não publica lastro estruturado (devedor/setor/concentração)
        taxa_secundario=None,
        premio_bps=None,
        coordenadores=None,          # extração detalhada de sindicato em v1
        valor_minimo=1000.0,
        taxa_estimada=True,
        prospecto_url=None,          # URL canônica do prospecto entra em D22c
        # D22b — Estrutura da oferta direto do R160 (fonte oficial).
        tipo_lastro=cvm.tipo_lastro,
        lastro_descricao=cvm.descricao_lastro,
        garantias=cvm.descricao_garantias,
        rating_agencia=cvm.avaliador_risco,
        devedores=cvm.devedores_coobrigados,
        destinacao_recursos=cvm.destinacao_recursos,
        agente_fiduciario=cvm.agente_fiduciario,
        custodiante=cvm.custodiante,
        escriturador=cvm.escriturador,
        site_emissor=cvm.endereco_emissor_url,
    )


def mapear_lote(
    ofertas_cvm: list[OfertaCVM],
    snap: MacroSnapshotBCB,
    hoje: date | None = None,
) -> list[Oferta]:
    """Mapeia lote, descartando silenciosamente tipos fora do schema atual."""
    out: list[Oferta] = []
    descartadas: list[str] = []
    for cvm in ofertas_cvm:
        mapped = mapear(cvm, snap, hoje=hoje)
        if mapped is None:
            descartadas.append(cvm.valor_mobiliario)
        else:
            out.append(mapped)
    if descartadas:
        logger.info(
            "cvm_to_oferta: %d ofertas descartadas (tipo fora do schema TipoOferta): %s",
            len(descartadas),
            sorted(set(descartadas)),
        )
    return out
