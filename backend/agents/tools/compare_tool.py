"""compare_tool — LangChain @tool que compara duas ofertas RF head-to-head.

Diferencial 7. Fonte: CVM Resolução 160 ao vivo via `_ofertas_cvm` +
`MacroSnapshotBCB` real (CDI ≈ SELIC e IPCA 12m do BCB SGS). Política
sem-mock-silencioso: se a CVM ou o BCB caírem, devolve mensagem clara
em vez de cair pra fixture.
"""
from __future__ import annotations

from langchain_core.tools import tool

from backend.core.comparator import comparar_ofertas


def _formatar_comparacao(c) -> str:
    """Render LLM-friendly do resultado de comparar_ofertas."""
    linhas = [
        f"Comparação {c.oferta_a_id} (A) vs {c.oferta_b_id} (B)",
        f"Score: A={c.score_a}/100 · B={c.score_b}/100 · Vencedor: {c.vencedor_geral}",
        "",
        "Critérios:",
    ]
    for crit in c.criterios:
        linhas.append(
            f"- {crit.criterio}: A={crit.valor_a} | B={crit.valor_b} → "
            f"vencedor: {crit.vencedor} ({crit.explicacao})"
        )
    linhas.extend([
        "",
        f"Síntese: {c.sintese}",
        c.recomendacao_conservador,
        c.recomendacao_arrojado,
    ])
    if c.alerta_compatibilidade:
        linhas.append(f"⚠ {c.alerta_compatibilidade}")
    return "\n".join(linhas)


@tool
def compare_tool(id_a: str, id_b: str) -> str:
    """Compara duas ofertas primárias head-to-head e explica por que A vence ou perde para B.

    Args:
        id_a: ID da primeira oferta (ex: "OF-1000")
        id_b: ID da segunda oferta (ex: "OF-1210")

    Returns:
        Texto com decomposição critério a critério (TEA, rating, lastro,
        prêmio primário↔secundário, urgência, score, ticket, incentivo fiscal),
        score ponderado, vencedor geral e recomendações por perfil.
    """
    # Lazy import pra evitar ciclo com a API.
    from backend.api.main import _ofertas_cvm
    from backend.ingestion.macro.bcb import fetch_macro_snapshot

    try:
        ofertas_list = _ofertas_cvm()
    except Exception as exc:  # noqa: BLE001
        return f"Não consegui consultar a CVM RF agora ({exc})."
    if not ofertas_list:
        return (
            "CVM Resolução 160 (RF) ou BCB SGS indisponíveis no momento. "
            "Tente novamente em alguns minutos."
        )

    ofertas = {o.id: o for o in ofertas_list}
    if id_a not in ofertas:
        return f"Oferta A não encontrada na CVM R160 ao vivo: {id_a}"
    if id_b not in ofertas:
        return f"Oferta B não encontrada na CVM R160 ao vivo: {id_b}"
    if id_a == id_b:
        return "IDs A e B são iguais — comparação não faz sentido."

    snap = fetch_macro_snapshot()
    if snap is None:
        return (
            "BCB SGS indisponível — não consegui CDI/IPCA reais pra normalizar "
            "as taxas. Tente novamente em alguns minutos."
        )
    resultado = comparar_ofertas(
        ofertas[id_a],
        ofertas[id_b],
        cdi_anual=snap.cdi_anualizado,
        ipca_anual=snap.ipca_12m,
    )
    return _formatar_comparacao(resultado)
