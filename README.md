# Agente Inteligente de Ofertas Primárias

> **Parceiro:** Banco BTG Pactual
> **Especificação oficial:** [`_docs/TAPI - BTG.pdf`](_docs/TAPI%20-%20BTG.pdf)
> **Kickoff:** 08/05/2026 · **Entrega final:** 28/05/2026

Sistema multi-camada que coleta, normaliza e contextualiza **ofertas primárias** — RF privada (Debêntures, CRI, CRA, FIDC, NC, LF), RV primária (IPO, Follow-on, BDR) e emissões primárias de FII — gerando análises explicáveis (XAI), detecção de anomalias e respostas em linguagem natural via agente LangGraph.

---

## Recorte do Projeto

O recorte é deliberadamente focado em **ofertas primárias** para aderência estrita ao escopo do TAPI BTG×XP:

- **Renda Fixa primária** — Debênture (incl. incentivada Lei 12.431), CRI, CRA, LF, NC. Fonte regulatória: **CVM Resolução 160**.
- **Renda Variável primária** — IPO, Follow-on, BDR. Estrutura via R160; cotação via BRAPI como benchmark.
- **Emissões primárias de FII** — cotas de FII e FIAGRO-FII (Anexo C do R160), enriquecidas pelo **Informe Mensal Estruturado de FII** da CVM.
- **Ativos listados estão fora do escopo** — não há vitrine/screener amplo de ações ou FIIs em mercado secundário. Dados de listado entram apenas como **benchmark/contexto** (Ibov no termômetro, cotação de empresa em follow-on, comparação com VP atual em emissão FII).

A racional: o TAPI cobre o ciclo de **decisão de assessor sobre oferta em distribuição**, não análise de carteira em mercado secundário.

---

## Sumário

