from langchain_community.chat_models import ChatOllama
from langchain_core.messages import SystemMessage, HumanMessage
from langgraph.graph import StateGraph, END
from typing import TypedDict, Annotated, Sequence
import operator

# State para o Grafo do LangGraph
class AgentState(TypedDict):
    messages: Annotated[Sequence[any], operator.add]
    context: str

# Configurando o LLM Local via Ollama
# Você precisa rodar 'ollama run llama3' ou 'ollama run qwen2.5-coder' no seu terminal primeiro!
llm = ChatOllama(model="llama3", temperature=0.1)

def call_model(state: AgentState):
    messages = state["messages"]
    context = state.get("context", "")
    
    # Adicionando contexto do mercado de crédito
    system_prompt = SystemMessage(
        content=f"Você é um especialista em mercado de crédito e inteligência financeira. Responda baseado no seguinte contexto: {context}"
    )
    
    response = llm.invoke([system_prompt] + messages)
    return {"messages": [response]}

# Montando o LangGraph
workflow = StateGraph(AgentState)
workflow.add_node("agent", call_model)
workflow.set_entry_point("agent")
workflow.add_edge("agent", END)

# Compilando o aplicativo
app_agent = workflow.compile()

def processar_pergunta(pergunta: str, contexto_mercado: str = "") -> str:
    """Função exportada para ser usada pela API FastAPI"""
    inputs = {
        "messages": [HumanMessage(content=pergunta)],
        "context": contexto_mercado
    }
    
    # Invoca o LangGraph
    final_state = app_agent.invoke(inputs)
    
    return final_state["messages"][-1].content
