# Solução Técnica — Agente Inteligente de Ofertas Primárias

> **Autor:** [Antônio Augusto Tavares Ribeiro André](https://www.linkedin.com/in/antonio-andr%C3%A9/)
> **Última atualização:** 25/05/2026

Documento técnico consolidado da solução — escopo, arquitetura, fontes, modelagem, decisões, agente, e limitações declaradas.

---

## Sumário

1. [Recorte do produto](#1-recorte-do-produto)
2. [Arquitetura](#2-arquitetura)
3. [Stack](#3-stack)
4. [Política de fontes — sem mock silencioso](#4-política-de-fontes--sem-mock-silencioso)
5. [Camadas analíticas](#5-camadas-analíticas)
6. [Pipeline de prospecto (CVM)](#6-pipeline-de-prospecto-cvm)
7. [Agente conversacional (LLM-driven)](#7-agente-conversacional-llm-driven)
8. [Endpoints da API](#8-endpoints-da-api)
9. [Telas e fluxos](#9-telas-e-fluxos)
10. [Métricas e scoring](#10-métricas-e-scoring)
11. [Política do LLM](#11-política-do-llm)
12. [Compliance e rastreabilidade](#12-compliance-e-rastreabilidade)
13. [Limitações declaradas](#13-limitações-declaradas)
14. [Estrutura do projeto](#14-estrutura-do-projeto)

---

## 1. Recorte do produto

Foco estrito em **ofertas primárias** do mercado de capitais brasileiro:

| Linha | Cobertura | Fonte regulatória |
|---|---|---|
| **Renda Fixa primária** | Debênture (incl. Lei 12.431 — incentivada), CRI, CRA, LF, NC, FIDC | CVM Resolução 160 |
| **Renda Variável primária** | IPO, Follow-on, Re-IPO, BDR | CVM Resolução 160 + cadastro CVM |
| **Emissões primárias de FII** | Cotas de FII e FIAGRO-FII (Anexo C do R160) | CVM R160 + Informe Mensal Estruturado |

**Fora do escopo:** mercado secundário amplo (entra só como benchmark — Ibov no termômetro, cotação de empresa em follow-on, prêmio primário↔secundário). Sem execução de ordens, bookbuilding proprietário ou integração com terminais Bloomberg/Refinitiv.

Por quê esse recorte: o produto cobre o ciclo de **decisão sobre oferta em distribuição** — não análise de carteira em mercado secundário.

---

## 2. Arquitetura

```
┌────────────────────────────────────────────────────────────────┐
│ Camada 5 — Apresentação (Next.js 16 + React 19 + TypeScript)   │
│   Dashboard · Screener · Raio-X · Compare · RV · FII · Copilot │
└─────────────────────────┬──────────────────────────────────────┘
                          │ HTTPS REST
┌─────────────────────────▼──────────────────────────────────────┐
│ Camada 4 — API + Agente (FastAPI + LangGraph + Groq tools)     │
│   Endpoints REST · Agente ReAct LLM-driven · 4 tools           │
└─────────────────────────┬──────────────────────────────────────┘
                          │
┌─────────────────────────▼──────────────────────────────────────┐
│ Camada 3 — Domínio (backend/core/)                             │
│   scoring · anomaly · opportunity · math_engine · ML/XAI       │
│   cvm_to_oferta · cvm_to_emissao_fii                           │
└─────────────────────────┬──────────────────────────────────────┘
                          │
┌─────────────────────────▼──────────────────────────────────────┐
│ Camada 2 — Pipeline de prospecto (backend/data/, ml/)          │
│   Discovery SRE · Download dedupado · Extração LLM + validador │
└─────────────────────────┬──────────────────────────────────────┘
                          │
┌─────────────────────────▼──────────────────────────────────────┐
│ Camada 1 — Ingestão (backend/ingestion/)                       │
│   CVM R160 · CVM IPE · Informe Mensal FII · BCB SGS · ANBIMA   │
│   Tesouro · BRAPI · COPOM · IBGE IPCA · RSS notícias · CNAE    │
└────────────────────────────────────────────────────────────────┘
```

---

## 3. Stack

| Camada | Tecnologia |
|---|---|
| Frontend | **Next.js 16** (App Router), **React 19**, TypeScript, Recharts, lucide-react |
| Backend | **Python 3.11+**, **FastAPI**, Pydantic v2 |
| Agente | **LangChain 1.x** (tools/messages) + **LangGraph 1.x** + **Groq tool calling** nativo |
| LLM (síntese) | `llama-3.1-8b-instant` (Groq LPU ~150ms) |
| LLM (tool calling) | `meta-llama/llama-4-scout-17b-16e-instruct` |
| LLM (extração estruturada) | `llama-3.3-70b-versatile` |
| Macro | BCB SGS, BCB Olinda, IBGE v3, BCB COPOM |
| Ofertas | CVM R160 (open data) + Informe Mensal Estruturado FII |
| Notícias | CVM IPE prioritário + RSS (Brazil Journal, InfoMoney, G1) |
| Persistência | SQLite + ORM declarativo (PDFs em filesystem) |
| Testes | pytest (433 testes) |

### Justificativas arquiteturais

- **Next.js + FastAPI em vez de Streamlit**: flexibilidade analítica, melhor UX interativa, separação clara front/back testável. Streamlit travava o Raio-X com cold-start do componente.
- **Groq hospedado em vez de Ollama local**: cold-start de 20-30s do qwen2.5-coder:7b travava o `/xai`. Groq tem free tier sem cartão e LPU ~150ms.
- **LangGraph em vez de AgentExecutor clássico**: agente como máquina de estados explícita; padrão atual da LangChain desde 2024.

---

## 4. Política de fontes — sem mock silencioso

**Princípio:** tudo que pode ser real é real e oficial. Mock só em modo demo opt-in.

- **Fluxo principal = dados reais.** Em modo normal, se uma fonte cai (CVM, BCB, BRAPI, Groq), a API responde **HTTP 503** com payload `{"erro", "fonte_indisponivel", "dica"}` e a UI renderiza banner amarelo `ErroFonte`.
- **Modo demo opt-in** via header `X-Demo-Mode: 1` ou env `DEMO_MODE=1`: aceita fallback para `mock_data.py`, mas marca **`fonte: "mock_demo"`** no response. A UI exibe selo `SeloDemo` em todas as páginas.
- **Sem fallback silencioso.** Nunca substituir dado real por mock sem sinalizar.

---

## 5. Camadas analíticas

| Camada | Arquivo | Pergunta respondida |
|--------|---------|--------------------|
| 1. Scoring estrutural | `core/scoring.py` | "quão sólida e comparável é a oferta?" |
| 2. Detecção de anomalias | `core/anomaly.py` | "esta oferta foge do esperado dadas as features observáveis?" |
| 3. Composição de oportunidade | `core/opportunity.py` | "isto vale atenção?" |
| 4. Contextualização IA | `ml/xai_explainer.py` | "por quê?" |

A camada 4 (XAI) decompõe a taxa de forma aditiva:
- **RF**: Curva DI base + Prêmio Prazo + Prêmio Crédito + Sentiment 30d + Residual emissor
- **RV**: Múltiplo setor + Faixa de preço + Coordenador + Sentiment + Tamanho normalizado

Cada driver expõe `{valor, expressão, fonte_url, data_coleta, amostra, confianca}` no payload — o popover "Ver fonte" da UI lê isso.

---

## 6. Pipeline de prospecto (CVM)

A CVM R160 publica **estrutura** da oferta (emissor, tipo, datas, volume, coordenador) mas **não** os termos econômicos (taxa, indexador, prazo, lastro detalhado). Esses só vêm no PDF do prospecto.

**Pipeline end-to-end vivo:**

```
Discovery       Download        Extração        Validação        Wire
───────────  ─────────────  ────────────────  ──────────────  ─────────────
SRE REST API  Streaming +    PyMuPDF +         Gate de ranges  cvm_to_oferta
fetcher       sha256 dedup   pdfplumber +      + mutex spread/ consome via
3 vias        global + tmp   seletor páginas   %CDI            repo_ext;
resilientes   atômico        regex             ↓               taxa real
                             ↓                 OK / DESCARTADA propaga até
                             Groq 70B +        / QUARENTENA    Screener/Raio-X
                             instructor +      / FALHA         com selo
                             JSON mode                         "✔ prospecto"
                             Pydantic
                             TermosOfertaRF
                             TermosEmissaoFII
```

**Storage**: SQLite + ORM declarativo (`ProspectoPDF` com `sha256 UNIQUE`, `ProspectoExtracao` com `UniqueConstraint(pdf_id, llm_model)` — idempotência por modelo). PDFs em `backend/data/pdfs/<sha>.pdf`.

**CLI**: `scripts/baixar_prospectos.py` e `scripts/extrair_batch.py`. Outputs CSV vão para `backend/data/cobertura/` (gitignored — efêmeros, regeneráveis).

**Cobertura**: ofertas RF com prospecto extraído mostram selo verde `✔ prospecto · pg N` com hover do trecho citado + link público pro PDF. Ausência do selo = caminho heurístico (taxa estimada por tipo + curva DI), com ⓘ amarelo.

---

## 7. Agente conversacional (LLM-driven)

### Arquitetura ReAct

Loop **ReAct LLM-driven** via Groq tool calling: o LLM olha a pergunta + a lista de tools disponíveis e ele mesmo decide se responde direto (perguntas conceituais) ou chama uma/várias tools (perguntas que exigem dado externo).

```
User → LLM decide (com lista de tools no contexto)
        ↓
    chama 0+ tools → LLM responde
        ↑                  ↓
        └── loop ReAct ────┘
```

Por que ReAct e não router por keyword: o router antigo forçava cada pergunta em buckets fixos (compare/rv/screener/macro/general). Qualquer pergunta fora caía em "general". Composições do tipo "qual debênture incentivada está atraente considerando o próximo COPOM?" só pegavam uma tool e ignoravam as outras.

### 4 tools registradas

| Tool | Fonte | Quando o LLM chama |
|---|---|---|
| `screener_tool` | CVM R160 + BCB + CNAE + prospectos | Filtro de ofertas RF por tipo/distribuidor/indexador/prazo |
| `compare_tool` | CVM R160 + BCB | Comparação head-to-head de 2 ofertas RF (8 critérios) |
| `rv_tool` | CVM R160 + cadastro CVM + BRAPI + prospectos | Lookup RV por emissor/ticker/coordenador |
| `macro_tool` | BCB SGS + IBGE + COPOM + Tesouro | Cenário macro + calendário de eventos (30d) |

### Robustez

Llama na Groq às vezes emite tool calls em formato XML caseiro (`<function=NOME>{...}</function>`) ou JSON em prosa em vez do canal `tool_calls` nativo. O loop captura `BadRequestError` com `tool_use_failed`, parseia o `failed_generation` em ambos os formatos e executa a tool manualmente. Coerção de tipos (str → int/bool) é aplicada antes do invoke para corrigir o `"30"` → `30` que o Llama às vezes emite.

### Por que dois modelos

| Caso | Modelo | Por quê |
|---|---|---|
| Síntese textual, sentiment, XAI text | `llama-3.1-8b-instant` | Rápido (~150ms), free tier generoso (500k TPD) |
| Tool calling do agente | `llama-4-scout-17b-16e-instruct` | Llama 4 focado em agentic, respeita canal `tool_calls` nativo |
| Extração estruturada de prospecto | `llama-3.3-70b-versatile` | Melhor cumprimento de schema Pydantic via instructor (JSON mode) |

---

## 8. Endpoints da API

| Método | Rota | Descrição |
|---|---|---|
| `GET` | `/` | Health check |
| `GET` | `/api/v1/market/insights` | Cenário macro (SELIC, IPCA, USD, Ibov) + curva DI + eventos próximos |
| `GET` | `/api/v1/market/screener` | Lista filtrada de ofertas primárias RF |
| `GET` | `/api/v1/offer/{id}` | Oferta canônica |
| `GET` | `/api/v1/offer/{id}/xai` | Waterfall XAI + síntese LLM + histórico 12m |
| `GET` | `/api/v1/offer/{id}/lastro` | Composição do lastro (CRI/CRA) |
| `GET` | `/api/v1/offer/{id}/primario-secundario` | Prêmio em bps |
| `GET` | `/api/v1/market/rv/ofertas` | IPOs, Follow-ons, BDRs em distribuição |
| `GET` | `/api/v1/offer/rv/{id}` | Oferta RV canônica |
| `GET` | `/api/v1/offer/rv/{id}/xai` | Waterfall XAI RV |
| `GET` | `/api/v1/market/emissoes-fii` | Cotas de FII em distribuição |
| `GET` | `/api/v1/emissao-fii/{id}` | Emissão FII canônica |
| `GET` | `/api/v1/compare?a=&b=&tipo=rf\|rv\|fii_emissao` | Head-to-head |
| `GET` | `/api/v1/relatorio` | Relatório analítico consolidado |
| `POST` | `/api/v1/chat` | Co-piloto (loop ReAct LLM-driven) |
| `POST` | `/api/v1/admin/clear-cache` | Reset de caches em RAM |

Docs interativas em `http://localhost:8000/docs` (Swagger UI).

---

## 9. Telas e fluxos

| # | Tela | Status |
|---|---|---|
| 1 | Dashboard Macro | ✅ 100% real (BCB + IBGE + COPOM + Tesouro) |
| 2 | Screener de RF | ✅ CVM real + 🟡 taxa estimada/✔ prospecto |
| 3 | Renda Variável | ✅ CVM real + 🟡 cotação BRAPI |
| 4 | Raio-X RF (XAI) | ✅ motor 100% real, input com selo |
| 5 | Raio-X RV (XAI) | ✅ motor 100% real |
| 6 | Emissões FII | ✅ CVM real + 🟡 taxa adm via proxy calibrada |
| 7 | Comparador multi-tipo | ✅ RF/RV/FII com 5-8 critérios cada |
| 8 | Co-piloto conversacional | ✅ LLM-driven ReAct + 4 tools reais |
| 9 | Relatório PDF analítico | ✅ macro real + síntese Groq real |

---

## 10. Métricas e scoring

### RF (8 critérios)

| # | Critério | Peso |
|---|---|---|
| 1 | TEA (taxa efetiva anual) | 30% |
| 2 | Score de oportunidade | 20% |
| 3 | Rating de crédito | 15% |
| 4 | Qualidade do lastro (CRI/CRA) | 10% |
| 5 | Prêmio primário ↔ secundário | 10% |
| 6 | Janela de reserva (urgência) | 5% |
| 7 | Valor mínimo | 5% |
| 8 | Incentivo fiscal (IR PF) | 5% |

### RV (5 + 2 só em Follow-on)

| # | Critério | Peso |
|---|---|---|
| 1 | Tamanho normalizado por percentil | 10% |
| 2 | Score do coordenador (volume YTD R160) | 20% |
| 3 | Amplitude da faixa de preço | 15% |
| 4 | Lock-up de controladores | 10% |
| 5 | Excess return histórico do setor | 20% |
| 6 | Desconto vs tela (só FO) | 12,5% |
| 7 | Diluição (só FO) | 12,5% |

### FII (5 critérios)

| # | Critério | Peso |
|---|---|---|
| 1 | Tamanho da emissão | 15% |
| 2 | Score da gestora (vol 36m + nº emissões + conclusão) | 25% |
| 3 | Taxa de administração percentilizada | 25% |
| 4 | Prêmio/desconto sobre VP da cota | 20% |
| 5 | Custos totais de distribuição | 15% |

Cada critério expõe `{valor, expressão, fonte_url, data_coleta, amostra, confianca}`. Confiança degrada para `baixa` quando amostra < 10 ou benchmark indisponível.

---

## 11. Política do LLM

**O LLM é usado APENAS para:**
- Interpretação textual de números calculados
- Síntese executiva (parágrafos do relatório)
- Explicações textuais do XAI (legenda dos drivers, não os valores)
- Contextualização macro/notícias
- Copiloto conversacional (decisão de tool calling)
- Score **qualitativo** de sentiment de notícia (-1 a +1)
- Extração estruturada de prospecto (Pydantic schema via instructor)

**O LLM NUNCA pode gerar:**
- Preços, taxas, curvas, spreads, prêmios
- Volumes, market caps, P/L, DY, P/VP
- Qualquer métrica quantitativa que afete decisão de investimento

Todos esses números vêm de `math_engine` sobre dados das fontes reais. O LLM recebe os números prontos e produz a interpretação textual sobre eles. Em extração de prospecto, o LLM extrai o número do PDF mas o validador `core/prospecto_validador.py` rejeita ranges fora do esperado.

---

## 12. Compliance e rastreabilidade

### Disclaimer regulatório (CVM Res. 19/20)

> "Material de caráter exclusivamente informativo, elaborado para fins ilustrativos. Não constitui recomendação de investimento, análise de valor mobiliário (CVM Res. 20) ou consultoria (CVM Res. 19). Investimentos em ofertas primárias envolvem riscos de crédito, liquidez e prazo. Consulte sempre o prospecto da oferta e seu assessor de investimentos."

- Modal de aceite no primeiro acesso, cookie de 1 ano + localStorage
- Rodapé fixo em todas as páginas (`.no-print`)
- Disclaimer dedicado em PDFs exportados (`.print-disclaimer`)

### "Ver fonte" em cada número

Popover reutilizável (`src/components/VerFonte.tsx`) plugado em:
- Dashboard KPIs (SELIC/IPCA/USD/Ibov)
- Raio-X RF e RV (taxa final + cada driver XAI)
- Compare (cada CriterioScore da tabela)
- Relatório (indicadores macro)

Mostra: URL da fonte primária, data de coleta, amostra, confiança. Catálogo central em `src/lib/fontes.ts` (BCB SGS, CVM R160, CVM IPE, ANBIMA secundário, BRAPI, IBGE/COPOM, Prospecto).

---

## 13. Limitações declaradas

| Limitação | Mitigação |
|---|---|
| Dependência de APIs públicas (CVM, BACEN, ANBIMA, BRAPI, Groq) | 503 com banner `ErroFonte` em vez de fallback silencioso |
| Cobertura parcial de RV (~33 ofertas R160) | Sem book-building privado; declarado na UI |
| Ausência de dados institucionais privados | Sem Bloomberg, Refinitiv, B3 full |
| `anomaly.py` usa regras estatísticas + thresholds, não ML supervisionado | Amostra brasileira (IPO N<20/ano) inviabiliza ML; declarado |
| Cotação FII no paywall BRAPI desde ~22/05/2026 | UI trata `cotacao_atual: null` como opcional; VP da cota vem do Informe Mensal CVM |
| R160 não publica taxa/indexador/prazo de RF | Pipeline de prospecto extrai os termos; ausente → caminho heurístico com selo `taxa_estimada` |
| Taxa adm de FII via proxy (`Taxa_Adm_Pagar/PL × 12`) | Calibrada empiricamente (p50=0,60% bate com mercado); banner explicativo na UI |
| Colinearidade entre critérios (tamanho ↔ score coordenador) | Sem PCA na v0; declarado, plano v1 com N≥50 |
| Amostra pequena em métricas RV | Cada métrica derivada expõe `amostra` e `confianca`; anomalias em `confianca: baixa` marcadas "indicativa, não acionável" |

---

## 14. Estrutura do projeto

```
case/
├── README.md                          # Introdução + autoria + setup
├── APRESENTACAO.md                    # Apresentação do projeto
├── docs/
│   ├── SOLUCAO_TECNICA.md             # Este documento
│   └── ROADMAP.md                     # Passos futuros (pós-entrega)
│
├── app/                               # Next.js App Router
│   ├── page.tsx                       # Dashboard Macro
│   ├── screener/                      # Screener RF
│   ├── raio-x/                        # Raio-X RF + variante RV (switch ?tipo)
│   ├── compare/                       # Compare multi-tipo
│   ├── renda-variavel/                # Listagem RV
│   ├── fiis/emissoes/                 # Listagem emissões FII
│   ├── relatorio/                     # Relatório PDF-ready
│   └── copiloto/                      # Chat com agente
│
├── src/
│   ├── components/                    # ErroFonte, VerFonte, SeloConfianca, etc.
│   ├── data/mockData.ts               # Fixture explícita (modo demo opt-in)
│   └── lib/                           # api.ts, fontes.ts, disclaimer.ts, demoMode.ts
│
├── backend/
│   ├── api/main.py                    # FastAPI app
│   ├── core/                          # scoring, anomaly, opportunity, math_engine
│   ├── ml/                            # llm_client (Groq wrapper), xai_explainer, sentiment
│   ├── agents/                        # graph.py (ReAct) + tools/
│   ├── ingestion/                     # connectors/ + macro/ + news/
│   ├── data/
│   │   ├── case.db                    # SQLite (pipeline de prospecto)
│   │   ├── pdfs/                      # PDFs extraídos (gitignored)
│   │   └── cobertura/                 # CSVs de batch (gitignored)
│   └── tests/                         # 433 testes pytest
│
└── scripts/                           # baixar_prospectos.py, extrair_batch.py
```

---

**Autor:** [Antônio Augusto Tavares Ribeiro André](https://www.linkedin.com/in/antonio-andr%C3%A9/)
