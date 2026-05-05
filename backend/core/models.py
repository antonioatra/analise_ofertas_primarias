"""Schemas Pydantic — espelho do `src/data/mockData.ts`.

Single Source of Truth dos tipos do domínio. Toda fronteira (ingestor → normalizer
→ tool → API → UI) usa estes modelos. Se um campo mudar aqui, o `mockData.ts`
TypeScript precisa mudar junto.
"""
from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

# ============================================================
# Tipos canônicos
# ============================================================

TipoOferta = Literal[
    "Debênture",
    "Debênture Incentivada",
    "CRI",
    "CRA",
    "CDB",
    "LCI",
    "LCA",
    "LF",
]

Distribuidor = Literal["BTG", "XP", "Itaú", "Bradesco", "Inter"]
Indexador = Literal["Prefixado", "CDI", "IPCA+"]
Veredito = Literal["Quente", "Morna", "Fria"]
PerfilRisco = Literal["Conservador", "Moderado", "Arrojado"]
Severidade = Literal["baixo", "medio", "alto"]
Relevancia = Literal["alta", "media", "baixa"]
TipoXAI = Literal["base", "adicao", "subtracao"]


# ============================================================
# Macro
# ============================================================

class Trend(BaseModel):
    icone: str
    categoria: str
    variacao_48h: float
    resumo: str
    sparkline: list[float]


class Anomalia(BaseModel):
    instituicao: str
    produto: str
    taxa_display: str
    descricao: str
    severidade: Severidade


class EventoMacro(BaseModel):
    data: date
    nome: str
    relevancia: Relevancia


class Termometro(BaseModel):
    selic_atual: float
    selic_projecao_12m: float
    ipca_12m: float
    ipca_projecao: float
    dolar: float
    ibovespa: str
    ibovespa_delta: float
    resumo_ia: str


class CenarioMacro(BaseModel):
    termometro: Termometro
    trends: list[Trend]
    anomalias: list[Anomalia]
    eventos_proximos: list[EventoMacro]


class PontoCurvaDI(BaseModel):
    contrato: str
    hoje: float
    d30_atras: float = Field(alias="30d_atras")
    d90_atras: float = Field(alias="90d_atras")

    model_config = {"populate_by_name": True}


# ============================================================
# Ofertas Primárias
# ============================================================

class Lastro(BaseModel):
    """Diferencial 1 — Lastro Decoder. Apenas CRI/CRA."""
    devedor_principal: str
    concentracao_pct: float = Field(ge=0, le=100)
    setor: str
    rating_lastro: str
    quality_score: float = Field(ge=0, le=100)
    explicacao: str


class XAIDriver(BaseModel):
    """Diferencial 4 — Macro-XAI Waterfall (saída do SHAP)."""
    fator: str
    impacto: float
    tipo: TipoXAI
    explicacao: str | None = None


class HistoricoTaxa(BaseModel):
    mes: str
    taxa: float


class Oferta(BaseModel):
    id: str

    # Identidade
    instituicao: str  # = emissor (alias mantido para compat com frontend)
    emissor: str
    distribuidor: list[Distribuidor]
    produto: str  # display string ("CDB Pós", "Debênture Inc.", ...)
    tipo: TipoOferta

    # Taxa
    indexador: Indexador
    taxa: float
    unidade: str  # "%", "% CDI", etc

    # Prazo
    prazo_dias: int = Field(ge=1)
    prazo_label: str
    prazo_meses: int = Field(ge=1)

    # Risco e classificação
    perfil_risco: PerfilRisco
    rating: str
    spread_vs_media: float
    delta_24h: float
    score_oportunidade: float = Field(ge=0, le=100)
    veredito: Veredito

    # Diferencial 3 — Janela de Reserva Inteligente
    validade_horas: int
    janela_inicio: date
    janela_fim: date
    urgency_score: float = Field(ge=0, le=100)

    # Diferencial 1 — Lastro (apenas CRI/CRA)
    lastro: Lastro | None = None

    # Diferencial 2 — Primário ↔ Secundário
    taxa_secundario: float | None = None
    premio_bps: int | None = None

    valor_minimo: float = Field(ge=0)
