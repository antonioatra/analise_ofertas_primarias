"""Schemas Pydantic — espelho do `src/data/mockData.ts`.

Single Source of Truth dos tipos do domínio. Toda fronteira (ingestor → normalizer
→ tool → API → UI) usa estes modelos. Se um campo mudar aqui, o `mockData.ts`
TypeScript precisa mudar junto.
"""
from __future__ import annotations

from datetime import date, datetime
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
    # FIDC e NC entraram no schema porque o R160 atual tem ~400 cotas de FIDC
    # e ~10 notas comerciais em distribuição. Sem isso, Screener RF cobria só
    # 100/500 ofertas em circulação. Taxa estimada por tipo (FIDC sênior CDI+~
    # 2,5pp; NC CDI+~3,5pp); definitiva vem do prospecto via D22h quando lido.
    "FIDC",
    "NC",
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


# R2-pos — posicionamento de oferta primária RF na curva DI.
# Cada oferta cai num vértice diferente (pelo prazo), permitindo o assessor
# ler visualmente o spread implícito vs DI no vencimento equivalente.
class PosicionamentoCurva(BaseModel):
    pontos_curva: list[dict]  # [{contrato, vertice_anos, taxa_di}]
    oferta_vertice_anos: float
    oferta_taxa_nominal: float       # taxa nominal equivalente da oferta (em % a.a.)
    oferta_taxa_label: str           # ex: "IPCA+ 6.20%" ou "CDI + 1.85pp" — display
    cdi_atual: float                 # ânco usada na conversão
    ipca_12m: float                  # idem
    extrapolado: bool = False        # True quando vertice oferta > último vértice DI


class TituloTesouro(BaseModel):
    """Título público em distribuição no Tesouro Direto (fonte: Tesouro Transparente)."""
    tipo: str          # LFT, LTN, NTN-B, NTN-F, NTN-B Principal
    vencimento: date
    taxa_compra: float  # % a.a.
    taxa_venda: float
    pu_compra: float    # BRL
    pu_venda: float
    data_base: date     # dia da cotação


class Noticia(BaseModel):
    """Notícia agregada de feeds RSS públicos (Diferencial 5)."""
    titulo: str
    fonte: str          # G1 Economia | InfoMoney | Brazil Journal
    publicada_em: datetime
    url: str
    resumo: str         # snippet/description (truncado em 500 chars)
    emissores_match: list[str] = Field(default_factory=list)  # emissores citados
    sentiment: float | None = None  # qualitativo [-1.0, +1.0] via Ollama; None = não pontuado


class PrecoSecundario(BaseModel):
    """Cotação de debênture (ou letra) no mercado secundário.

    Fonte pública: ANBIMA publica TXT diário em
    `anbima.com.br/informacoes/merc-sec-debentures/arqs/db<YYMMDD>.txt`
    (sem auth, sob arquivo público; complemento gratuito ao secundário do B3).
    """
    codigo: str                                 # ex: "AALM12"
    emissor: str                                # ex: "AURA ALMAS MINERACAO S.A."
    vencimento: date | None = None
    indexador: str                              # ex: "DI + 1,6%", "IPCA + 6,5%"
    taxa_compra: float | None = None            # %
    taxa_venda: float | None = None             # %
    taxa_indicativa: float | None = None        # ANBIMA referência
    desvio_padrao: float | None = None
    pu: float | None = None                     # preço unitário em BRL
    duration: float | None = None               # em anos
    data_referencia: date


