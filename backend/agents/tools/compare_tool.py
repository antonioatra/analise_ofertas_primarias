"""compare_tool — LangChain @tool que compara duas ofertas head-to-head.

Diferencial 7. Em v1, troca a fonte mock por DuckDB/Postgres real;
interface mantém-se.
"""
from __future__ import annotations

from langchain_core.tools import tool

from backend.core.comparator import comparar_ofertas
from backend.core.mock_data import gerar_cenario_macro, gerar_ofertas_mercado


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
    ofertas = {o.id: o for o in gerar_ofertas_mercado(seed=42)}

    if id_a not in ofertas:
        return f"Oferta A não encontrada: {id_a}"
    if id_b not in ofertas:
        return f"Oferta B não encontrada: {id_b}"
    if id_a == id_b:
        return "IDs A e B são iguais — comparação não faz sentido."

    cenario = gerar_cenario_macro()
    resultado = comparar_ofertas(
        ofertas[id_a],
        ofertas[id_b],
        cdi_anual=cenario.termometro.selic_atual * 0.998,
        ipca_anual=cenario.termometro.ipca_12m,
    )
    return _formatar_comparacao(resultado)
