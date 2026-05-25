"""AgentState — estado tipado do StateGraph LangGraph."""
from __future__ import annotations

from operator import add
from typing import Annotated, Literal, TypedDict

from langchain_core.messages import BaseMessage

Intent = Literal["screener", "macro", "compare", "rv", "general"]


class AgentState(TypedDict, total=False):
    """Estado do agente.

    `messages` é Annotated com operator.add para LangGraph empilhar mensagens
    automaticamente entre nós (padrão da framework).
    """
    messages: Annotated[list[BaseMessage], add]
    intent: Intent | None
    tool_results: dict[str, str]
    final_answer: str | None