class OfertaCVM(BaseModel):
    """Oferta primária registrada na CVM sob Resolução 160 (regime atual desde 2022).

    Fonte: dados.cvm.gov.br/dados/OFERTA/DISTRIB/DADOS/oferta_distribuicao.zip,
    arquivo `oferta_resolucao_160.csv`.

    NÃO inclui taxa/indexador (esses vêm do prospecto, não da CVM). Para
    cruzar com pricing usar ANBIMA Data em conjunto (v1).
    """
    numero_requerimento: str
    numero_processo: str | None = None
    valor_mobiliario: str               # "Debêntures", "CRA", "CRI", "Cotas de FIDC"
    nome_emissor: str
    cnpj_emissor: str | None = None
    nome_lider: str | None = None       # banco coordenador líder (razão social)
    cnpj_lider: str | None = None       # D22-polish.10
    coordenador_canonico: str | None = None  # D22-polish.10 — "BTG Pactual", "Itaú BBA", etc.
    tipo_oferta: str                    # PRIMARIA / SECUNDARIA
    data_requerimento: date | None = None
    data_registro: date | None = None
    data_encerramento: date | None = None
    status: str                         # ex: "Oferta Encerrada", "Em Análise"
    qtde_total_registrada: float | None = None
    valor_total_registrado: float | None = None
    titulo_incentivado: bool = False    # Lei 12.431
    titulo_sustentavel: bool = False
    publico_alvo: str | None = None
    em_distribuicao: bool = False       # derivado: encerramento futuro ou nulo
    # Campos preenchidos só em emissões de cotas de FII (Anexo C da R160).
    gestor: str | None = None
    administrador: str | None = None

    # D22b — Campos estruturais do R160 antes não-lidos (spike 20/05/2026).
    # Preenchimento empírico vai de 12% (`descricao_garantias`) a 100%
    # (`escriturador`); todos opcionais. Em FII estes ficam 0% (são campos
    # de instrumento de dívida); ver bloco D22c logo abaixo.
    tipo_lastro: str | None = None                   # "Concentrado" | "Pulverizado" | ...
    descricao_lastro: str | None = None              # texto livre do lastro
    descricao_garantias: str | None = None           # texto livre das garantias
    avaliador_risco: str | None = None               # agência de rating ("Fitch", "S&P", ...)
    devedores_coobrigados: str | None = None         # nome(s) do devedor / coobrigado(s)
    endereco_emissor_url: str | None = None          # site do emissor (RI)
    destinacao_recursos: str | None = None           # texto livre do uso dos recursos
    agente_fiduciario: str | None = None
    custodiante: str | None = None
    escriturador: str | None = None
    grupo_coordenador: str | None = None             # "COORDENADOR PLENO" | "PARTICIPANTE ESPECIAL" | ...

    # D22c — Campos do R160 com boa cobertura tanto em RF quanto FII
    # (spike 20/05/2026 — slice FII: 97–100%; também válidos em RF).
    mercado_negociacao: str | None = None            # "Balcão Organizado" | "Bolsa" | ...
    regime_distribuicao: str | None = None           # "Melhores Esforços" | "Garantia Firme"
    bookbuilding: bool = False                       # CSV: "S" | "N"
    tipo_requerimento: str | None = None             # rito ("OPD Aut Profissional - sem bookbuilding", ...)
    numero_emissao_csv: int | None = None            # campo `Emissao` do CSV (55% em FII; prioridade sobre regex)

    # D22-polish.9 — Setor do emissor via CNAE (Receita Federal / BrasilAPI).
    # `setor` é o rótulo curado da tabela CNAE_SETOR (Energia / Imobiliário /
    # Agronegócio / Financeiro / ...). `cnae_descricao` é a descrição literal
    # do CNAE primário (mais granular, útil para tooltip).
    setor: str | None = None
    cnae_descricao: str | None = None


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
    confianca: Literal["baixa", "media", "alta"] | None = None  # D14 — tag exibida ao lado do número


class CoordenadorSindicato(BaseModel):
    """Coordenador líder + demais membros do sindicato de distribuição.

    Score derivado do volume agregado por CNPJ no R160 dos últimos 12m (IPO/FO)
    ou 36m (FII). Decisão D12: degradação consciente via janela viva + cache 90d,
    sem esticar conector para histórico amplo.
    """
    lider: str
    cnpj_lider: str | None = None
    demais: list[str] = Field(default_factory=list)


class HistoricoTaxa(BaseModel):
    mes: str
    taxa: float


VencedorCriterio = Literal["A", "B", "empate", "n/a"]


class CriterioComparacao(BaseModel):
    """Diferencial 7 — uma dimensão da comparação entre duas ofertas."""
    criterio: str                      # ex: "Taxa Efetiva Anual"
    valor_a: str                       # display de A (já formatado)
    valor_b: str                       # display de B
    vencedor: VencedorCriterio         # quem vence neste critério
    explicacao: str                    # por que vence (1 frase)
    peso: float = Field(ge=0, le=1)    # importância no score final


