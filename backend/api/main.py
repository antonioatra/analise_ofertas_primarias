"""FastAPI — Agente de Ofertas Primárias (BTG Pactual case).

Endpoints REST + SSE consumidos pelo frontend Next.js.
v0: serve do mock_data; conectores reais entram em v1.
"""
from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from backend.core.comparator import comparar_ofertas
from backend.core.mock_data import (
    gerar_cenario_macro,
    gerar_curva_di,
    gerar_historico_oferta_stub,
    gerar_ofertas_mercado,
    gerar_sintetica_llm,
    gerar_xai_drivers,
)
from backend.core.models import (
    CenarioMacro,
    ComparacaoOfertas,
    Distribuidor,
    Lastro,
    Noticia,
    Oferta,
    OfertaCVM,
    PontoCurvaDI,
    PrecoSecundario,
    TipoOferta,
    TituloTesouro,
    XAIDriver,
)
from backend.ingestion.connectors.cvm import fetch_ofertas_cvm
from backend.ingestion.connectors.secundario import fetch_secundario
from backend.ingestion.connectors.tesouro import fetch_titulos_tesouro
from backend.ingestion.macro.bcb import fetch_macro_snapshot
from backend.ingestion.news.collector import fetch_noticias, fontes_disponiveis

# ============================================================
# App
# ============================================================

app = FastAPI(
    title="Agente de Ofertas Primárias — API",
    description="Backend do case BTG Pactual: análise e contextualização de ofertas primárias.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Cache em memória para o v0 (mock determinístico). v1 vai para Postgres.
_OFERTAS_CACHE: list[Oferta] = []


def _ofertas() -> list[Oferta]:
    global _OFERTAS_CACHE
    if not _OFERTAS_CACHE:
        _OFERTAS_CACHE = gerar_ofertas_mercado(seed=42)
    return _OFERTAS_CACHE


def _achar_oferta(oferta_id: str) -> Oferta:
    for o in _ofertas():
        if o.id == oferta_id:
            return o
    raise HTTPException(status_code=404, detail=f"Oferta '{oferta_id}' não encontrada.")


# ============================================================
# Health
# ============================================================

@app.get("/")
def health_check():
    return {"status": "ok", "service": "agente-ofertas-primarias", "version": app.version}


# ============================================================
# Insights macro (Dashboard)
# ============================================================

class InsightsResponse(BaseModel):
    cenario: CenarioMacro
    curva_di: list[PontoCurvaDI]
    fonte_macro: Literal["bcb_real", "mock"]


@app.get("/api/v1/market/insights", response_model=InsightsResponse, response_model_by_alias=True)
def get_insights():
    """Snapshot macro + curva DI para o Dashboard.

    SELIC e IPCA12m vêm do BCB SGS em tempo real (com retry + fallback p/ mock).
    Inclui Diferencial 6 (Macro Calendar) via `cenario.eventos_proximos`.
    """
    cenario = gerar_cenario_macro()
    fonte: Literal["bcb_real", "mock"] = "mock"

    snap = fetch_macro_snapshot()
    if snap is not None:
        cenario = cenario.model_copy(
            update={"termometro": cenario.termometro.model_copy(update=snap.to_termometro_overrides())}
        )
        fonte = "bcb_real"

    return InsightsResponse(cenario=cenario, curva_di=gerar_curva_di(), fonte_macro=fonte)


# ============================================================
# Screener
# ============================================================

@app.get("/api/v1/market/screener", response_model=list[Oferta])
def get_screener(
    tipo: list[TipoOferta] | None = Query(default=None),
    distribuidor: list[Distribuidor] | None = Query(default=None),
    indexador: str | None = Query(default=None),
    prazo_min_meses: int | None = Query(default=None, ge=1),
    prazo_max_meses: int | None = Query(default=None, ge=1),
    apenas_janela_aberta: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=500),
):
    """Lista ofertas primárias com filtros.

    Diferencial 3 (Janela Inteligente) exposto via `apenas_janela_aberta`
    e ordenação por `urgency_score`.
    """
    from datetime import date as _date

    resultado = list(_ofertas())

    if tipo:
        resultado = [o for o in resultado if o.tipo in tipo]
    if distribuidor:
        resultado = [
            o for o in resultado if any(d in o.distribuidor for d in distribuidor)
        ]
    if indexador:
        resultado = [o for o in resultado if o.indexador == indexador]
    if prazo_min_meses is not None:
        resultado = [o for o in resultado if o.prazo_meses >= prazo_min_meses]
    if prazo_max_meses is not None:
        resultado = [o for o in resultado if o.prazo_meses <= prazo_max_meses]
    if apenas_janela_aberta:
        hoje = _date.today()
        resultado = [o for o in resultado if o.janela_inicio <= hoje <= o.janela_fim]

    return resultado[:limit]


