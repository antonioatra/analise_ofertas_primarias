"""macro_tool — LangChain @tool de cenário macro ao vivo.

Fonte: BCB SGS (SELIC/IPCA/CDI/USD/Focus) + calendário real (COPOM via
BCB, IPCA via IBGE, leilões Tesouro). Política sem-mock-silencioso: se
o BCB cair, devolve aviso textual; calendário falha silenciosamente
(best-effort).
"""
from __future__ import annotations

from langchain_core.tools import tool


@tool
def macro_tool(dias_evento: int = 30) -> str:
    """Cenário macroeconômico do dia + calendário de eventos próximos.

    Devolve SELIC atual, CDI anualizado, IPCA 12m, projeções Focus, dólar
    PTAX e lista de eventos macro (COPOM, IPCA, leilões do Tesouro) nos
    próximos `dias_evento` dias.

    Args:
        dias_evento: horizonte do calendário em dias (padrão 30).

    Returns:
        Texto estruturado para o LLM citar em síntese. Cita fonte e data
        da última observação SELIC.
    """
    from backend.ingestion.macro.bcb import fetch_macro_snapshot
    from backend.ingestion.macro.calendar import fetch_eventos_proximos

    snap = fetch_macro_snapshot()
    if snap is None:
        return (
            "BCB SGS indisponível no momento — não consegui SELIC/IPCA/CDI ao vivo. "
            "Tente novamente em alguns minutos."
        )

    proj_selic = (
        f" (proj Focus 12m {snap.selic_proj_12m:.2f}%)"
        if snap.selic_proj_12m is not None else ""
    )
    proj_ipca = (
        f" (proj Focus {snap.ipca_proj_12m:.2f}%)"
        if snap.ipca_proj_12m is not None else ""
    )
    dolar = (
        f"USD/BRL: {snap.dolar_venda:.4f}\n"
        if snap.dolar_venda is not None else ""
    )

    eventos = fetch_eventos_proximos(dias=dias_evento)
    if eventos:
        linhas_eventos = "\n".join(
            f"- {e.data.isoformat()} · {e.nome} ({e.relevancia})" for e in eventos
        )
    else:
        linhas_eventos = (
            f"- (calendário macro indisponível ou sem eventos "
            f"nos próximos {dias_evento} dias)"
        )

    return (
        f"SELIC: {snap.selic_atual:.2f}%{proj_selic}\n"
        f"CDI anualizado: {snap.cdi_anualizado:.2f}%\n"
        f"IPCA 12m: {snap.ipca_12m:.2f}%{proj_ipca}\n"
        f"{dolar}"
        f"\nEventos próximos ({dias_evento}d):\n{linhas_eventos}\n"
        f"\nFonte: BCB SGS + BCB COPOM + IBGE + cronograma Tesouro · "
        f"última obs SELIC {snap.data_atualizacao}"
    )