class ComparacaoOfertas(BaseModel):
    """Diferencial 7 — comparação A vs B com vencedor por critério + síntese."""
    oferta_a_id: str
    oferta_b_id: str
    criterios: list[CriterioComparacao]
    score_a: float = Field(ge=0, le=100)
    score_b: float = Field(ge=0, le=100)
    vencedor_geral: VencedorCriterio
    sintese: str                       # parágrafo natural com o porquê
    recomendacao_conservador: str      # por perfil
    recomendacao_arrojado: str
    alerta_compatibilidade: str | None = None  # ex: "tipos diferentes — comparação limitada"


TipoOfertaRV = Literal["IPO", "Follow-on", "Re-IPO", "Listagem BDR"]
TipoValorMobiliarioRV = Literal["Ações", "BDR", "UNIT"]


class OfertaRV(BaseModel):
    """Oferta primária de Renda Variável (IPO, Follow-on, BDR).

    Cobre o escopo do TAPI ("renda fixa e renda variável"). Fonte estrutural:
    CVM Resolução 160 (mesmo dataset das ofertas RF). Cotação para empresas
    já listadas vem do BRAPI (benchmark, não regulatório).
    """
    id: str
    emissor: str
    cnpj: str | None = None
    ticker: str | None = None  # None se ainda não listada (pré-IPO)
    tipo_valor_mobiliario: TipoValorMobiliarioRV
    tipo_oferta: TipoOfertaRV
    setor: str | None = None
    # D22-polish.15 — descrição CNAE granular (tooltip) + destinação dos
    # recursos vinda direto do R160 (mesmo campo já consumido em RF).
    cnae_descricao: str | None = None
    destinacao_recursos: str | None = None
    coordenador_lider: str | None = None
    cnpj_coordenador_lider: str | None = None
    coordenador_canonico: str | None = None  # D22-polish.10 — "BTG Pactual" / "Itaú BBA" / ...
    demais_coordenadores: list[str] = Field(default_factory=list)
    coordenadores: CoordenadorSindicato | None = None  # D14 — view agregada

    # D22-polish.10 — Natureza da oferta (R160 `Tipo_Oferta`): PRIMARIA / SECUNDARIA / MISTA.
    # Distinto de `tipo_oferta` (IPO/Follow-on) que é a classificação regulatória do papel.
    # Importante para o assessor: mista mexe com diluição; secundária é cash-out de
    # acionistas sem novo capital para a empresa.
    natureza_oferta: Literal["primaria", "secundaria", "mista"] | None = None
    # Público-alvo do prospecto (R160 `Publico_alvo`): "Profissional" | "Qualificado" | "Público Geral".
    publico_alvo: str | None = None

    # Estrutura da oferta
    numero_acoes_ofertadas: float | None = None
    preco_minimo: float | None = None       # faixa indicativa do bookbuilding
    preco_maximo: float | None = None
    preco_definido: float | None = None     # após bookbuilding
    valor_total_ofertado: float | None = None  # BRL
    valor_minimo_aplicacao: float | None = None

    # Lock-up e diluição (preenchido se prospecto curado) — D13 IPO/FO scoring
    lockup_meses: int | None = None
    qtd_acoes_existentes: float | None = None  # capital social pré-oferta

    # D22-polish.15 / §6.1 — Termos do prospecto preliminar RV. Preenchidos pelo
    # pipeline D22g quando a extração existe; UI esconde quando todos None.
    free_float_pos_pct: float | None = None
    lote_suplementar_pct: float | None = None    # greenshoe (típico 15%)
    lote_adicional_pct: float | None = None      # hot issue (típico 20%)
    # Citação do prospecto (mesmo padrão de `Oferta.taxa_trecho/taxa_pagina`).
    prospecto_url: str | None = None
    termos_trecho: str | None = None
    termos_pagina: int | None = None

    # Janela
    data_inicio: date | None = None
    data_fim: date | None = None
    data_liquidacao: date | None = None
    status: str  # "Em distribuição", "Encerrada", "Em análise", ...

    # Cotação atual (preenchido se ticker existe no BRAPI)
    cotacao_atual: float | None = None
    delta_24h_pct: float | None = None
    volume_dia: int | None = None
    market_cap: float | None = None
    minima_dia: float | None = None
    maxima_dia: float | None = None

    listada: bool = False
    fonte: Literal["cvm_real", "mock"] = "mock"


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

    # D14 — Coordenador líder + sindicato (extraído do CVM R160, opcional)
    coordenadores: CoordenadorSindicato | None = None

    valor_minimo: float = Field(ge=0)

    # D19 — Elevação a CVM real: True quando taxa/indexador foram inferidos
    # de heurística por tipo (CVM R160 não publica prospecto). UI deve mostrar
    # selo "Taxa estimada" e o Raio-X deve agregar SeloConfianca "baixa".
    taxa_estimada: bool = False
    # Link público para o prospecto na CVM (quando disponível).
    prospecto_url: str | None = None

    # D22h — Citação do prospecto (preenchido quando taxa_estimada=False e a
    # extração D22g devolveu o trecho original do PDF). UI usa em popover do
    # selo "✔ Taxa do prospecto · pg N".
    taxa_trecho: str | None = None
    taxa_pagina: int | None = None

    # D22-polish.9 — Setor amplo do emissor (Energia / Imobiliário / Agronegócio
    # / etc.) inferido do CNAE primário via BrasilAPI. `cnae_descricao` é a
    # descrição granular original — UI mostra como tooltip.
    setor: str | None = None
    cnae_descricao: str | None = None

    # D22-polish.10 — Coordenador canonicalizado (chave de agregação por
    # entidade real, não razão social). Ex.: "BTG PACTUAL SERVIÇOS FINANCEIROS
    # S/A DTVM" e "BANCO BTG PACTUAL S/A" colapsam em "BTG Pactual".
    coordenador_canonico: str | None = None

    # D22b — Estrutura da oferta vinda do R160 (fonte: CVM Resolução 160).
    # Distinta da taxa/indexador (esses ficam no prospecto). Preenchimento
    # parcial; UI esconde o bloco quando todos None.
    tipo_lastro: str | None = None
    lastro_descricao: str | None = None
    garantias: str | None = None
    rating_agencia: str | None = None
    devedores: str | None = None
    destinacao_recursos: str | None = None
    agente_fiduciario: str | None = None
    custodiante: str | None = None
    escriturador: str | None = None
    site_emissor: str | None = None