- [Recorte do Projeto](#recorte-do-projeto)
- [Visão geral](#visão-geral)
- [Arquitetura](#arquitetura)
- [Stack](#stack)
- [Política de fontes — sem mock silencioso](#política-de-fontes--sem-mock-silencioso)
- [Pré-requisitos](#pré-requisitos)
- [Setup local](#setup-local)
- [Endpoints da API](#endpoints-da-api)
- [Estrutura do projeto](#estrutura-do-projeto)
- [Testes](#testes)
- [Limitações declaradas](#limitações-declaradas)
- [Documentação técnica](#documentação-técnica)
- [Roadmap](#roadmap)

---

## Visão geral

A solução vai além de um comparador: é um **motor auditável de detecção contextual de desvios de precificação em ofertas primárias** — combinando scoring estrutural + camada de detecção de anomalias + contextualização IA.

### Os 6 diferenciais

| # | Diferencial | O que entrega |
|---|---|---|
| 1 | **Lastro Decoder** | Para CRI/CRA, decompõe lastro: devedor real, concentração, setor, score de qualidade. |
| 2 | **Primário ↔ Secundário** | Calcula prêmio/ágio em bps entre a oferta primária e papéis comparáveis no secundário ANBIMA. |
| 3 | **Janela de Reserva Inteligente** | `urgency_score` combinando dias até fechamento + qualidade da oferta. |
| 4 | **Macro-XAI Waterfall** | Decomposição explicável: RF (Curva DI base + Prêmio Prazo + Prêmio Crédito + Sentiment + Residual), RV (Múltiplo setor + Faixa de preço + Coordenador + Sentiment + Tamanho). |
| 5 | **Co-piloto RAG** | Agente com tools que cita notícias do emissor com data/fonte/link (CVM IPE + RSS). |
| 6 | **Macro Calendar Awareness** | Alerta quando ofertas fecham próximas a COPOM, IPCA, leilão Tesouro. |

### Camadas analíticas (refactor D13/D13.5/D14.5)

| Camada | Arquivo | Pergunta respondida |
|--------|---------|--------------------|
| 1. Scoring estrutural | `core/scoring.py` | "quão sólida e comparável é a oferta?" |
| 2. Detecção de anomalias | `core/anomaly.py` | "esta oferta foge do esperado dadas as features observáveis?" |
| 3. Composição de oportunidade | `core/opportunity.py` | "isto vale atenção do assessor?" |
| 4. Contextualização IA | `ml/xai_explainer.py` | "por quê?" |

### Status atual (D20 — 19/05/2026)

- ✅ 7 telas Next.js navegáveis (Dashboard, Screener, Raio-X RF, Raio-X RV, Compare, Renda Variável, Emissões FII, Co-piloto, Relatório)
- ✅ Pipeline CVM R160 ao vivo cobrindo RF + RV + FII
- ✅ Informe Mensal Estruturado de FII (proxy de taxa de adm calibrada empiricamente)
- ✅ XAI explainer RF + RV + waterfall completo com selo de confiança por driver
- ✅ Camada de anomalia + composição de oportunidade
- ✅ "Ver fonte" em cada número exibido (popover com URL primária + data + amostra + confiança)
- ✅ Disclaimer regulatório fixo (CVM Res. 19/20) + modal de aceite
- ✅ Relatório analítico PDF-ready via `window.print()` + CSS `@media print`
- ✅ Loading skeletons + empty states com CTA
- ✅ 276 testes pytest verdes

---

## Política de fontes — sem mock silencioso

**Princípio:** tudo que pode ser real é real e oficial. Mock só em modo demo opt-in.

- **Fluxo principal = dados reais.** Em modo normal, se uma fonte cai (CVM, BCB, BRAPI, Groq), a API responde **HTTP 503** com payload `{"erro", "fonte_indisponivel", "dica"}` e a UI renderiza banner amarelo `ErroFonte`.
- **Modo demo opt-in** via header `X-Demo-Mode: 1` ou env `DEMO_MODE=1`: aceita fallback para `mock_data.py`, mas marca **`fonte: "mock_demo"`** no response. A UI exibe selo `SeloDemo` em todas as páginas.
- **Sem fallback silencioso.** Nunca substituir dado real por mock sem sinalizar.

---

## Arquitetura

```
┌────────────────────────────────────────────────────────────────┐
│ Camada 5 — Apresentação (Next.js 16 + React 19 + TypeScript)   │
│   Dashboard │ Screener │ Raio-X │ Compare │ RV │ FII │ Copilot │
└─────────────────────────┬──────────────────────────────────────┘
                          │ HTTPS REST
┌─────────────────────────▼──────────────────────────────────────┐
│ Camada 4 — API + Agentes (FastAPI + LangGraph)                 │
│   Router → tools → Synthesizer (Groq Llama 3.1 8B / fallback)  │
└─────────────────────────┬──────────────────────────────────────┘
                          │
┌─────────────────────────▼──────────────────────────────────────┐
│ Camada 3 — Domínio (backend/core/)                             │
│   scoring · anomaly · opportunity · math_engine · ML/XAI       │
│   cvm_to_oferta · cvm_to_emissao_fii                           │
└─────────────────────────┬──────────────────────────────────────┘
                          │
┌─────────────────────────▼──────────────────────────────────────┐
│ Camada 1 — Ingestão (backend/ingestion/)                       │
│   ✅ CVM R160 · ✅ CVM IPE · ✅ Informe Mensal FII             │
│   ✅ BCB SGS · ✅ ANBIMA secundário · ✅ Tesouro · ✅ BRAPI    │
│   ✅ COPOM · ✅ IBGE IPCA · ✅ RSS notícias                    │
└────────────────────────────────────────────────────────────────┘
```

---

## Stack

| Camada | Tecnologia |
|---|---|
| Frontend | **Next.js 16** (App Router), **React 19**, TypeScript, **Recharts**, lucide-react, CSS variables |
| Backend | **Python 3.11+**, **FastAPI**, Pydantic v2 |
| Agente | **LangChain 1.x**, **LangGraph 1.x** (StateGraph) |
| LLM | **Groq API** (`llama-3.1-8b-instant`, LPU ~150ms, free tier sem cartão, API OpenAI-compatible) |
| Macro | **BCB SGS** (gratuita, sem auth), **IBGE v3/calendario**, **BCB COPOM API** |
| Ofertas | **CVM R160** (dados abertos), **Informe Mensal Estruturado de FII** |
| Notícias | **CVM IPE** + RSS (Brazil Journal, InfoMoney, G1) |
| Testes | pytest |

### Por que Groq e não Ollama

Até 15/05 usamos **Ollama local** (`qwen2.5-coder:7b`) por privacidade/custo zero, mas o cold-start de 20-30s travava a UX do Raio-X. Migramos para **Groq hospedado** — free tier sem cartão, latência ~150ms via LPU, API OpenAI-compatible. Trade-off consciente.

---

## Pré-requisitos

- **Python 3.11+** (validado em 3.14)
- **Node.js 20+** e **npm**
- **Groq API key** (gratuita em https://console.groq.com/keys)

---

## Setup local

```powershell
git clone <url-do-repo> case
cd case
npm run setup    # cria venv, instala Python + Node deps, copia .env templates
```

### Configurar Groq

Edite `backend/.env` (criado pelo setup) e preencha:

```bash
GROQ_API_KEY=gsk_...                  # obter em https://console.groq.com/keys
GROQ_MODEL=llama-3.1-8b-instant        # default; alternativa: llama-3.3-70b-versatile
DEMO_MODE=0                            # 1 para habilitar fallback de mock opt-in
```

### Subir

```powershell
npm run dev      # backend (FastAPI :8000) + frontend (Next.js :3000) juntos
```

Abra `http://localhost:3000`. O badge do Dashboard mostra **● BCB AO VIVO** (dados reais) ou **○ MOCK LOCAL** quando em modo demo.

---

## Comandos npm

| Comando | O que faz |
|---|---|
| `npm run setup` | Setup one-shot: cria venv, instala `requirements.txt`, roda `npm install`, copia `.env.example` → `.env`. Idempotente. |
| `npm run dev` | Sobe backend + frontend em paralelo. Ctrl+C para tudo. |
| `npm run dev:frontend` | Só Next.js (:3000). |
| `npm run dev:backend` | Só FastAPI com reload (:8000). |
| `npm run test` | Roda os 276 testes pytest do backend. |
| `npm run build` | Build de produção do Next.js. |
| `npm run lint` | ESLint no frontend. |

---

## Endpoints da API

A API atual **não segrega por tipo** (rf/rv/fii) na rota — usa parâmetros e endpoints específicos onde necessário.

### Macro & contexto

| Método | Rota | Descrição |
|---|---|---|
| `GET` | `/` | Health check |
| `GET` | `/api/v1/market/insights` | Cenário macro (SELIC, IPCA, USD, Ibov) + curva DI + eventos próximos (COPOM, IPCA, leilões Tesouro) |

### RF — Ofertas primárias

| Método | Rota | Descrição |
|---|---|---|
| `GET` | `/api/v1/market/screener` | Lista filtrada de ofertas primárias RF (CVM R160 ao vivo) |
| `GET` | `/api/v1/offer/{id}` | Oferta canônica |
| `GET` | `/api/v1/offer/{id}/xai` | Waterfall XAI + síntese LLM + histórico 12m |
| `GET` | `/api/v1/offer/{id}/lastro` | Diferencial 1 — apenas CRI/CRA |
| `GET` | `/api/v1/offer/{id}/primario-secundario` | Diferencial 2 — prêmio em bps |
| `GET` | `/api/v1/market/cvm/ofertas` | Slice cru do R160 (debug/transparência) |

### RV — Ofertas primárias

| Método | Rota | Descrição |
|---|---|---|
| `GET` | `/api/v1/market/rv/ofertas` | IPOs, Follow-ons, BDRs em distribuição (R160) |
| `GET` | `/api/v1/offer/rv/{id}` | Oferta RV canônica |
| `GET` | `/api/v1/offer/rv/{id}/xai` | Waterfall XAI RV (atratividade 0-100 pts) |

### FII — Emissões primárias

| Método | Rota | Descrição |
|---|---|---|
| `GET` | `/api/v1/market/emissoes-fii` | Cotas de FII em distribuição (R160 Anexo C + Informe Mensal) |
| `GET` | `/api/v1/emissao-fii/{id}` | Emissão FII canônica |

### Comparação multi-tipo

| Método | Rota | Descrição |
|---|---|---|
| `GET` | `/api/v1/compare?a=&b=&tipo=rf\|rv\|fii_emissao` | Comparação head-to-head com 5-8 critérios por tipo |

### Relatório & Co-piloto

| Método | Rota | Descrição |
|---|---|---|
| `GET` | `/api/v1/report` | Relatório analítico (resumo + macro + top ofertas + anomalias + síntese) |
| `POST` | `/api/v1/chat` | Co-piloto via LangGraph |

Documentação interativa completa em `http://localhost:8000/docs` (Swagger UI).

---

## Estrutura do projeto

```
case/
├── _docs/                          # documentação técnica e do parceiro
│   ├── TAPI - BTG.pdf              # especificação oficial
│   ├── tarefas_ate_28_05.md        # backlog vivo do TAPI
│   ├── manual_metricas_ofertas_primarias.md
│   ├── parecer_assessor_senior.md
│   └── …
│
├── app/                            # Next.js App Router
│   ├── page.tsx                    # Dashboard Macro
│   ├── screener/page.tsx           # Screener RF
│   ├── raio-x/page.tsx             # Raio-X RF + variante RV (switch ?tipo)
│   ├── compare/page.tsx            # Compare multi-tipo
│   ├── renda-variavel/page.tsx     # Listagem RV
│   ├── fiis/emissoes/page.tsx      # Listagem emissões FII
│   ├── relatorio/page.tsx          # Relatório PDF-ready
│   └── copiloto/page.tsx           # Chat com agente
│
├── src/
│   ├── components/                 # UI compartilhada (ErroFonte, VerFonte, SeloConfianca, …)
│   ├── data/mockData.ts            # mock TS (espelho do backend, fixture explícita)
│   └── lib/                        # api.ts, fontes.ts, disclaimer.ts, demoMode.ts
│
├── backend/
│   ├── api/main.py                 # FastAPI app
│   ├── api/demo_mode.py            # header X-Demo-Mode + env DEMO_MODE
│   ├── core/
│   │   ├── models.py               # schemas Pydantic
│   │   ├── math_engine.py          # TEA, DU/DC, vértices DI, urgência
│   │   ├── scoring.py              # camada 1 (D13)
│   │   ├── anomaly.py              # camada 2 (D13.5)
│   │   ├── opportunity.py          # camada 3 (D14.5)
│   │   ├── distribuicoes.py        # funções estatísticas puras
│   │   ├── cvm_to_oferta.py        # mapper R160 → Oferta (D19)
│   │   ├── cvm_to_emissao_fii.py   # mapper R160 → EmissaoFII (D20)
│   │   ├── comparator.py           # comparador legado RF (preservado)
│   │   ├── relatorio.py            # gerador do PDF analítico
│   │   └── mock_data.py            # fixtures explícitas (demo opt-in)
│   ├── ml/
│   │   ├── llm_client.py           # wrapper Groq (singleton lru_cache)
│   │   ├── sentiment_analyzer.py   # score qualitativo + agregação 30d
│   │   └── xai_explainer.py        # explain_oferta_rf + explain_oferta_rv
│   ├── agents/
│   │   ├── graph.py                # StateGraph LangGraph
│   │   └── tools/                  # screener_tool, compare_tool, …
│   ├── ingestion/
│   │   ├── connectors/
│   │   │   ├── cvm.py              # R160 RF + RV + FII
│   │   │   ├── cvm_fii.py          # Informe Mensal Estruturado
│   │   │   └── secundario.py       # ANBIMA debêntures
│   │   ├── macro/
│   │   │   ├── bcb.py              # SGS + Focus
│   │   │   ├── brapi.py            # benchmark/cotação (não regulatório)
│   │   │   ├── calendar.py         # COPOM + IPCA + Tesouro
│   │   │   └── tesouro.py
│   │   └── news/
│   │       ├── collector.py        # RSS + dedupe SequenceMatcher
│   │       └── ipe.py              # CVM IPE
│   ├── tests/                      # 276 testes pytest
│   └── requirements.txt
│
├── scripts/                        # automação cross-platform
└── package.json
```

---

## Testes

```powershell
npm run test
# ou diretamente:
.\.venv\Scripts\python.exe -m pytest backend/tests/ -v
```

**276 testes** cobrindo: `math_engine` (TEA, DU/DC, vértices DI), `scoring` (3 variantes), `anomaly` (3 detectores estatísticos), `opportunity` (composição), `xai_explainer` (RF + RV), `cvm_to_oferta` (heurística por tipo + estimador de taxa), `cvm_to_emissao_fii` (mapper + agregação de gestoras), `sentiment_enricher`, `llm_client`, `bcb_ipca`, `calendar`, `news/ipe`.

### Type-check do frontend

```powershell
npx tsc --noEmit
```

---

## Limitações declaradas

O projeto reconhece e documenta explicitamente:

- **Dependência de APIs públicas** (CVM, BACEN, ANBIMA pública, BRAPI free tier, Groq). Falhas externas afetam o sistema — banner `ErroFonte` em vez de fallback silencioso.
- **Cobertura parcial de RV** — apenas ofertas primárias formalmente em distribuição na CVM R160. Sem cobertura de book-building privado.
- **Ausência de dados institucionais privados** — sem feeds proprietários da Bloomberg, Refinitiv, etc.
- **Limitação de profundidade histórica** — notícias e cotações têm janela limitada pelo cache e pela política dos feeds.
- **Simplificações de modelagem** — scoring é multi-critério ponderado simples; XAI é explicativo, não preditivo SHAP completo; `anomaly.py` usa regras estatísticas simples + thresholds, não ML supervisionado.
- **Ausência de integração oficial full-stack da B3** — usa BRAPI como proxy; integração institucional fica para v1.
- **BRAPI tier free: 250 req/dia** — sustentável apenas com cache TTL (5 min). Em modo demo intensivo, pode atingir o limite.
- **Amostra pequena nas métricas derivadas** — IPO/FO brasileiro tem volume baixo (poucas dezenas/ano). Z-scores, percentis e excess returns calculados sobre N<20 carregam ruído estatístico. **Mitigação:** cada métrica derivada expõe `amostra` e `confianca` no payload; anomalias em critérios `confianca: baixa` são marcadas "indicativa, não acionável" no `opportunity.py`.
- **CVM R160 não publica `taxa`, `indexador`, `prazo`, `rating`** — esses só vêm firmes no prospecto/bookbuilding. No v0, indexador é inferido por regex no nome do papel (~70% cobertura) e taxa é estimada por (indexador + tipo + rating-padrão-do-setor) usando a curva DI real (BCB) + tabela de prêmio crédito. Selo `taxa_estimada=true` propagado até a UI (badge "● CVM R160 REAL" no Screener + degradação de confiança no Raio-X).
- **Taxa de administração de FII** — campo `Percentual_Despesas_Taxa_Administracao` do Informe Mensal é uma proxy implausível (p50 = 0,005%a.a.); usamos `(Taxa_Administracao_Pagar/PL × 12)` como proxy calibrada empiricamente (p50 = 0,60%, p90 = 3,83%, alinhado com faixa típica de FII brasileiro). Documentado no banner da tela `/fiis/emissoes`.

---

## Documentação técnica

| Arquivo | Conteúdo |
|---|---|
| [`_docs/TAPI - BTG.pdf`](_docs/TAPI%20-%20BTG.pdf) | Especificação oficial do parceiro |
| [`_docs/tarefas_ate_28_05.md`](_docs/tarefas_ate_28_05.md) | Backlog vivo D1 → D22 (cronograma TAPI) |
| [`_docs/manual_metricas_ofertas_primarias.md`](_docs/manual_metricas_ofertas_primarias.md) | Definição matemática rigorosa de cada métrica + exemplo numérico + fonte |
| [`_docs/parecer_assessor_senior.md`](_docs/parecer_assessor_senior.md) | Parecer do assessor sênior + nota de resposta (incorporações em 10/05) |
| [`_docs/implementation_plan.md.resolved`](_docs/implementation_plan.md.resolved) | Plano técnico, fases v0/v1/v2, dependências |
| [`_docs/architecture_workflow.md.resolved`](_docs/architecture_workflow.md.resolved) | Camadas, fluxos operacionais, decisões arquiteturais |
| [`_docs/frontend_design.md.resolved`](_docs/frontend_design.md.resolved) | Estrutura das telas, mapeamento dos diferenciais |
| [`_docs/radar_decisoes_mercado_spec.md`](_docs/radar_decisoes_mercado_spec.md) | Design system, wireframes, schema canônico |
| [`_docs/perguntas_kickoff_btg.md`](_docs/perguntas_kickoff_btg.md) | Perguntas de alinhamento para o kickoff de 08/05 |
| [`_docs/demo.md`](_docs/demo.md) | Roteiro de demo do TAPI |

---

## Roadmap

### v0 — Entrega TAPI (28/05/2026) — **em fechamento**
Foco TAPI: ofertas primárias RF + RV + emissões FII com fontes regulatórias reais (CVM, BCB, ANBIMA, IBGE). 276 testes verdes, "Ver fonte" em cada número, disclaimer regulatório fixo, PDF analítico, 3 camadas de detecção contextual.

### v1 — Pós-entrega
- **Pipeline de prospecto PDF** — download CVM → OCR → LLM com `Pydantic.with_structured_output`. Destrava `taxa real`, `lastro detalhado`, `valuation (P/L, EV/EBITDA)`, `DY projetado` pós-emissão FII.
- **Scraping das vitrines** (BTG, XP, Genial) com Playwright + parser dedicado por site.
- **Conectores de securitizadoras** (OPEA, Habitasec, Vert) para lastro detalhado de CRI/CRA.
- **Integração com agências de rating** (S&P, Moody's, Fitch, Liberum, Austin) para histórico do emissor.
- **CVM ITR/DFP** para fundamentos em RV.
- **B3 oficial** para cotação institucional (substituir BRAPI).
- **DY 12m histórico** de FII via Informe Mensal acumulado 2025+2026.
- **Sentiment analyzer com modelo treinado** (não só LLM genérico via Groq).
- **Vitrine de listados** (`/fiis`, screener amplo de ações) — se o escopo do produto for expandido pós-TAPI.

---

## Licença

Caso de estudo desenvolvido para o **Banco BTG Pactual**. Direitos sobre o código a serem definidos no kickoff (ver [`perguntas_kickoff_btg.md`](_docs/perguntas_kickoff_btg.md), seção 10).
