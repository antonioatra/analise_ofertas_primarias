# Agente Inteligente de Ofertas Primárias

> **Parceiro:** Banco BTG Pactual
> **Especificação oficial:** [`_docs/TAPI - BTG.pdf`](_docs/TAPI%20-%20BTG.pdf)
> **Kickoff:** 08/05/2026 · **Entrega final:** 28/05/2026

Sistema multi-camada que coleta, normaliza e contextualiza **ofertas primárias** de renda fixa (Debêntures, CRIs, CRAs, CDBs, LCIs, LCAs, LFs) entre BTG, XP e benchmarks (Itaú, Bradesco, Inter), gerando análises explicáveis (XAI) e respostas em linguagem natural via agente LangGraph.

---

## Sumário

- [Visão geral](#visão-geral)
- [Arquitetura](#arquitetura)
- [Stack](#stack)
- [Pré-requisitos](#pré-requisitos)
- [Setup local](#setup-local)
- [Como rodar](#como-rodar)
- [Endpoints da API](#endpoints-da-api)
- [Estrutura do projeto](#estrutura-do-projeto)
- [Testes](#testes)
- [Documentação técnica](#documentação-técnica)
- [Roadmap](#roadmap)

---

## Visão geral

A solução vai além de um comparador: é um **agente** que analisa ofertas primárias e contextualiza cada decisão com fatores macroeconômicos, notícias do emissor e drivers explicáveis.

### Os 7 diferenciais

| # | Diferencial | O que entrega |
|---|---|---|
| 1 | **Lastro Decoder** | Para CRI/CRA, decompõe lastro: devedor real, concentração, setor, score de qualidade. |
| 2 | **Primário ↔ Secundário** | Calcula prêmio/ágio em bps entre a oferta primária e papéis comparáveis no secundário (B3/CETIP). |
| 3 | **Janela de Reserva Inteligente** | `urgency_score` combinando dias até fechamento + qualidade da oferta. |
| 4 | **Macro-XAI Waterfall** | Decomposição explicável da taxa em fatores (Curva DI base + Spread + Prêmio Prazo + Setor + Macro). |
| 5 | **Co-piloto RAG** | Agente com tools que cita notícias do emissor com data/fonte/link. |
| 6 | **Macro Calendar Awareness** | Alerta quando ofertas fecham próximas a COPOM, IPCA, leilão Tesouro. |
| 7 | **Comparador Head-to-Head** | A vs B em 8 critérios ponderados, vencedor por critério com explicação curta, score 0–100, síntese natural e recomendação por perfil (conservador/arrojado). |

### Escopo

- **Incluído:** Debêntures (incl. incentivadas Lei 12.431), CRI, CRA, CDB, LCI, LCA, LF — em distribuição primária.
- **Foco institucional:** BTG vs XP (principal); Itaú, Bradesco, Inter (benchmark).
- **Excluído:** Crédito ao consumidor, FIIs, IPOs, follow-ons (declarados como evolução futura).

### Status atual (v0)

- ✅ 4 telas Next.js navegáveis (Dashboard, Screener, Raio-X, Co-piloto)
- ✅ 8 endpoints FastAPI
- ✅ 1 conector real ponta-a-ponta (BCB SGS — SELIC, IPCA, CDI ao vivo)
- ✅ LangGraph com router → screener_tool → synthesizer
- ✅ 43 testes unitários do motor financeiro (`math_engine`)
- ✅ Schema Pydantic ↔ TypeScript espelhados
- 🟡 v1 (até 20/05): conectores CVM/ANBIMA, RAG de notícias, SHAP real
- 🟡 v2 (até 28/05): polish + demo + deck

---

## Arquitetura

```
┌────────────────────────────────────────────────────────────────┐
│ Camada 5 — Apresentação (Next.js 16 + React 19 + TypeScript)   │
│   Dashboard │ Screener │ Raio-X (XAI) │ Co-piloto              │
└─────────────────────────┬──────────────────────────────────────┘
                          │ HTTPS REST (+ SSE em v2)
┌─────────────────────────▼──────────────────────────────────────┐
│ Camada 4 — API + Inteligência (FastAPI + LangGraph)            │
│   Router → (Screener|Macro) → Synthesizer (Ollama / fallback)  │
└─────────────────────────┬──────────────────────────────────────┘
                          │
┌─────────────────────────▼──────────────────────────────────────┐
│ Camada 3 — Domínio (backend/core/)                             │
│   models · math_engine · normalizer · lastro_decoder · ML/XAI  │
└─────────────────────────┬──────────────────────────────────────┘
                          │
┌─────────────────────────▼──────────────────────────────────────┐
│ Camada 2 — Persistência (Postgres + pgvector — v1)             │
└─────────────────────────┬──────────────────────────────────────┘
                          │
┌─────────────────────────▼──────────────────────────────────────┐
│ Camada 1 — Ingestão (backend/ingestion/)                       │
│   ✅ BCB SGS · 🟡 CVM · 🟡 ANBIMA · 🟡 BTG/XP scraping · 🟡 News│
└────────────────────────────────────────────────────────────────┘
```

---

## Stack

| Camada | Tecnologia |
|---|---|
| Frontend | **Next.js 16** (App Router), **React 19**, TypeScript, **Recharts**, lucide-react, CSS variables |
| Backend | **Python 3.11+**, **FastAPI**, Pydantic v2 |
| Agente | **LangChain 1.x**, **LangGraph 1.x** (StateGraph) |
| LLM | **Ollama** local (Qwen 2.5 Coder / Llama 3) — fallback OpenAI/Anthropic via env |
| Macro | **BCB SGS API** (gratuita, sem auth) |
| Banco | PostgreSQL + pgvector (a partir de v1) |
| Testes | pytest |

---

## Pré-requisitos

- **Python 3.11+** (validado em 3.14)
- **Node.js 20+** e **npm**
- (Opcional) **[Ollama](https://ollama.com)** para respostas naturais do co-piloto

> Sem Ollama, o co-piloto degrada graciosamente para um modo determinístico que mostra a saída das ferramentas — a UI nunca quebra.

---

## Quick start (3 comandos)

```powershell
git clone <url-do-repo> case
cd case
npm run setup    # cria venv, instala Python + Node deps, copia .env templates
npm run dev      # sobe backend + frontend juntos
```

Abra `http://localhost:3000`. Pronto.

---

## Comandos npm disponíveis

| Comando | O que faz |
|---|---|
| `npm run setup` | Setup one-shot: cria venv, instala `requirements.txt`, roda `npm install`, copia `.env.example` → `.env`. **Idempotente** (pula etapas já feitas). |
| `npm run dev` | Sobe backend (FastAPI :8000) + frontend (Next.js :3000) em paralelo, com logs prefixados (`[backend]` cyan, `[frontend]` verde). Ctrl+C para tudo. |
| `npm run dev:frontend` | Só Next.js (porta 3000). |
| `npm run dev:backend` | Só FastAPI com reload (porta 8000). |
| `npm run test` | Roda os 43 testes pytest do `math_engine`. |
| `npm run build` | Build de produção do Next.js. |
| `npm run lint` | ESLint no frontend. |

Todos os scripts são cross-platform (Windows / macOS / Linux) — usam `scripts/setup.mjs` e `scripts/dev.mjs` em Node puro, sem dependência externa.

---

## Ollama (opcional, recomendado)

Para o co-piloto retornar respostas naturais (em vez do fallback determinístico):

```powershell
ollama pull qwen2.5-coder:7b      # modelo do agente
ollama pull nomic-embed-text       # embeddings p/ RAG (v1)
ollama serve                       # mantenha rodando em outra aba
```

---

## Validar que tudo subiu

```powershell
# Health check do backend
curl http://localhost:8000/

# Insights macro (SELIC/IPCA reais do BCB SGS)
curl http://localhost:8000/api/v1/market/insights

# Co-piloto via LangGraph
curl -X POST http://localhost:8000/api/v1/chat `
     -H "Content-Type: application/json" `
     -d '{"message":"Quais debêntures incentivadas BTG estão quentes?"}'
```

Abra `http://localhost:3000`. O badge no topo do Dashboard mostra **● BCB AO VIVO** (dados reais) ou **○ MOCK LOCAL** (API offline).

---

## Endpoints da API

| Método | Rota | Descrição |
|---|---|---|
| `GET` | `/` | Health check |
| `GET` | `/api/v1/market/insights` | Cenário macro (SELIC, IPCA, CDI), curva DI, eventos próximos |
| `GET` | `/api/v1/market/screener` | Lista filtrada de ofertas primárias |
| `GET` | `/api/v1/offer/{id}` | Oferta canônica |
| `GET` | `/api/v1/offer/{id}/xai` | Waterfall XAI + síntese LLM + histórico 12m |
| `GET` | `/api/v1/offer/{id}/lastro` | Diferencial 1 — apenas CRI/CRA |
| `GET` | `/api/v1/offer/{id}/primario-secundario` | Diferencial 2 — prêmio em bps |
| `GET` | `/api/v1/compare?id_a=X&id_b=Y` | Diferencial 7 — comparador head-to-head |
| `POST` | `/api/v1/chat` | Co-piloto via LangGraph (router → screener \| macro \| compare → synthesizer) |

### Filtros do screener

```
GET /api/v1/market/screener
  ?tipo=Debênture Incentivada
  &tipo=CRI
  &distribuidor=BTG
  &distribuidor=XP
  &indexador=IPCA+
  &prazo_min_meses=12
  &prazo_max_meses=84
  &apenas_janela_aberta=true
  &limit=50
```

Documentação interativa completa em `http://localhost:8000/docs` (Swagger UI gerado pelo FastAPI).

---

## Estrutura do projeto

```
case/
├── _docs/                      # documentação técnica e do parceiro
│   ├── TAPI - BTG.pdf          # especificação oficial
│   ├── implementation_plan.md.resolved
│   ├── architecture_workflow.md.resolved
│   ├── frontend_design.md.resolved
│   ├── radar_decisoes_mercado_spec.md
│   └── perguntas_kickoff_btg.md
│
├── app/                        # Next.js App Router
│   ├── page.tsx                # Dashboard Macro
│   ├── screener/page.tsx       # Screener de Ofertas Primárias
│   ├── raio-x/page.tsx         # Raio-X (XAI)
│   └── copiloto/page.tsx       # Chat com agente
│
├── src/
│   ├── components/             # UI compartilhada
│   ├── data/mockData.ts        # mock TS (espelho do backend)
│   └── lib/api.ts              # cliente tipado da API
│
├── backend/
│   ├── api/main.py             # FastAPI app
│   ├── core/
│   │   ├── models.py           # schemas Pydantic
│   │   ├── math_engine.py      # TEA, DU/DC, vértices DI, urgência
│   │   ├── mock_data.py        # espelho Python do mockData.ts
│   │   └── normalizer.py       # (placeholder v1)
│   ├── agents/
│   │   ├── state.py            # AgentState tipado
│   │   ├── graph.py            # StateGraph LangGraph
│   │   └── tools/
│   │       └── screener_tool.py
│   ├── ingestion/
│   │   ├── connectors/         # CVM, ANBIMA, BTG, XP (v1)
│   │   ├── macro/
│   │   │   └── bcb.py          # ✅ BCB SGS connector real
│   │   └── news/               # (placeholder v1)
│   ├── ml/                     # opportunity_scorer, xai_explainer (v1)
│   ├── tests/
│   │   └── test_math_engine.py # 43 testes
│   ├── requirements.txt
│   └── .env.example
│
├── scripts/                    # automação cross-platform
│   ├── setup.mjs               # one-shot setup (venv + deps + env)
│   └── dev.mjs                 # roda backend + frontend juntos
│
├── public/                     # assets estáticos do Next.js
├── package.json
├── tsconfig.json
├── next.config.ts
└── README.md
```

---

## Testes

### Testes unitários (Python)

```powershell
npm run test
# ou diretamente:
.\.venv\Scripts\python.exe -m pytest backend/tests/ -v
```

Cobre `math_engine` (43 testes): conversões TEA (Pré, CDI%, IPCA+ multiplicativo), DU/DC base 252/365, códigos de vértice DI da B3, prêmio em bps, urgency_score.

### Doctests embutidos

```powershell
python -m doctest backend/core/math_engine.py -v
```

20 doctests inline servem como documentação executável das fórmulas.

### Type-check do frontend

```powershell
npx tsc --noEmit
```

---

## Documentação técnica

| Arquivo | Conteúdo |
|---|---|
| [`_docs/TAPI - BTG.pdf`](_docs/TAPI%20-%20BTG.pdf) | Especificação oficial do parceiro |
| [`_docs/implementation_plan.md.resolved`](_docs/implementation_plan.md.resolved) | Plano técnico, fases v0/v1/v2, dependências |
| [`_docs/architecture_workflow.md.resolved`](_docs/architecture_workflow.md.resolved) | Camadas, fluxos operacionais, decisões arquiteturais |
| [`_docs/frontend_design.md.resolved`](_docs/frontend_design.md.resolved) | Estrutura das 4 telas, mapeamento dos diferenciais |
| [`_docs/radar_decisoes_mercado_spec.md`](_docs/radar_decisoes_mercado_spec.md) | Design system, wireframes, schema canônico |
| [`_docs/perguntas_kickoff_btg.md`](_docs/perguntas_kickoff_btg.md) | Perguntas de alinhamento para o kickoff de 08/05 |

---

## Roadmap

### v0 — Kickoff (até 08/05/2026) — ✅ concluída
Estrutura, schemas, math engine, mocks, FastAPI, frontend integrado, BCB ao vivo, LangGraph hello-world, 43 testes verdes.

### v1 — Maturação (até 20/05/2026)
- Conectores reais: **CVM** (`dados.cvm.gov.br`) + **ANBIMA Data**
- **pgvector** indexando notícias para RAG
- **SHAP** real sobre `opportunity_scorer` para o waterfall XAI
- 6 diferenciais 100% implementados
- Tests de integração

### v2 — Entrega final (até 28/05/2026)
- Loading states, error states, animações
- Streaming SSE no co-piloto
- Demo deployada (Vercel + Railway/Fly)
- Deck final com etapas, decisões, fontes, modelos, resultados, limitações
- Cobertura de testes ≥ 70% no `backend/core/`

---

## Licença

Caso de estudo desenvolvido para o **Banco BTG Pactual**. Direitos sobre o código a serem definidos no kickoff (ver [`perguntas_kickoff_btg.md`](_docs/perguntas_kickoff_btg.md), seção 10).