# ============================================================
# Relatório Analítico (TAPI: "relatórios analíticos com suporte
# quantitativo e interpretativo"). Consumido pela página /relatorio
# que exporta para PDF via window.print().
# ============================================================

class FiltrosRelatorio(BaseModel):
    tipo_oferta: list[str] | None = None
    distribuidor: list[str] | None = None
    indexador: str | None = None
    incluir_rv: bool = True
    incluir_rf: bool = True


class FonteUtilizada(BaseModel):
    nome: str          # "BCB SGS", "CVM Resolução 160", "ANBIMA Pública", ...
    url: str
    descricao: str
    data_coleta: str   # ISO


class RelatorioAnalitico(BaseModel):
    """Relatório analítico consolidado para apresentação/export PDF.

    5 blocos cobrindo o que o TAPI pede: panorama macro, ofertas
    consolidadas (RF + RV), anomalias, contexto de notícias, síntese
    interpretativa via LLM. Disclaimer regulatório embutido.
    """
    id: str
    gerado_em: datetime
    filtros: FiltrosRelatorio

    # Resumo executivo (TL;DR curto, abre o relatório)
    resumo_executivo: str

    # §1 Panorama Macro
    termometro: Termometro
    curva_di: list[PontoCurvaDI]
    eventos_proximos: list[EventoMacro]

    # §2 Top ofertas filtradas
    top_ofertas_rf: list[Oferta]
    top_ofertas_rv: list[OfertaRV]

    # §3 Anomalias
    anomalias: list[Anomalia]

    # §3b D14.5 — Oportunidades (composição score+anomaly).
    # Vazio até o agregador de distribuições reais (R160 cache 90d) estar
    # plugado; opcional sem quebrar contrato do frontend.
    oportunidades: list["Oportunidade"] = Field(default_factory=list)

    # §4 Contexto de notícias
    noticias_destaque: list[Noticia]

    # §5 Síntese interpretativa (LLM ou heurística determinística de fallback)
    sintese_executiva: str
    sintese_fonte: Literal["groq", "deterministico"]

    # Rodapé
    fontes_utilizadas: list[FonteUtilizada]
    disclaimer: str


