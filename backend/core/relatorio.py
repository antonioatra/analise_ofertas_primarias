"""Geração de relatório analítico consolidado.

Cobre o entregável do TAPI: "relatórios analíticos com suporte quantitativo
e interpretativo". 5 blocos: panorama macro, top ofertas (RF + RV),
anomalias, contexto de notícias, síntese LLM.

Síntese executiva usa o wrapper `backend.ml.llm_client` (Groq). Em modo
normal a falha do LLM propaga `LLMUnavailable` (caller retorna 503). Em
modo demo (`demo_mode=True`) cai no fallback determinístico
explicitamente sinalizado com `sintese_fonte="deterministico"`.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Literal

from .models import (
    Anomalia,
    FiltrosRelatorio,
    FonteUtilizada,
    Noticia,
    Oferta,
    OfertaRV,
    Oportunidade,
    PontoCurvaDI,
    RelatorioAnalitico,
    Termometro,
    XAIDriver,
)
from .opportunity import detectar_oportunidades

logger = logging.getLogger(__name__)

DISCLAIMER = (
    "Material de caráter exclusivamente informativo, elaborado para fins ilustrativos "
    "no contexto do case BTG Pactual (TAPI 2026). Não constitui recomendação de "
    "investimento, análise de valor mobiliário (CVM Resolução 20) ou consultoria "
    "(CVM Resolução 19). Investimentos em ofertas primárias envolvem riscos de "
    "crédito, liquidez e prazo. Consulte sempre o prospecto da oferta e seu assessor "
    "de investimentos antes de decidir."
)


def _fontes_padrao() -> list[FonteUtilizada]:
    """Inventário das fontes públicas usadas pelo agente."""
    coleta = datetime.now(timezone.utc).date().isoformat()
    return [
        FonteUtilizada(
            nome="Banco Central — SGS",
            url="https://api.bcb.gov.br/dados/serie",
            descricao="SELIC, IPCA, CDI, USD/PTAX, expectativas Focus.",
            data_coleta=coleta,
        ),
        FonteUtilizada(
            nome="CVM — Resolução 160 (Open Data)",
            url="https://dados.cvm.gov.br/dataset/oferta-distrib",
            descricao="Cadastro oficial de ofertas primárias (RF e RV).",
            data_coleta=coleta,
        ),
        FonteUtilizada(
            nome="ANBIMA — Mercado Secundário",
            url="https://www.anbima.com.br/informacoes/merc-sec-debentures/",
            descricao="Cotações públicas diárias de debêntures e letras.",
            data_coleta=coleta,
        ),
        FonteUtilizada(
            nome="Tesouro Transparente",
            url="https://www.tesourotransparente.gov.br/",
            descricao="Taxas e PUs de títulos públicos federais.",
            data_coleta=coleta,
        ),
        FonteUtilizada(
            nome="BRAPI",
            url="https://brapi.dev/",
            descricao="Cotações de Ibovespa e ações brasileiras (B3). Benchmark, não regulatório.",
            data_coleta=coleta,
        ),
        FonteUtilizada(
            nome="RSS — G1 Economia, InfoMoney, Brazil Journal",
            url="https://g1.globo.com/rss/g1/economia/",
            descricao="Notícias macro e corporativas para contexto.",
            data_coleta=coleta,
        ),
    ]


# ============================================================
# Síntese executiva — LLM com fallback determinístico
# ============================================================

# Único prompt para evitar 2 cold-calls no Ollama: pede resumo TL;DR + síntese
# longa separados por marcadores, parseados depois.
PROMPT_SINTESE = """Você é um analista do BTG Pactual produzindo dois blocos de texto \
para um relatório analítico de ofertas primárias (renda fixa + renda variável).

Escreva em português brasileiro, técnico mas acessível. Use os dados abaixo como fonte \
da verdade — cite emissores, taxas e tickers concretos. Não invente números: se um \
campo estiver vazio, omita.

Devolva EXATAMENTE no formato:

[RESUMO]
2 a 3 frases curtas resumindo o cenário e a recomendação macro (sem listar todas as \
ofertas). Linguagem direta de "quick take".
[/RESUMO]

