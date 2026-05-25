"""screener_tool — LangChain @tool de lookup em ofertas primárias RF.

Fonte: CVM Resolução 160 ao vivo via `_ofertas_cvm` (mesmo caminho do
endpoint `/api/v1/market/screener` — cache 24h, enriquecimento CNAE,
extrações de prospecto do D22h). Política sem-mock-silencioso: se a CVM
ou o BCB caírem, devolve mensagem clara em vez de cair pra fixture.
"""
from __future__ import annotations

from typing import Any

from langchain_core.tools import tool

from backend.core.models import Oferta


def _ofertas_rf_live() -> list[Oferta]:
    """Lazy import do helper do `api.main` pra reusar cache + enriquecimentos.

    Mesmo conteúdo do `/api/v1/market/screener`: CVM R160 → mapper com
    snapshot macro real → setor via CNAE → taxa real do prospecto quando
    disponível. Lazy pra evitar ciclo de import com a API.
    """
    from backend.api.main import _ofertas_cvm
    return _ofertas_cvm()


def _formatar_oferta(o: Oferta) -> str:
    """Render compacto e LLM-friendly de uma oferta.

    Inclui o flag `taxa_estimada` no texto para o copiloto saber a diferença
    entre número firme (extraído do prospecto via pipeline D22g/D22h) e
    número heurístico (estimativa por tipo + curva DI — caminho D19). Sem
    isso o LLM recomendava com a mesma confiança ofertas reais e estimadas.
    """
    distrib = ", ".join(o.distribuidor)
    # Selo no campo de taxa — espelha o ✔/ⓘ que a UI mostra.
    if o.taxa_estimada:
        selo_taxa = " (taxa estimada)"
    else:
        pg = f", pg {o.taxa_pagina}" if o.taxa_pagina else ""
        selo_taxa = f" (✔ prospecto{pg})"
    base = (
        f"- [{o.id}] {o.emissor} · {o.tipo} · {o.indexador} {o.taxa}{o.unidade}"
        f"{selo_taxa} · "
        f"prazo {o.prazo_label} · score {o.score_oportunidade:.0f}/100 · {o.veredito}"
    )
    extras = []
    if o.urgency_score >= 80:
        extras.append(f"⚠ janela urgente (urgency {o.urgency_score:.0f})")
    if o.premio_bps is not None:
        sinal = "+" if o.premio_bps >= 0 else ""
        extras.append(f"primário↔secundário {sinal}{o.premio_bps} bps")
    if o.lastro is not None:
        extras.append(f"lastro {o.lastro.devedor_principal} ({o.lastro.quality_score:.0f}/100)")
    extras.append(f"distrib: {distrib}")
    return base + " | " + " · ".join(extras)


@tool
def screener_tool(
    tipo: str | None = None,
    distribuidor: str | None = None,
    indexador: str | None = None,
    prazo_max_meses: int | None = None,
    apenas_quentes: bool = False,
    limit: int = 5,
) -> str:
    """Busca ofertas primárias filtradas e retorna texto estruturado.

    Args:
        tipo: 'Debênture' | 'Debênture Incentivada' | 'CRI' | 'CRA' | 'CDB' | 'LCI' | 'LCA' | 'LF'
        distribuidor: 'BTG' | 'XP' | 'Itaú' | 'Bradesco' | 'Inter'
        indexador: 'Prefixado' | 'CDI' | 'IPCA+'
        prazo_max_meses: filtro de prazo máximo em meses
        apenas_quentes: se True, retorna só ofertas com veredito='Quente'
        limit: número máximo de ofertas no resultado (padrão 5)

    Returns:
        String com lista formatada das ofertas que casam com os filtros.
        Cada linha marca a origem da taxa entre parênteses: `(✔ prospecto)`
        para taxas extraídas do PDF via pipeline D22g/D22h e `(taxa estimada)`
        para o caminho heurístico (estimativa por tipo + curva DI). Use esse
        sinal ao recomendar — taxa estimada é indicativa, não acionável.
    """
    try:
        ofertas = _ofertas_rf_live()
    except Exception as exc:  # noqa: BLE001
        return f"Não consegui consultar a CVM RF agora ({exc})."
    if not ofertas:
        return (
            "CVM Resolução 160 (RF) ou BCB SGS indisponíveis no momento. "
            "Tente novamente em alguns minutos."
        )

    if tipo:
        ofertas = [o for o in ofertas if o.tipo.lower() == tipo.lower()]
    if distribuidor:
        ofertas = [o for o in ofertas if any(d.lower() == distribuidor.lower() for d in o.distribuidor)]
    if indexador:
        ofertas = [o for o in ofertas if o.indexador.lower() == indexador.lower()]
    if prazo_max_meses is not None:
        ofertas = [o for o in ofertas if o.prazo_meses <= prazo_max_meses]
    if apenas_quentes:
        ofertas = [o for o in ofertas if o.veredito == "Quente"]

    if not ofertas:
        return "Nenhuma oferta corresponde aos filtros aplicados."

    top = ofertas[:limit]
    header = f"{len(top)} oferta(s) encontrada(s) (de {len(ofertas)} total no filtro):"
    linhas = [_formatar_oferta(o) for o in top]
    return "\n".join([header, *linhas])


def screener_args_from_query(query: str) -> dict[str, Any]:
    """Extrai filtros heurísticos de uma pergunta em linguagem natural.

    Uso interno do nó `screener` quando o LLM não está disponível para fazer
    function calling. Retorna dict pronto para passar a `screener_tool.invoke()`.
    """
    q = query.lower()
    # Singularização ingênua: remove 's' do fim de cada palavra para casar
    # plural ("debêntures incentivadas" → "debênture incentivada").
    q_sing = " ".join(w.rstrip("s") for w in q.split())
    args: dict[str, Any] = {"limit": 5}

    tipos_ordenados = [
        "Debênture Incentivada", "Debênture", "CRI", "CRA",
        "CDB", "LCI", "LCA", "LF",
    ]
    for t in tipos_ordenados:
        if t.lower() in q_sing:
            args["tipo"] = t
            break

    for d in ["BTG", "XP", "Itaú", "Itau", "Bradesco", "Inter"]:
        if d.lower() in q:
            args["distribuidor"] = d.replace("Itau", "Itaú")
            break

    for idx in ["IPCA+", "CDI", "Prefixado", "Pré"]:
        if idx.lower() in q:
            args["indexador"] = "Prefixado" if idx == "Pré" else idx
            break

    if any(kw in q for kw in ["quente", "oportunidade", "melhor", "melhores"]):
        args["apenas_quentes"] = True

    return args