# ============================================================
# D13 — Scoring v2 (motor de detecção de desvios de precificação)
# ============================================================

TipoComparacao = Literal["rf", "rv", "fii_emissao"]
ConfiancaScore = Literal["baixa", "media", "alta"]


# CoordenadorSindicato definida acima (precede Oferta e OfertaRV — D14).


class EmissaoFII(BaseModel):
    """Emissão primária de cota de FII. Variante 'fii_emissao' do scoring.

    Sem dataset CVM público para todos os campos — alguns (taxa_adm,
    custos_estruturacao) vêm de curadoria de prospecto. O scoring respeita
    `confianca: baixa` quando o dado é curado em vez de derivado de distribuição.
    """
    id: str
    nome_fundo: str
    ticker: str | None = None              # None na primeira emissão
    gestora: str
    cnpj_gestora: str | None = None
    administrador: str | None = None

    # Estrutura da emissão
    volume_total: float | None = None       # BRL
    preco_emissao: float | None = None
    quantidade_cotas: float | None = None

    # FII já listado emitindo nova série
    vp_cota_atual: float | None = None
    cotacao_atual: float | None = None
    numero_emissao: int = 1                  # 1ª, 2ª, 3ª emissão, …

    # Taxas e custos (do prospecto)
    taxa_administracao_pct: float | None = None  # % a.a.
    custo_estruturacao: float | None = None       # BRL absoluto
    custo_distribuicao: float | None = None       # BRL absoluto

    # Janela
    data_inicio: date | None = None
    data_fim: date | None = None
    status: str = "Em distribuição"

    fonte: Literal["cvm_real", "curado", "mock"] = "mock"

    # D22c — Estrutura da emissão vinda do R160 (slice FII, spike 20/05/2026).
    # Cobertura empírica no slice FII (n=1234): destinacao 99.1%, custodiante
    # 99.8%, escriturador 100%, grupo_coordenador 88.8%, publico_alvo 100%,
    # mercado_negociacao 96.7%, regime_distribuicao 100%, bookbuilding 100%,
    # tipo_requerimento 100%. Campos de instrumento de dívida (lastro,
    # garantias, agente_fiduciario, devedores) são 0% em FII — não espelhados.
    destinacao_recursos: str | None = None           # texto livre do uso dos recursos do fundo
    custodiante: str | None = None
    escriturador: str | None = None
    grupo_coordenador: str | None = None             # "COORDENADOR PLENO" | ...
    publico_alvo: str | None = None                  # "Profissional" | "Geral" | "Qualificado"
    mercado_negociacao: str | None = None            # "Balcão Organizado" | "Bolsa"
    regime_distribuicao: str | None = None           # "Melhores Esforços" | "Garantia Firme"
    bookbuilding: bool = False
    tipo_requerimento: str | None = None             # rito (ex: "OPD Aut Profissional - sem bookbuilding")
    # Enriquecimento via Informe Mensal Estruturado (CNPJ-indexed).
    segmento: str | None = None                      # "Logística" | "Recebíveis" | ...
    isin: str | None = None                          # do informe mensal (proxy de ticker)

    # D22-polish.8 — Decomposição da carteira via inf_mensal_fii_ativo_passivo
    # (CVM). Frações sobre `Total_Investido`. Soma <1 quando o restante cai em
    # "outros" (CEPAC, derivativos, etc.). `None` quando o FII ainda não publicou
    # informe (1ª emissão de fundo novo).
    pct_tijolo: float | None = None                  # Direitos_Bens_Imoveis + Outros_Direitos_Reais
    pct_papel: float | None = None                   # CRI + CRA + Debêntures + LCI/LCA/LIG + NP
    pct_fof: float | None = None                     # FII + FIP + FDIC + Fundo_Acoes + Outras_Cotas_FI
    pct_caixa: float | None = None                   # Disponibilidades + Tit_Publicos + Tit_Privados + Fundos_RF
    # Segmento inferido da composição (fallback quando Segmento_Atuacao curado
    # estiver ausente ou conflitar). Decisão de regra: ≥60% tijolo→"Tijolo";
    # ≥60% papel→"Recebíveis"; ≥40% FoF→"Fundo de Fundos"; senão "Híbrido".
    segmento_inferido: str | None = None


