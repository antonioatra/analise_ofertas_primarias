"""StateGraph LangGraph — Router → (Screener|Macro) → Synthesizer.

Padrão de construção:
    User msg → router (classifica intent) → tool específica → synthesizer (LLM) → resposta

LLM via wrapper único `backend.ml.llm_client`. Em modo normal, falha
do Ollama propaga `OllamaUnavailable` para o caller traduzir em 503
(política sem-mock-silencioso, v4 10/05). O caller decide se cai em
template de demo.
"""
from __future__ import annotations

import logging
from functools import lru_cache

import re

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph import END, StateGraph

from backend.agents.state import AgentState, Intent
from backend.agents.tools.compare_tool import compare_tool
from backend.agents.tools.screener_tool import screener_args_from_query, screener_tool
from backend.ml.llm_client import OllamaUnavailable, generate as llm_generate

logger = logging.getLogger(__name__)


# ============================================================
# Nós do grafo
# ============================================================

KEYWORDS_SCREENER = (
    "oferta", "ofertas", "screener", "debênture", "debenture",
    "cri", "cra", "cdb", "lci", "lca", "filtrar",
)
KEYWORDS_MACRO = ("copom", "selic", "ipca", "macro", "cenário", "cenario", "curva")
KEYWORDS_COMPARE = (
    "comparar", "comparação", "comparacao", "vs", " versus ",
    "qual é melhor", "qual e melhor", "qual a melhor", "diferença",
    "diferenca", "head-to-head", "head to head",
)

# Regex para extrair IDs de oferta (formato OF-NNNN) da pergunta
ID_PATTERN = re.compile(r"\bOF-\d{4}\b", re.IGNORECASE)


def router_node(state: AgentState) -> dict:
    """Classifica a intenção do usuário a partir da última mensagem.

    Prioridade: compare (se 2+ IDs OF-NNNN OU keyword de comparação)
              > screener > macro > general.
    """
    msg = state["messages"][-1].content if state.get("messages") else ""
    msg_low = msg.lower()
    ids = ID_PATTERN.findall(msg)

    intent: Intent
    if len(ids) >= 2 or any(kw in msg_low for kw in KEYWORDS_COMPARE):
        intent = "compare"
    elif any(kw in msg_low for kw in KEYWORDS_SCREENER):
        intent = "screener"
    elif any(kw in msg_low for kw in KEYWORDS_MACRO):
        intent = "macro"
    else:
        intent = "general"
    logger.debug("Router classificou intent=%s para msg=%r (ids=%s)", intent, msg_low[:80], ids)
    return {"intent": intent}


def screener_node(state: AgentState) -> dict:
    """Extrai filtros da pergunta e chama screener_tool."""
    query = state["messages"][-1].content
    args = screener_args_from_query(query)
    result = screener_tool.invoke(args)
    return {"tool_results": {"screener": result}}


def compare_node(state: AgentState) -> dict:
    """Extrai 2 IDs de oferta da pergunta e chama compare_tool.

    Se não houver 2 IDs explícitos, devolve mensagem orientadora.
    """
    query = state["messages"][-1].content
    ids = ID_PATTERN.findall(query)
    ids_norm = [i.upper() for i in ids]

    if len(ids_norm) < 2:
        result = (
            "Para comparar, cite 2 IDs de ofertas (formato OF-NNNN). "
            "Exemplo: 'Compare OF-1000 com OF-1210'."
        )
    else:
        result = compare_tool.invoke({"id_a": ids_norm[0], "id_b": ids_norm[1]})

    return {"tool_results": {"compare": result}}


def macro_node(state: AgentState) -> dict:
    """Resumo macro determinístico — em v1 chama Macro Calendar tool + BCB."""
    from backend.core.mock_data import gerar_cenario_macro
    cenario = gerar_cenario_macro()
    eventos = "\n".join(
        f"- {e.data.isoformat()} · {e.nome} ({e.relevancia})"
        for e in cenario.eventos_proximos
    )
    resumo = (
        f"Termômetro IA: {cenario.termometro.resumo_ia}\n\n"
        f"SELIC: {cenario.termometro.selic_atual}% (proj 12m {cenario.termometro.selic_projecao_12m}%)\n"
        f"IPCA 12m: {cenario.termometro.ipca_12m}%\n\n"
        f"Eventos próximos:\n{eventos}"
    )
    return {"tool_results": {"macro": resumo}}


SYSTEM_PROMPT = """Você é um analista do BTG Pactual especializado em ofertas primárias \
de renda fixa (debêntures, CRIs, CRAs, CDBs, LCIs, LCAs, LFs).

Responda à pergunta do usuário em português brasileiro, conciso, técnico mas acessível.
Use os dados das ferramentas como fonte da verdade — cite IDs de ofertas, taxas e \
distribuidores quando disponíveis. Se a ferramenta não encontrou dados, diga isso \
explicitamente em vez de inventar.

Sempre que possível, encerre com 'Fontes:' citando as ferramentas usadas."""


