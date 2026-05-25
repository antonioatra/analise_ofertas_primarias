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
from backend.data.models_db import ProspectoExtracao
from backend.data.repos import RepoProspectoExtracao
from backend.ingestion.macro.bcb import MacroSnapshotBCB

logger = logging.getLogger(__name__)


# Indexador padrão por tipo (calibrado contra distribuição empírica 2024-2026).
INDEXADOR_PADRAO: dict[TipoOferta, Indexador] = {
    "Debênture Incentivada": "IPCA+",  # Lei 12.431 condiciona isenção ao IPCA+
    "Debênture": "CDI",
    "CRI": "IPCA+",
    "CRA": "IPCA+",
    "LF": "CDI",
    # FIDC e NC: CDI quase sempre. FIDC IPCA+ existe mas é minoria; quando
    # houver, o prospecto extraído via D22h sobrescreve.
    "FIDC": "CDI",
    "NC": "CDI",
}

# Spread médio por (tipo, indexador) em pontos percentuais anuais.
# Valores conservadores, centrais da distribuição observada no R160.
SPREAD_BASE_PP: dict[tuple[TipoOferta, Indexador], float] = {
    ("Debênture Incentivada", "IPCA+"): 0.60,  # IPCA + ~0,5–0,8%
    ("Debênture", "CDI"): 1.80,                # CDI + ~1,5–2,0%
    ("CRI", "IPCA+"): 0.85,                    # IPCA + ~0,7–1,0%
    ("CRA", "IPCA+"): 0.80,
    ("LF", "CDI"): 1.20,                       # CDI + ~1,0–1,5%
    # FIDC sênior brasileiro 2024-2026: tipicamente CDI + 2,0-3,5pp. Mezanino
    # subordinado tem spread maior, mas R160 não distingue tranches no campo
    # — usamos sênior como proxy conservador. Override vem do prospecto.
    ("FIDC", "CDI"): 2.50,
    # Notas Comerciais (Lei 14.195/21) são debt corporativo sem garantia real
    # — spread tipicamente CDI + 3,0-4,5pp.
    ("NC", "CDI"): 3.50,
}

# Prazo mediano por tipo (meses). CVM não publica prazo da oferta; este é
# o ponto central da distribuição empírica.
PRAZO_MEDIANO_MESES: dict[TipoOferta, int] = {
    "Debênture Incentivada": 84,   # 7 anos típico
    "Debênture": 60,               # 5 anos
    "CRI": 96,                     # 8 anos
    "CRA": 84,
    "LF": 24,
    "FIDC": 60,                    # 5 anos é a mediana empírica
    "NC": 24,                      # NC é instrumento curto-prazo
}