# ============================================================
# Oferta individual
# ============================================================

@app.get("/api/v1/offer/{oferta_id}", response_model=Oferta)
def get_oferta(oferta_id: str):
    return _achar_oferta(oferta_id)


# ============================================================
# Raio-X — XAI (Diferencial 4)
# ============================================================

class XAIResponse(BaseModel):
    oferta_id: str
    sintetica_llm: str
    drivers: list[XAIDriver]
    historico_12m: list[dict]


@app.get("/api/v1/offer/{oferta_id}/xai", response_model=XAIResponse)
def get_xai(oferta_id: str):
    """Decomposição waterfall + síntese LLM + histórico 12m."""
    oferta = _achar_oferta(oferta_id)
    return XAIResponse(
        oferta_id=oferta.id,
        sintetica_llm=gerar_sintetica_llm(oferta.emissor, oferta.taxa, oferta.veredito),
        drivers=gerar_xai_drivers(oferta.taxa),
        historico_12m=gerar_historico_oferta_stub(oferta.taxa, meses=12),
    )


# ============================================================
# Lastro (Diferencial 1) — apenas CRI/CRA
# ============================================================

@app.get("/api/v1/offer/{oferta_id}/lastro", response_model=Lastro)
def get_lastro(oferta_id: str):
    oferta = _achar_oferta(oferta_id)
    if oferta.lastro is None:
        raise HTTPException(
            status_code=404,
            detail=f"Oferta {oferta.tipo} não tem lastro (Lastro Decoder aplicável apenas a CRI/CRA).",
        )
    return oferta.lastro


# ============================================================
# Primário ↔ Secundário (Diferencial 2)
# ============================================================

class PrimarioSecundarioResponse(BaseModel):
    oferta_id: str
    taxa_primario: float
    taxa_secundario: float | None
    premio_bps: int | None
    interpretacao: Literal[
        "agio_significativo", "agio_moderado", "alinhado", "desconto_moderado", "desconto_significativo", "sem_referencia"
    ]


@app.get("/api/v1/offer/{oferta_id}/primario-secundario", response_model=PrimarioSecundarioResponse)
def get_primario_secundario(oferta_id: str):
    oferta = _achar_oferta(oferta_id)
    bps = oferta.premio_bps
    if bps is None:
        interpretacao = "sem_referencia"
    elif bps >= 30:
        interpretacao = "agio_significativo"
    elif bps >= 10:
        interpretacao = "agio_moderado"
    elif bps > -10:
        interpretacao = "alinhado"
    elif bps > -30:
        interpretacao = "desconto_moderado"
    else:
        interpretacao = "desconto_significativo"

    return PrimarioSecundarioResponse(
        oferta_id=oferta.id,
        taxa_primario=oferta.taxa,
        taxa_secundario=oferta.taxa_secundario,
        premio_bps=bps,
        interpretacao=interpretacao,
    )


# ============================================================
# Mercado Secundário (ANBIMA público — Diferencial 2 com dados reais)
# ============================================================

class SecundarioResponse(BaseModel):
    precos: list[PrecoSecundario]
    total: int
    data_referencia: date | None
    fonte: Literal["anbima_publico", "vazio"]


@app.get("/api/v1/market/secundario", response_model=SecundarioResponse)
def get_secundario(
    emissor: str | None = Query(default=None),
    com_taxa_indicativa: bool = Query(default=True),
    limit: int = Query(default=100, ge=1, le=500),
):
    """Cotações do secundário ANBIMA (debêntures, letras, CRA com taxa indicativa).

    Fonte pública (sem auth) — Diferencial 2 (Primário ↔ Secundário) com dados reais.
    Cache de 24h por data; busca retroativa até 7 dias se o dia atual não foi publicado.
    """
    precos, data_ref = fetch_secundario(
        emissor_contains=emissor,
        com_taxa_indicativa=com_taxa_indicativa,
        limit=limit,
    )
    return SecundarioResponse(
        precos=precos,
        total=len(precos),
        data_referencia=data_ref,
        fonte="anbima_publico" if precos else "vazio",
    )


# ============================================================
# CVM — Ofertas Primárias Reais (Resolução 160)
# ============================================================

class OfertasCVMResponse(BaseModel):
    ofertas: list[OfertaCVM]
    total: int
    fonte: Literal["cvm_real", "vazio"]