def synthesizer_node(state: AgentState) -> dict:
    """Junta tool results + pergunta original numa resposta natural via LLM.

    Sem tool_results (intent='general'): devolve orientação determinística
    (não precisa do LLM — não é caso de falha).

    Com tool_results: tenta gerar pelo Ollama. Se o LLM falhar, propaga
    `OllamaUnavailable` para o caller (`processar_pergunta`) tratar.
    Política v4: sem-mock-silencioso em modo normal.
    """
    user_msg = state["messages"][-1].content if state.get("messages") else ""
    tool_results = state.get("tool_results") or {}

    if not tool_results:
        answer = (
            "Não classifiquei a pergunta numa categoria com ferramenta disponível "
            "(screener / macro / compare). Reformule citando ofertas, instituições, "
            "ou eventos macro que eu posso consultar."
        )
        return {"final_answer": answer, "messages": [AIMessage(content=answer)]}

    tool_text = "\n\n".join(f"[{nome}]\n{conteudo}" for nome, conteudo in tool_results.items())
    prompt = (
        f"{SYSTEM_PROMPT}\n\n"
        f"# Pergunta do usuário\n{user_msg}\n\n"
        f"# Saída das ferramentas\n{tool_text}\n\n"
        f"# Resposta:"
    )
    answer = llm_generate(prompt)
    return {"final_answer": answer, "messages": [AIMessage(content=answer)]}


# ============================================================
# Construção do grafo
# ============================================================

def _route_intent(state: AgentState) -> str:
    intent = state.get("intent") or "general"
    return intent if intent in ("screener", "macro", "compare") else "synthesizer"


@lru_cache(maxsize=1)
def build_graph():
    """Compila e cacheia o StateGraph (1 instância por processo)."""
    workflow = StateGraph(AgentState)
    workflow.add_node("router", router_node)
    workflow.add_node("screener", screener_node)
    workflow.add_node("macro", macro_node)
    workflow.add_node("compare", compare_node)
    workflow.add_node("synthesizer", synthesizer_node)

    workflow.set_entry_point("router")
    workflow.add_conditional_edges(
        "router",
        _route_intent,
        {
            "screener": "screener",
            "macro": "macro",
            "compare": "compare",
            "synthesizer": "synthesizer",
        },
    )
    workflow.add_edge("screener", "synthesizer")
    workflow.add_edge("macro", "synthesizer")
    workflow.add_edge("compare", "synthesizer")
    workflow.add_edge("synthesizer", END)

    return workflow.compile()


def processar_pergunta(pergunta: str, contexto: str | None = None) -> str:
    """Função pública chamada pela API.

    Recebe pergunta em linguagem natural; devolve resposta final do agente.
    Propaga `OllamaUnavailable` se o synthesizer não conseguir gerar
    resposta (caller traduz para 503 em modo normal).
    """
    graph = build_graph()
    initial: AgentState = {
        "messages": [HumanMessage(content=pergunta)],
        "intent": None,
        "tool_results": {},
        "final_answer": None,
    }
    final_state = graph.invoke(initial)
    return final_state.get("final_answer") or "[agente sem resposta]"


def gerar_template_demo(pergunta: str) -> str:
    """Resposta determinística para modo demo quando o LLM está offline.

    Roda router + tool sem chamar o synthesizer. Devolve as saídas das
    ferramentas com aviso de que não passou pelo LLM. Só deve ser usada
    quando `processar_pergunta` levantou `OllamaUnavailable` E o caller
    está em modo demo (header `X-Demo-Mode: 1` ou env `DEMO_MODE=1`).
    """
    state: AgentState = {
        "messages": [HumanMessage(content=pergunta)],
        "intent": None,
        "tool_results": {},
        "final_answer": None,
    }
    state.update(router_node(state))  # type: ignore[arg-type]
    intent = state.get("intent") or "general"
    if intent == "screener":
        state.update(screener_node(state))  # type: ignore[arg-type]
    elif intent == "macro":
        state.update(macro_node(state))  # type: ignore[arg-type]
    elif intent == "compare":
        state.update(compare_node(state))  # type: ignore[arg-type]

    tool_results = state.get("tool_results") or {}
    if not tool_results:
        return (
            "[DEMO — LLM offline] Reformule citando ofertas, instituições ou "
            "eventos macro consultáveis (screener / macro / compare)."
        )
    tool_text = "\n\n".join(f"[{nome}]\n{conteudo}" for nome, conteudo in tool_results.items())
    return (
        f"[DEMO — LLM offline, síntese omitida]\n\n{tool_text}\n\n"
        f"Fontes: {', '.join(tool_results.keys())}"
    )


# Reexport para callers (api/main.py) que precisam tratar 503 vs demo
__all__ = ["processar_pergunta", "gerar_template_demo", "OllamaUnavailable"]