# Mapeamento CVM `Valor_Mobiliario` → `TipoOferta`. Antes restrito a CRI/
# CRA/Debêntures/LF (~100 ofertas em circulação); agora cobre FIDC (~390) e
# NC (~10) — universo total ~500. Necessário pra que extrações D22h de FIDC
# (CAPITAL FORTE, TERA, GO.BANK, DAYCOVAL etc) apareçam no Screener RF.
MAPA_VALOR_MOBILIARIO: dict[str, TipoOferta] = {
    "Debêntures": "Debênture",  # incentivada é resolvida via flag titulo_incentivado
    "CRI": "CRI",
    "Certificados de Recebíveis Imobiliários": "CRI",
    "CRA": "CRA",
    "Certificados de Recebíveis do Agronegócio": "CRA",
    "Letras Financeiras": "LF",
    "Cotas de FIDC": "FIDC",
    "Cotas de FIDCs": "FIDC",       # variante plural ocasional no R160
    "Notas Comerciais": "NC",
    "Nota Comercial": "NC",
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
    """Identifica os 5 principais distribuidores PF no `Nome_Lider` da CVM.

    Retorna lista vazia quando o líder NÃO é um dos 5 principais distribuidores
    PF do mercado (BTG/XP/Itaú/Bradesco/Inter). Isso é proposital — não é um bug:

    - Bancos não-escopo (Santander, Caixa, Daycoval, UBS BB, etc): ofertas
      que não trafegam no canal dos 5 — assessor BTG não distribui pra PF.
    - DTVMs fiduciárias (Vortx, BRL Trust, Hemera, Singulare): atuam como
      escrituração/agente fiduciário de FIDC/CRI/CRA — não "distribuem".
    - Securitizadoras (Opea, Leverage, Travessia, Riza): são a emissora-
      veículo do papel, não o canal de distribuição.

    Em todos esses casos, o nome canônico do líder VAI preenchido em
    `Oferta.coordenador_canonico` (via `coordenador.canonicalizar` no
    connector — cobre >80% das ofertas). A UI usa isso pra mostrar
    `[coord: Vórtx]` no Screener, ainda que `distribuidor=[]`.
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


def _spread_em_pp(
    taxa: float | None, unidade: str | None, cdi_anual: float
) -> float | None:
    """Converte (taxa, unidade) em spread `pp` acima da curva base.

    `% CDI`: 130%@CDI=15% → 4.5pp (= (130/100 - 1) * 15).
    `%`    : IPCA+ spread real (6% → 6pp) ou Prefixado nominal total.
    `pp`   : já é spread direto (CDI + 1,85pp → 1.85).
    Sem unidade conhecida ou CDI inválido → None (driver omitido do score).
    """
    if taxa is None or unidade is None:
        return None
    u = unidade.strip()
    if u == "pp":
        return float(taxa)
    if u == "%":
        return float(taxa)
    if u in ("% CDI", "%CDI"):
        if cdi_anual <= 0:
            return None
        return (float(taxa) / 100.0 - 1.0) * cdi_anual
    return None


def score_oportunidade_rf(
    tipo: TipoOferta,
    taxa: float | None,
    unidade: str | None,
    cdi_anual: float,
    *,
    tem_prospecto: bool = False,
    rating: str | None = None,
    tem_garantia_estruturada: bool = False,
) -> tuple[float, Veredito]:
    """Score 0-100 + veredito qualitativo pra UMA oferta RF.

    Substitui o placeholder `55.0` que estava em `mapear()` e
    `_oferta_de_extracao()` — sem isto, toda oferta no Screener saía com
    o mesmo score e veredito "Morna", KPI "Quentes" sempre 0.

    Composição (sinais simples, sem distribuições agregadas):
      - Base neutra: 50
      - Tipo: +8 Deb. Incentivada (IR isento), +5 CRI/CRA (IR isento PF),
              -5 FIDC/NC (complexidade/risco maior)
      - Spread (convertido pra pp acima de CDI/curva): bandas 0-18 pts
      - Prospecto extraído (taxa firme vs estimada): +12
      - Rating de agência (S&P/Fitch/Moody's): +8
      - Garantias estruturadas no R160: +5

    Score capado em [20, 95]. Veredito: ≥75 Quente, 50-74 Morna, <50 Fria.
    """
    score = 50.0

    if tipo == "Debênture Incentivada":
        score += 8
    elif tipo in ("CRI", "CRA"):
        score += 5
    elif tipo in ("FIDC", "NC"):
        score -= 5

    spread_pp = _spread_em_pp(taxa, unidade, cdi_anual)
    if spread_pp is not None:
        if spread_pp >= 4.0:
            score += 18
        elif spread_pp >= 2.5:
            score += 14
        elif spread_pp >= 1.5:
            score += 9
        elif spread_pp >= 0.5:
            score += 4

    if tem_prospecto:
        score += 12
    if rating and rating not in ("n/d", "n/a", ""):
        score += 8
    if tem_garantia_estruturada:
        score += 5

    score = min(95.0, max(20.0, score))
    if score >= 75:
        veredito: Veredito = "Quente"
    elif score >= 50:
        veredito = "Morna"
    else:
        veredito = "Fria"
    return score, veredito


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
    *,
    repo_ext: RepoProspectoExtracao | None = None,
) -> Oferta | None:
    """Converte uma `OfertaCVM` em `Oferta`.

    Quando `repo_ext` é passado e há extração `status='OK'` no banco para o
    `numero_requerimento` da oferta, a taxa/indexador/prazo vêm do prospecto
    (D22g) e `taxa_estimada=False`. Caso contrário, cai na heurística D19
    (estimativa por tipo + curva DI).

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

    # D22h — Caminho real: extração do prospecto persistida em D22g.
    if repo_ext is not None:
        ext = repo_ext.obter_por_numero_requerimento(cvm.numero_requerimento)
        if ext is not None and _extracao_utilizavel(ext, tipo):
            return _oferta_de_extracao(cvm, ext, snap, base, tipo=tipo)

    taxa, unidade = estimar_taxa(tipo, indexador, snap.cdi_anualizado, snap.ipca_12m)

    # Janela: data_registro → data_encerramento. Fallback 5 dias se faltar.
    janela_inicio = cvm.data_registro or base
    janela_fim = cvm.data_encerramento or (base + timedelta(days=5))
    if janela_inicio > janela_fim:
        janela_inicio = janela_fim - timedelta(days=5)

    distribuidor = _mapear_distribuidor(cvm.nome_lider)

    # Score derivado da heurística standalone (tipo + spread + R160).
    # Caminho da estimativa: `tem_prospecto=False`, sem rating (não vem do R160).
    # `tem_garantia_estruturada` quando o campo R160 está preenchido.
    score, veredito = score_oportunidade_rf(
        tipo=tipo, taxa=taxa, unidade=unidade, cdi_anual=snap.cdi_anualizado,
        tem_prospecto=False, rating=None,
        tem_garantia_estruturada=bool(cvm.descricao_garantias),
    )
    perfil_risco: PerfilRisco = "Moderado"
    urgency = calcular_urgency_score(janela_fim, score, hoje=base)

    prazo_meses = PRAZO_MEDIANO_MESES.get(tipo, 60)
    prazo_dias = prazo_meses * 30  # aproximação para o filtro do screener
    # B7 — prazo_label coerente com prazo_meses (era "n/d" mesmo com dias=1800).
    # Sufixo "~" + flag taxa_estimada=True já comunica "valor do prospecto".
    if prazo_meses >= 12 and prazo_meses % 12 == 0:
        prazo_label = f"~{prazo_meses // 12}a (estimado)"
    else:
        prazo_label = f"~{prazo_meses}m (estimado)"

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
        # B8 — fallback estimado (schema exige float>=0). Valor real só vem
        # via `_oferta_de_extracao` quando o prospecto foi extraído (D22g).
        # Não exibido em UI hoje; se for usar, gate por `taxa_estimada=True`
        # pra deixar claro que é placeholder.
        valor_minimo=1000.0,
        taxa_estimada=True,
        # B9/B10 — campos legados de mockData (frontend não lê em nenhuma tela RF).
        # `spread_vs_media` requer agregação por tipo dentro do lote;
        # `delta_24h` não faz sentido em RF primário (sem cotação intradia).
        # Anomaly detector real (anomaly.py) lê spread_vs_media mas hoje o
        # /relatorio usa cenario.anomalias (mock) — placeholder não impacta.
        # Cálculo real entra junto com PCA/pesos em v1 (_docs §6.7).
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
        # D22-polish.9
        setor=cvm.setor,
        cnae_descricao=cvm.cnae_descricao,
        coordenador_canonico=cvm.coordenador_canonico,
    )


def mapear_lote(
    ofertas_cvm: list[OfertaCVM],
    snap: MacroSnapshotBCB,
    hoje: date | None = None,
    *,
    repo_ext: RepoProspectoExtracao | None = None,
) -> list[Oferta]:
    """Mapeia lote, descartando silenciosamente tipos fora do schema atual.

    `repo_ext` é propagado para `mapear()` — quando presente, cada oferta
    consulta a extração D22g antes de cair na estimativa.
    """
    out: list[Oferta] = []
    descartadas: list[str] = []
    com_prospecto = 0
    for cvm in ofertas_cvm:
        mapped = mapear(cvm, snap, hoje=hoje, repo_ext=repo_ext)
        if mapped is None:
            descartadas.append(cvm.valor_mobiliario)
        else:
            out.append(mapped)
            if not mapped.taxa_estimada:
                com_prospecto += 1
    if descartadas:
        logger.info(
            "cvm_to_oferta: %d ofertas descartadas (tipo fora do schema TipoOferta): %s",
            len(descartadas),
            sorted(set(descartadas)),
        )
    if repo_ext is not None:
        logger.info(
            "cvm_to_oferta: %d/%d ofertas com taxa do prospecto (resto = estimativa)",
            com_prospecto, len(out),
        )
    return out


# ============================================================
# D22h — Caminho real (extração do prospecto via D22g)
# ============================================================

def _extracao_utilizavel(ext: ProspectoExtracao, tipo: TipoOferta) -> bool:
    """Decide se a extração tem dado suficiente para virar Oferta real.

    Critérios mínimos (gate além do `extraction_status='OK'` já filtrado no
    repo): precisa de `taxa` resolvida e `indexador` coerente. Sem isso a
    estimativa do D19 ainda é o melhor caminho.
    """
    if ext.taxa is None or ext.unidade is None:
        return False
    # Indexador do prospecto precisa bater com o `Indexador` literal do schema.
    if ext.indexador not in {"CDI", "IPCA+", "Prefixado"}:
        return False
    return True


def _oferta_de_extracao(
    cvm: OfertaCVM,
    ext: ProspectoExtracao,
    snap: MacroSnapshotBCB,
    base: date,
    *,
    tipo: TipoOferta,
) -> Oferta:
    """Monta Oferta usando a taxa real extraída do prospecto.

    Reaproveita os mesmos defaults da estimativa (score/veredito/perfil
    placeholders) — D14.5 reescreverá quando o scoring real estiver plugado
    sobre extrações reais.
    """
    indexador: Indexador = ext.indexador  # type: ignore[assignment]  # gate em _extracao_utilizavel
    taxa, unidade = _normalizar_taxa_unidade(
        taxa_raw=float(ext.taxa),  # type: ignore[arg-type]  # idem
        unidade_raw=ext.unidade,
        indexador=indexador,
        cdi_anual=snap.cdi_anualizado,
    )

    janela_inicio = cvm.data_registro or base
    janela_fim = cvm.data_encerramento or (base + timedelta(days=5))
    if janela_inicio > janela_fim:
        janela_inicio = janela_fim - timedelta(days=5)

    distribuidor = _mapear_distribuidor(cvm.nome_lider)

    # Score com sinais reais — caminho do prospecto extraído.
    # `tem_prospecto=True` (boost +12); rating vem de `ext.rating_emissao`
    # quando o LLM extraiu; garantia estruturada lê do R160.
    score, veredito = score_oportunidade_rf(
        tipo=tipo, taxa=taxa, unidade=unidade, cdi_anual=snap.cdi_anualizado,
        tem_prospecto=True, rating=ext.rating_emissao,
        tem_garantia_estruturada=bool(cvm.descricao_garantias),
    )
    perfil_risco: PerfilRisco = "Moderado"
    urgency = calcular_urgency_score(janela_fim, score, hoje=base)

    prazo_meses = ext.prazo_meses or PRAZO_MEDIANO_MESES.get(tipo, 60)
    prazo_dias = prazo_meses * 30
    # B7 — prospecto OK mas sem prazo_meses → cair na mediana com "(estimado)"
    # em vez de "n/d" (que causava inconsistência prazo_dias>0 + label="n/d").
    if ext.prazo_meses:
        prazo_label = f"{prazo_meses} meses"
    elif prazo_meses >= 12 and prazo_meses % 12 == 0:
        prazo_label = f"~{prazo_meses // 12}a (estimado)"
    else:
        prazo_label = f"~{prazo_meses}m (estimado)"

    produto_display = "Debênture Inc." if tipo == "Debênture Incentivada" else tipo
    horas_ate_fim = max(1, (janela_fim - base).days) * 24

    prospecto_url = ext.pdf.url_origem if ext.pdf is not None else None
    rating = ext.rating_emissao or "n/d"
    valor_minimo = float(ext.ticket_minimo_brl) if ext.ticket_minimo_brl else 1000.0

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
        rating=rating,
        # B9/B10 — ver nota em mapear(). Placeholder não impacta UI nem
        # /relatorio (que usa cenario.anomalias mock). Refactor em v1.
        spread_vs_media=0.0,
        delta_24h=0.0,
        score_oportunidade=score,
        veredito=veredito,
        validade_horas=horas_ate_fim,
        janela_inicio=janela_inicio,
        janela_fim=janela_fim,
        urgency_score=urgency,
        lastro=None,
        taxa_secundario=None,
        premio_bps=None,
        coordenadores=None,
        valor_minimo=valor_minimo,
        taxa_estimada=False,
        prospecto_url=prospecto_url,
        taxa_trecho=ext.taxa_trecho,
        taxa_pagina=ext.taxa_pagina,
        # Estrutura R160 continua sendo a fonte oficial — preferida ao texto livre do PDF.
        tipo_lastro=cvm.tipo_lastro,
        lastro_descricao=cvm.descricao_lastro or ext.lastro_descricao,
        garantias=cvm.descricao_garantias or ext.garantias,
        rating_agencia=cvm.avaliador_risco or ext.rating_agencia,
        devedores=cvm.devedores_coobrigados,
        destinacao_recursos=cvm.destinacao_recursos,
        agente_fiduciario=cvm.agente_fiduciario,
        custodiante=cvm.custodiante,
        escriturador=cvm.escriturador,
        site_emissor=cvm.endereco_emissor_url,
        # D22-polish.9
        setor=cvm.setor,
        cnae_descricao=cvm.cnae_descricao,
        coordenador_canonico=cvm.coordenador_canonico,
    )