[SINTESE]
3 parágrafos:
§1 Panorama macro (SELIC, IPCA, projeções, eventos próximos)
§2 Destaques de ofertas (3-5 ofertas RF + 1-2 RV mais relevantes)
§3 Riscos e oportunidades observados (anomalias + contexto de notícias)
[/SINTESE]

# Dados
{contexto}

# Saída:"""


def _construir_contexto(
    termometro: Termometro,
    top_rf: list[Oferta],
    top_rv: list[OfertaRV],
    anomalias: list[Anomalia],
    noticias: list[Noticia],
) -> str:
    """Serializa os dados em texto para o prompt do LLM."""
    linhas: list[str] = []

    linhas.append("## Macro")
    linhas.append(
        f"SELIC: {termometro.selic_atual}% (proj 12m {termometro.selic_projecao_12m}%)"
    )
    linhas.append(
        f"IPCA 12m: {termometro.ipca_12m}% (proj {termometro.ipca_projecao}%)"
    )
    linhas.append(f"USD: {termometro.dolar} | Ibov: {termometro.ibovespa} ({termometro.ibovespa_delta:+.2f}%)")

    linhas.append("\n## Top Ofertas RF")
    for o in top_rf[:8]:
        # Omite rating quando 'n/d' pra não vazar o placeholder no prompt LLM.
        rating_seg = f" · rating {o.rating}" if o.rating and o.rating != "n/d" else ""
        linhas.append(
            f"- {o.id} {o.emissor} ({o.tipo}) {o.indexador} {o.taxa}{o.unidade} · "
            f"{o.prazo_label}{rating_seg} · score {o.score_oportunidade} · "
            f"veredito {o.veredito}"
        )

    if top_rv:
        linhas.append("\n## Top Ofertas RV")
        for r in top_rv[:5]:
            faixa = (
                f"R$ {r.preco_minimo:.2f}–{r.preco_maximo:.2f}"
                if r.preco_minimo and r.preco_maximo
                else "—"
            )
            cot = f"cot R$ {r.cotacao_atual:.2f} ({r.delta_24h_pct:+.1f}%)" if r.cotacao_atual else "pré-IPO"
            linhas.append(
                f"- {r.id} {r.emissor} ({r.tipo_oferta}) ticker {r.ticker or 'n/a'} · "
                f"faixa {faixa} · {cot} · coord {r.coordenador_lider or 'n/a'}"
            )

    if anomalias:
        linhas.append("\n## Anomalias")
        for a in anomalias[:5]:
            linhas.append(f"- {a.instituicao} {a.produto} {a.taxa_display} — {a.descricao} ({a.severidade})")

    if noticias:
        linhas.append("\n## Notícias relevantes (últimas)")
        for n in noticias[:5]:
            emissores = ", ".join(n.emissores_match) if n.emissores_match else "geral"
            linhas.append(f"- [{n.fonte}] {n.titulo} · emissores: {emissores}")

    return "\n".join(linhas)


def _resumo_deterministico(
    termometro: Termometro,
    top_rf: list[Oferta],
    top_rv: list[OfertaRV],
) -> str:
    """Fallback curto (2-3 frases) para abrir o relatório quando o LLM falha."""
    direcao = "compressão" if termometro.selic_projecao_12m < termometro.selic_atual else "manutenção"
    quentes_rf = sum(1 for o in top_rf if o.veredito == "Quente")
    rv_destaque = top_rv[0].emissor if top_rv else None
    partes = [
        f"Cenário macro com SELIC em {termometro.selic_atual}% e expectativa de "
        f"{direcao} ({termometro.selic_projecao_12m}% em 12m); IPCA em "
        f"{termometro.ipca_12m}% no acumulado."
    ]
    if quentes_rf:
        partes.append(
            f"Destaque para {quentes_rf} oferta(s) de RF com veredito Quente no recorte filtrado."
        )
    elif top_rf:
        partes.append("Sem ofertas Quentes no recorte; revisar filtros antes de alocar.")
    if rv_destaque:
        partes.append(f"Em RV, {rv_destaque} concentra a leitura primária do ciclo.")
    return " ".join(partes)