class CriterioScore(BaseModel):
    """Payload auditável de um critério de scoring.

    Contrato fechado em D13 (manual_metricas_ofertas_primarias.md §1):
    todo número que afeta decisão de investimento expõe valor + expressão +
    fonte + janela + confiança. O popover "ver fonte" do D18 lê este payload.
    """
    criterio: str                                  # ex: "tamanho_normalizado"
    valor: float | None                            # número cru (None se N/A)
    expressao: str                                 # fórmula literal (LaTeX/texto)
    fonte_url: str                                 # URL primária do dado
    data_coleta: str                               # ISO timestamp
    amostra: int                                   # N da distribuição usada
    confianca: ConfiancaScore                      # baixa | media | alta

    # Display + comparação A/B (mantém compat com CriterioComparacao na UI)
    valor_display: str                             # formatado para tela
    valor_oferta_a: str | None = None
    valor_oferta_b: str | None = None
    vencedor: VencedorCriterio = "n/a"
    peso: float = Field(ge=0, le=1)
    explicacao: str = ""                           # 1 frase do "porquê"
    flag_curado: bool = False                      # True se valor veio de curadoria, não distribuição


class AnomalyFlag(BaseModel):
    """Flag de anomalia estatística — alimenta D13.5/D14.5.

    Magnitude qualitativa derivada de |z|: 'moderada' (2 ≤ |z| < 3),
    'forte' (3 ≤ |z| < 4), 'extrema' (|z| ≥ 4).
    """
    criterio: str                                  # ex: "residual_emissor", "spread_vs_tipo"
    valor: float                                   # valor observado
    z_score: float
    magnitude: Literal["moderada", "forte", "extrema"]
    confianca: ConfiancaScore
    explicacao: str


class ComparacaoScore(BaseModel):
    """Output da camada 1 (scoring) — comparação A vs B com payload v2."""
    oferta_a_id: str
    oferta_b_id: str
    tipo: TipoComparacao
    criterios: list[CriterioScore]
    score_a: float = Field(ge=0, le=100)
    score_b: float = Field(ge=0, le=100)
    vencedor_geral: VencedorCriterio
    sintese: str
    alerta_compatibilidade: str | None = None
    # Recomendações por perfil — só RF (comparator v1 produz; RV/FII não).
    recomendacao_conservador: str | None = None
    recomendacao_arrojado: str | None = None


# ============================================================
# D14.5 — Opportunity (Camada 3: composição score + anomaly)
# ============================================================


class Oportunidade(BaseModel):
    """Composição de Camada 1 (scoring) + Camada 2 (anomaly).

    Regra D14.5: `anomaly_flag AND (score_qualidade ≥ mediana_tipo OR
    residual_anomalo_é_explicável)`. Anomalias com `confianca: baixa`
    nunca viram oportunidade *acionável* (overfitting narrativo bloqueado
    por construção, ver opportunity.py docstring).
    """
    oferta_id: str
    emissor: str
    tipo_oferta: str                          # "Debênture", "CRI", etc.
    flag: AnomalyFlag                         # anomalia que disparou
    score_qualidade: float = Field(ge=0, le=100)  # score_oportunidade da oferta
    mediana_tipo: float = Field(ge=0, le=100)     # mediana do mesmo tipo no recorte
    motivo: Literal[
        "score_acima_da_mediana",
        "residual_anomalo_explicavel",
        "ambos",
    ]
    acionavel: bool                            # False se confianca=baixa
    explicacao: str


# Resolve forward ref de `RelatorioAnalitico.oportunidades` (Oportunidade está
# definida depois do RelatorioAnalitico para manter o agrupamento por camada).
RelatorioAnalitico.model_rebuild()