def _normalizar_taxa_unidade(
    *,
    taxa_raw: float,
    unidade_raw: str | None,
    indexador: Indexador,
    cdi_anual: float,
) -> tuple[float, str]:
    """Converte (taxa, unidade) do DB para o par exibido no front.

    D22g grava três formatos:
    - `pp`: spread sobre o indexador (ex.: "IPCA + 0,85%" → taxa=0.85, unidade=pp).
    - `% CDI`: quando o prospecto diz "X% do CDI" (ex.: 108% CDI).
    - `% a.a.`: prefixado.

    Unifica com o caminho de estimativa (`estimar_taxa`) para a UI tratar
    todas as ofertas com o mesmo par de unidades:
    - IPCA+ → ('%' literal do spread real)
    - CDI → '% CDI' (convertendo `pp` para % CDI equivalente quando preciso)
    - Prefixado → '% a.a.'
    """
    if unidade_raw == "pp":
        if indexador == "IPCA+":
            return (round(taxa_raw, 2), "%")
        if indexador == "CDI":
            if cdi_anual > 0:
                pct = (cdi_anual + taxa_raw) / cdi_anual * 100.0
                return (round(pct, 1), "% CDI")
            return (100.0, "% CDI")
        return (round(taxa_raw, 2), "%")
    if unidade_raw in {"% CDI", "% a.a."}:
        return (round(taxa_raw, 2), unidade_raw)
    return (round(taxa_raw, 2), unidade_raw or "%")