def _sintese_deterministica(
    termometro: Termometro,
    top_rf: list[Oferta],
    top_rv: list[OfertaRV],
    anomalias: list[Anomalia],
    noticias: list[Noticia],
) -> str:
    """Fallback se o LLM estiver offline. Gera 3 parágrafos coerentes."""
    p1 = (
        f"O cenário macro corrente apresenta SELIC em {termometro.selic_atual}% com "
        f"projeção 12m de {termometro.selic_projecao_12m}%, e IPCA acumulado em "
        f"{termometro.ipca_12m}% (projetado em {termometro.ipca_projecao}%). "
        f"O dólar é negociado a R$ {termometro.dolar} e o Ibovespa está em "
        f"{termometro.ibovespa} ({termometro.ibovespa_delta:+.2f}% no dia). "
        f"{termometro.resumo_ia}"
    )

    quentes = [o for o in top_rf if o.veredito == "Quente"][:3]
    rf_txt = ", ".join(
        f"{o.emissor} ({o.indexador} {o.taxa}{o.unidade}, {o.prazo_label})"
        for o in quentes
    ) or "nenhuma oferta com veredito Quente no recorte atual"
    rv_txt = (
        f" Em renda variável, destaque para {top_rv[0].emissor} "
        f"({top_rv[0].tipo_oferta}, coord. {top_rv[0].coordenador_lider or 'n/a'})"
        if top_rv
        else ""
    )
    p2 = (
        f"Entre as ofertas em distribuição, os destaques de oportunidade são: {rf_txt}."
        f"{rv_txt}. As janelas de reserva e os scores XAI sugerem que estas ofertas "
        f"apresentam prêmio acima da média de seus segmentos."
    )

    if anomalias:
        ano_txt = " ".join(
            f"{a.instituicao} sinaliza {a.descricao.lower()};" for a in anomalias[:2]
        )
        p3_anom = f"Anomalias identificadas: {ano_txt} "
    else:
        p3_anom = ""
    if noticias:
        n0 = noticias[0]
        p3_news = (
            f"No fluxo informacional, destaque para a manchete \"{n0.titulo}\" "
            f"({n0.fonte}), que pode impactar a precificação dos ativos correlatos. "
        )
    else:
        p3_news = ""
    p3 = (
        f"{p3_anom}{p3_news}A análise integrada sugere acompanhar os eventos macro "
        f"próximos antes de decisões de alocação de prazo longo."
    )

    return f"{p1}\n\n{p2}\n\n{p3}"


def _sintese_llm(contexto: str) -> tuple[str, str]:
    """Gera resumo + síntese via LLM (Groq) em uma única chamada.

    Devolve `(resumo, sintese)`. Propaga `LLMUnavailable` em falha;
    caller decide o que fazer (503 em normal, fallback determinístico em demo).

    Se o LLM responder fora do formato esperado, cai para um split
    heurístico (primeiro parágrafo = resumo) para não derrubar a página.
    """
    import re

    from backend.ml.llm_client import generate as llm_generate
    bruto = llm_generate(PROMPT_SINTESE.format(contexto=contexto))

    m_resumo = re.search(r"\[RESUMO\](.*?)\[/RESUMO\]", bruto, re.DOTALL | re.IGNORECASE)
    m_sintese = re.search(r"\[SINTESE\](.*?)\[/SINTESE\]", bruto, re.DOTALL | re.IGNORECASE)
    if m_resumo and m_sintese:
        return m_resumo.group(1).strip(), m_sintese.group(1).strip()

    # Fallback heurístico: o modelo ignorou os marcadores. Usa o primeiro
    # parágrafo como resumo e o restante como síntese.
    paragrafos = [p.strip() for p in bruto.split("\n\n") if p.strip()]
    if len(paragrafos) >= 2:
        return paragrafos[0], "\n\n".join(paragrafos[1:])
    return bruto.strip(), bruto.strip()


# ============================================================
# API pública
# ============================================================