@app.get("/api/v1/market/cvm/ofertas", response_model=OfertasCVMResponse)
def get_ofertas_cvm(
    apenas_em_distribuicao: bool = Query(default=True),
    apenas_primaria: bool = Query(default=True),
    apenas_escopo: bool = Query(default=True),
    distribuidor_lider: str | None = Query(default=None, description="Substring no Nome_Lider (ex: BTG, XP, Itaú)"),
    limit: int = Query(default=50, ge=1, le=500),
):
    """Ofertas primárias **reais** registradas na CVM sob Resolução 160.

    Cobre: Debêntures, CRI, CRA, Cotas de FIDC, Notas Comerciais, Letras Financeiras.
    Dados oficiais e atualizados diariamente. Cache 24h em disco.

    NÃO inclui taxa/indexador (vêm do prospecto, não da CVM). Cruzamento
    com pricing ANBIMA entra em v1.
    """
    ofertas = fetch_ofertas_cvm(
        apenas_em_distribuicao=apenas_em_distribuicao,
        apenas_primaria=apenas_primaria,
        apenas_escopo=apenas_escopo,
        distribuidor_lider=distribuidor_lider,
        limit=limit,
    )
    return OfertasCVMResponse(
        ofertas=ofertas,
        total=len(ofertas),
        fonte="cvm_real" if ofertas else "vazio",
    )


# ============================================================
# Notícias RSS (Diferencial 5, fonte real — sem RAG ainda)
# ============================================================

class NoticiasResponse(BaseModel):
    noticias: list[Noticia]
    total: int
    fontes: list[str]


@app.get("/api/v1/news", response_model=NoticiasResponse)
def get_noticias(
    emissor: str | None = Query(default=None, description="Filtra notícias que mencionam este emissor (substring case-insensitive)"),
    apenas_com_match: bool = Query(default=False, description="Apenas notícias com pelo menos um emissor tracked"),
    limit: int = Query(default=20, ge=1, le=100),
):
    """Notícias agregadas dos feeds RSS (G1 Economia, InfoMoney, Brazil Journal).

    Diferencial 5 — versão sem RAG. Em v1, indexação em pgvector
    + busca semântica entra aqui.
    """
    noticias = fetch_noticias(emissor=emissor, apenas_com_match=apenas_com_match, limit=limit)
    return NoticiasResponse(noticias=noticias, total=len(noticias), fontes=fontes_disponiveis())


# ============================================================
# Tesouro Direto (fonte real)
# ============================================================

class TesouroResponse(BaseModel):
    titulos: list[TituloTesouro]
    total: int
    fonte: Literal["tesouro_real", "vazio"]


@app.get("/api/v1/macro/tesouro", response_model=TesouroResponse)
def get_tesouro(apenas_em_oferta: bool = Query(default=True)):
    """Lista de títulos do Tesouro Direto com taxas e PUs reais.

    Fonte: Tesouro Transparente (open data, sem auth). Cache 24h em disco.
    Em caso de falha de rede, devolve lista vazia (chamador trata).
    """
    titulos = fetch_titulos_tesouro(apenas_em_oferta=apenas_em_oferta)
    return TesouroResponse(
        titulos=titulos,
        total=len(titulos),
        fonte="tesouro_real" if titulos else "vazio",
    )


# ============================================================
# Comparador head-to-head (Diferencial 7)
# ============================================================

@app.get("/api/v1/compare", response_model=ComparacaoOfertas)
def get_compare(
    id_a: str = Query(..., description="ID da oferta A"),
    id_b: str = Query(..., description="ID da oferta B"),
):
    """Compara duas ofertas primárias por 8 critérios ponderados.

    Retorna vencedor por critério (TEA, rating, lastro, prêmio, urgência,
    score, ticket mínimo, incentivo fiscal), score 0–100 para cada lado,
    síntese natural e recomendações por perfil (conservador / arrojado).

    Diferencial 7: explicabilidade do "porque A é melhor que B" em vez de
    apenas listar as duas lado a lado.
    """
    if id_a == id_b:
        raise HTTPException(status_code=400, detail="IDs A e B precisam ser diferentes.")
    a = _achar_oferta(id_a)
    b = _achar_oferta(id_b)

    cenario = gerar_cenario_macro()
    return comparar_ofertas(
        a, b,
        cdi_anual=cenario.termometro.selic_atual * 0.998,  # CDI ≈ SELIC - 0.02pp
        ipca_anual=cenario.termometro.ipca_12m,
    )


# ============================================================
# Co-piloto (chat) — stub para v0
# ============================================================

class ChatRequest(BaseModel):
    message: str
    context: str | None = None


class ChatResponse(BaseModel):
    response: str


@app.post("/api/v1/chat", response_model=ChatResponse)
def chat(request: ChatRequest):
    """Co-piloto via LangGraph: router → (screener|macro) → synthesizer.

    Synthesizer usa Ollama local (qwen2.5-coder por padrão) com fallback
    determinístico se o Ollama estiver offline.
    """
    from backend.agents.graph import processar_pergunta

    resposta = processar_pergunta(request.message, request.context)
    return ChatResponse(response=resposta)


# ============================================================
# Entry point
# ============================================================

if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.api.main:app", host="0.0.0.0", port=8000, reload=True)