def gerar_relatorio(
    *,
    filtros: FiltrosRelatorio,
    termometro: Termometro,
    curva_di: list[PontoCurvaDI],
    eventos_proximos,
    todas_ofertas_rf: list[Oferta],
    todas_ofertas_rv: list[OfertaRV],
    anomalias: list[Anomalia],
    noticias: list[Noticia],
    demo_mode: bool = False,
    drivers_xai_por_oferta: dict[str, list[XAIDriver]] | None = None,
    distribuicoes_anomalia: dict[str, object] | None = None,
) -> RelatorioAnalitico:
    """Monta o relatório analítico aplicando filtros e gerando síntese.

    Em modo normal (`demo_mode=False`): se o LLM falhar a chamada
    propaga `LLMUnavailable` e o endpoint deve retornar 503.

    Em modo demo (`demo_mode=True`): falha do LLM cai no fallback
    determinístico e marca `sintese_fonte="deterministico"`.
    """
    from backend.ml.llm_client import LLMUnavailable

    rf_filtradas = list(todas_ofertas_rf) if filtros.incluir_rf else []
    if filtros.tipo_oferta:
        rf_filtradas = [o for o in rf_filtradas if o.tipo in filtros.tipo_oferta]
    if filtros.distribuidor:
        rf_filtradas = [
            o for o in rf_filtradas
            if any(d in o.distribuidor for d in filtros.distribuidor)
        ]
    if filtros.indexador:
        rf_filtradas = [o for o in rf_filtradas if o.indexador == filtros.indexador]

    rf_filtradas.sort(key=lambda o: o.score_oportunidade, reverse=True)
    # Dedupe — a heurística de taxa estimada é determinística por (tipo,
    # indexador), então 5 CRIs sem prospecto saem TODOS com IPCA+ 0.85% e
    # score idêntico. No Top 10 isso vira 5 linhas iguais variando só o
    # emissor. Mantém 1 representativa por bucket (tipo, indexador, taxa)
    # quando estimada; ofertas com prospecto extraído (taxa_estimada=False)
    # mantém individualidade pois a taxa é a real do filing.
    top_rf: list[Oferta] = []
    bucket_estimadas: set[tuple[str, str, float, str]] = set()
    emissor_real: set[tuple[str, float, str]] = set()
    for o in rf_filtradas:
        if o.taxa_estimada:
            chave = (o.tipo, o.indexador, o.taxa, o.unidade)
            if chave in bucket_estimadas:
                continue
            bucket_estimadas.add(chave)
        else:
            chave_r = (o.emissor.strip().upper(), o.taxa, o.unidade)
            if chave_r in emissor_real:
                continue
            emissor_real.add(chave_r)
        top_rf.append(o)
        if len(top_rf) >= 10:
            break

    top_rv = list(todas_ofertas_rv) if filtros.incluir_rv else []
    top_rv = top_rv[:5]

    contexto = _construir_contexto(termometro, top_rf, top_rv, anomalias, noticias)
    fonte_sintese: Literal["groq", "deterministico"]
    try:
        resumo, sintese = _sintese_llm(contexto)
        fonte_sintese = "groq"
    except LLMUnavailable as exc:
        if not demo_mode:
            raise
        logger.warning("Síntese LLM falhou em modo demo (%s); fallback determinístico", exc)
        resumo = _resumo_deterministico(termometro, top_rf, top_rv)
        sintese = _sintese_deterministica(termometro, top_rf, top_rv, anomalias, noticias)
        fonte_sintese = "deterministico"

    oportunidades: list[Oportunidade] = []
    if drivers_xai_por_oferta and distribuicoes_anomalia:
        try:
            oportunidades = detectar_oportunidades(
                top_rf,
                drivers_xai_por_oferta,
                distribuicoes_anomalia,
            )
        except Exception:  # noqa: BLE001
            logger.exception("Falha ao detectar oportunidades — seguindo sem o bloco")
            oportunidades = []

    return RelatorioAnalitico(
        id=f"REL-{uuid.uuid4().hex[:8].upper()}",
        gerado_em=datetime.now(timezone.utc),
        filtros=filtros,
        resumo_executivo=resumo,
        termometro=termometro,
        curva_di=curva_di,
        eventos_proximos=eventos_proximos,
        top_ofertas_rf=top_rf,
        top_ofertas_rv=top_rv,
        anomalias=anomalias,
        oportunidades=oportunidades,
        noticias_destaque=noticias[:5],
        sintese_executiva=sintese,
        sintese_fonte=fonte_sintese,
        fontes_utilizadas=_fontes_padrao(),
        disclaimer=DISCLAIMER,
    )
