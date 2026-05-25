# Agente Inteligente de Análise e Contextualização de Ofertas Primárias

---

## Capa

| | |
|---|---|
| **Projeto** | Agente Inteligente de Análise e Contextualização de Ofertas Primárias |
| **Aluno** | Antônio Augusto Tavares Ribeiro André |
| **LinkedIn** | [antonio-andré](https://www.linkedin.com/in/antonio-andr%C3%A9/) |
| **Data** | 25 de maio de 2026 |
| **Domínio** | Mercado de capitais brasileiro — ofertas primárias (RF, RV, FII) |

---

## 1. Arquitetura

### 1.1 Diagrama de fluxo completo

```mermaid
flowchart TB
    User[Usuário<br/>navegador]

    subgraph FE[Camada 5 — Apresentação]
        Next[Next.js 16 / React 19<br/>9 telas + Recharts + TS]
    end

    subgraph API[Camada 4 — API + Agente]
        FastAPI[FastAPI<br/>15 endpoints REST]
        Agent[Agente ReAct<br/>LangGraph + Groq tool calling]
    end

    subgraph TOOLS[4 Tools registradas no LLM]
        T1[screener_tool<br/>RF — CVM + BCB + CNAE]
        T2[compare_tool<br/>RF head-to-head]
        T3[rv_tool<br/>RV — CVM + BRAPI]
        T4[macro_tool<br/>BCB + IBGE + COPOM + Tesouro]
    end

    subgraph CORE[Camada 3 — Domínio]
        Scoring[scoring.py<br/>5-8 critérios por tipo]
        Anomaly[anomaly.py<br/>3 detectores estatísticos]
        Opp[opportunity.py<br/>composição]
        XAI[xai_explainer.py<br/>waterfall decomposicional]
        Math[math_engine.py<br/>TEA, DU/DC, curva DI]
    end

    subgraph PIPE[Camada 2 — Pipeline de Prospecto]
        Disc[Discovery<br/>SRE REST API CVM]
        Down[Downloader<br/>streaming + sha256 dedup]
        Ext[Extrator<br/>PyMuPDF + Groq 70B + instructor]
        Val[Validador<br/>ranges + mutex schema]
        DB[(SQLite<br/>ProspectoPDF<br/>ProspectoExtracao)]
    end

    subgraph ING[Camada 1 — Ingestão de Fontes Reais]
        CVM[CVM R160<br/>+ IPE + Informe FII]
        BCB[BCB SGS<br/>+ Olinda + COPOM]
        IBGE[IBGE v3<br/>calendário IPCA]
        ANBIMA[ANBIMA<br/>secundário debêntures]
        TES[Tesouro<br/>Transparente]
        BRAPI[BRAPI<br/>cotações]
        CNAE[BrasilAPI<br/>setor CNAE]
        RSS[RSS + IPE<br/>notícias]
    end

    User -->|HTTPS| Next
    Next -->|REST| FastAPI
    FastAPI --> Agent
    Agent -->|LLM decide| T1 & T2 & T3 & T4
    T1 & T2 & T3 & T4 --> CORE
    CORE --> ING
    CORE -.lê extrações.-> DB
    Disc --> Down --> Ext --> Val --> DB
    Disc --> CVM
    ING --> CVM & BCB & IBGE & ANBIMA & TES & BRAPI & CNAE & RSS
```

### 1.2 Stack técnica resumida

| Camada | Tecnologia |
|---|---|
| Frontend | Next.js 16, React 19, TypeScript, Recharts |
| Backend | Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy |
| Agente | LangChain 1.x (`@tool`, messages) + LangGraph 1.x (state) |
| LLM — síntese | Groq `llama-3.1-8b-instant` (LPU ~150ms) |
| LLM — tool calling | Groq `meta-llama/llama-4-scout-17b-16e-instruct` |
| LLM — extração | Groq `llama-3.3-70b-versatile` + instructor (JSON mode) |
| Persistência | SQLite + PDFs em filesystem |
| Testes | pytest (433 testes verdes) |

### 1.3 Orquestração do agente — loop ReAct LLM-driven

```mermaid
sequenceDiagram
    participant U as Usuário
    participant API as FastAPI /chat
    participant LLM as Groq (Llama 4 Scout)
    participant T as Tools (4)
    participant F as Fontes reais

    U->>API: "vale a pena entrar em CRA agora?"
    API->>LLM: pergunta + SYSTEM_PROMPT + schema das 4 tools
    LLM-->>API: tool_calls = [macro_tool, screener_tool(tipo=CRA)]

    par paralelo
        API->>T: macro_tool({})
        T->>F: BCB SGS + IBGE + COPOM + Tesouro
        F-->>T: SELIC 14.40%, IPCA 4.39%, eventos 30d
        T-->>API: texto estruturado
    and
        API->>T: screener_tool(tipo="CRA")
        T->>F: CVM R160 + BCB + CNAE + prospectos
        F-->>T: 500 ofertas reais
        T-->>API: top 5 CRAs com selo ✔/ⓘ
    end

    API->>LLM: tool_results no histórico
    LLM-->>API: resposta natural citando dados + fonte
    API-->>U: "Considerando SELIC 14,40%... LEVERAGE CRA IPCA+10,5% (pg 100 do prospecto)..."
```

**Por que ReAct e não router por keyword:** o router determinístico forçava cada pergunta em buckets fixos (compare/rv/screener/macro/general). Composições eram impossíveis. Com ReAct, o LLM compõe múltiplas tools quando a pergunta exige — e responde direto quando a pergunta é conceitual ("o que é debênture incentivada?"), sem chamar tool nenhuma.

### 1.4 Fontes de dados (todas reais, todas oficiais)

| Fonte | Endpoint | O que entrega |
|---|---|---|
| **CVM Resolução 160** | `dados.cvm.gov.br/dados/OFERTA/DISTRIB/DADOS/oferta_distribuicao.zip` | Estrutura de cada oferta primária (emissor, CNPJ, tipo, datas, volume, coordenador, flags) |
| **CVM SRE REST API** | `sre.cvm.gov.br/rest/sitePublico/pesquisar/documentosPublicados/{id}` | Documentos da oferta (anúncio, prospecto preliminar, definitivo) por `idRequerimento` |
| **CVM IPE** | `dados.cvm.gov.br/dados/CIA_ABERTA/DOC/IPE/DADOS/ipe_cia_aberta_2026.zip` | Fato Relevante, Comunicados, Avisos a Debenturistas (sentiment + co-piloto) |
| **CVM Informe Mensal FII** | `dados.cvm.gov.br/dados/FII/DOC/INF_MENSAL/DADOS/inf_mensal_fii_2026.zip` | VP/cota, PL, taxa de adm, segmento, decomposição de carteira (1292 FIIs) |
| **BCB SGS** | `api.bcb.gov.br/dados/serie` | SELIC (1178), CDI (12), IPCA mensal (433), IPCA 12m (13522) |
| **BCB Olinda Expectativas** | `olinda.bcb.gov.br/.../Expectativas` | Focus SELIC 12m + IPCA fim-de-ano |
| **BCB COPOM** | `bcb.gov.br/api/conteudo/app/copom/calendariocopom` | Datas das próximas reuniões |
| **IBGE Calendário** | `servicodados.ibge.gov.br/api/v3/calendario?produto=9258` | Datas de divulgação IPCA / IPCA-15 |
| **Tesouro Transparente** | `tesourotransparente.gov.br/.../precotaxatesourodireto.csv` | Curva de referência LTN/NTN-F/LFT/NTN-B |
| **ANBIMA Secundário** | `anbima.com.br/.../db{yymmdd}.txt` | Taxas indicativas de debêntures no secundário |
| **BRAPI** | `brapi.dev/api/quote/{tickers}` | Cotação de ações listadas + Ibovespa (benchmark) |
| **BrasilAPI CNAE** | `brasilapi.com.br/api/cnpj/v1/{cnpj}` | Setor do emissor via CNAE |
| **RSS** | G1 Economia, InfoMoney, Brazil Journal | Notícias macro/mercado (dedupe via SequenceMatcher) |
| **Groq** | `api.groq.com/openai/v1/chat/completions` | LLM hospedado (Llama 3.x e 4) |

---

## 2. O que retorna

### 2.1 Exemplo real do agente — pergunta composta

**Input:**
```
Usuário: "vale a pena entrar em CRA agora?"
```

**Output (saída completa do agente, dados reais ao vivo de 25/05/2026):**

```
Considerando o cenário macroeconômico atual e as ofertas disponíveis,
é importante avaliar se o investimento em CRA (Certificado de Recebíveis
do Agronegócio) é atrativo no momento.

O cenário macroeconômico apresenta uma SELIC de 14,40% e um IPCA 12m de
4,39%, indicando um ambiente de juros altos e inflação controlada. Além
disso, o calendário de eventos próximos mostra uma série de leilões do
Tesouro Nacional e divulgações de indicadores econômicos.

Quanto às ofertas de CRA, foi encontrada uma opção com as seguintes
características:

*   Emissor: LEVERAGE COMPANHIA SECURITIZADORA
*   Tipo: CRA
*   Indexador: IPCA+
*   Taxa: 10,5% (✔ prospecto, pg 100)
*   Prazo: 108 meses
*   Score: 90/100
*   Veredito: Quente

Essa oferta apresenta uma taxa de 10,5% acima do IPCA, o que pode ser
considerado atrativo em um cenário de juros altos. No entanto, é
fundamental avaliar os riscos associados ao investimento em CRA, como
o risco de crédito do emissor e o risco de mercado.

Fontes:

*   `macro_tool`: BCB SGS + BCB COPOM + IBGE + cronograma Tesouro
*   `screener_tool`: CVM Resolução 160 (R160) + prospecto extraído
```

### 2.2 O que isso entrega

| Informação | Origem |
|---|---|
| **SELIC 14,40%** | BCB SGS série 1178 (real, ao vivo) |
| **IPCA 12m 4,39%** | BCB SGS série 13522 (real, ao vivo) |
| **Emissor LEVERAGE** | CVM Resolução 160 (real) |
| **Taxa IPCA+10,5%** | Prospecto preliminar PDF, página 100 — extraído via Groq 70B + instructor (real) |
| **Score 90/100** | `core/scoring.py` — cálculo determinístico em cima de dados reais |
| **Veredito "Quente"** | `core/opportunity.py` — composição scoring + anomaly |
| **Análise textual** | Groq `llama-4-scout` — síntese (não inventa número, só interpreta) |
| **Selo ✔ prospecto pg 100** | Link público do PDF da CVM clicável no popover |

### 2.3 Limitações conhecidas

| Limitação | Mitigação |
|---|---|
| **Dependência de APIs públicas** (CVM, BCB, BRAPI, Groq) | HTTP 503 com banner `ErroFonte` em vez de fallback silencioso de mock |
| **R160 não publica taxa/indexador/prazo de RF** | Pipeline de prospecto extrai os termos do PDF; ausência → caminho heurístico (taxa estimada por tipo + curva DI) com selo `ⓘ` na UI |
| **Detecção de anomalia é regra estatística, não ML supervisionado** | Amostra brasileira (IPO N<20/ano) inviabiliza ML sério; documentado |
| **Cotação FII no paywall BRAPI desde maio/2026** | UI trata `cotacao_atual: null` como opcional; VP da cota vem do Informe Mensal CVM |
| **Llama na Groq emite tool calls em formato XML caseiro às vezes** | Fallback robusto captura `tool_use_failed`, parseia `failed_generation`, executa tool manualmente, coerciona tipos |
| **Cobertura RV pequena (~33 ofertas R160 ativas)** | Sem book-building privado; declarado na UI |
| **Taxa adm de FII via proxy `Taxa_Adm_Pagar/PL × 12`** | Calibrada empiricamente (p50=0,60% bate com mercado); banner explicativo |
| **Sem dados institucionais privados** (Bloomberg, Refinitiv) | Solução opera 100% em fontes públicas; declarado |
| **Amostra pequena em RV** (Z-score com N<20) | Cada métrica derivada expõe `amostra` e `confianca` no payload |
| **Colinearidade entre critérios** (tamanho ↔ coordenador) | Pesos escolhidos manualmente reconhecendo isso; PCA fica para v1 com N≥50 |

---

## 3. Demo

Vídeo gravado mostrando o funcionamento ponta-a-ponta:

**Roteiro do vídeo (~5 minutos):**

1. **Dashboard** → badge "● BCB AO VIVO", SELIC e IPCA do dia, próximo evento macro
2. **Screener RF** → badge "● CVM R160 REAL", filtro "Debênture Incentivada + IPCA+" → ofertas primárias reais. Tooltip `ⓘ` da taxa explica que é estimada
3. **Raio-X** sobre uma oferta → taxa decomposta em 5 fatores (curva DI, prêmio crédito, prazo, sentiment, residual). Click em "Ver fonte" → popover com origem
4. **Comparador** → 2 ofertas lado a lado, critério por critério
5. **Tela RV** → IPOs/Follow-ons em distribuição direto da CVM Resolução 160
6. **Emissões FII** → emissões primárias reais (R160 Anexo C); FIIs listados com VP/taxa adm via Informe Mensal; seleção de 2 → compare FII
7. **Co-piloto** → pergunto "*vale a pena entrar em CRA agora?*" → agente ReAct chama macro_tool + screener_tool, sintetiza resposta citando SELIC real + LEVERAGE CRA real + selo `✔ prospecto`
8. **Relatório** → PDF analítico baixa (síntese Groq real + macro BCB/IBGE real)

> **Arquivo de vídeo:** a ser anexado separadamente.

---

## 4. Encerramento

### 4.1 Principais desafios técnicos enfrentados

1. **CVM R160 não publica os termos econômicos da oferta** (taxa, indexador, prazo, lastro). Esses ficam dentro do prospecto PDF, com dezenas a centenas de páginas e zero padronização entre emissores. **Solução:** pipeline próprio de discovery (SRE REST API) + download dedupado (sha256) + extração via Groq 70B + instructor + validador de ranges + persistência em SQLite com idempotência por `(pdf_id, modelo)`. Quando o prospecto está extraído, a UI mostra "✔ prospecto · pg N" com hover do trecho e link público pro PDF.

2. **Llama na Groq tem instabilidade em tool calling estruturado** — às vezes emite o tool call em formato XML caseiro (`<function=NOME>{"arg": "30"}</function>`) ou JSON em prosa em vez do canal `tool_calls` nativo do OpenAI/Groq, e o Groq rejeita com `400 tool_use_failed`. **Solução:** loop ReAct captura `BadRequestError`, parseia o `failed_generation` em ambos os formatos (XML + JSON), aplica coerção de tipos (`"30"` → `30`), e executa a tool manualmente. Resultado: agente nunca quebra por falha de formato do LLM.

3. **Mock silencioso é veneno para credibilidade institucional** — fácil cair em "se a fonte real falhou, mostra o mock" e o usuário acreditar no dado falso. **Solução:** política explícita de *sem mock silencioso* — em modo normal, falha de fonte retorna HTTP 503 com `{erro, fonte_indisponivel, dica}` e a UI renderiza banner amarelo `ErroFonte`. Mock só com header opt-in `X-Demo-Mode: 1`, marcado com selo `SeloDemo` em todas as páginas.

4. **Router por keyword limita o agente a buckets fixos** — qualquer pergunta fora dos buckets caía em "general → reformule". **Solução:** refatoração arquitetural — substituir router por loop ReAct LLM-driven (Groq tool calling nativo). O LLM decide se responde direto (perguntas conceituais) ou compõe múltiplas tools (perguntas compostas).

5. **Amostra brasileira é pequena para muitas métricas** — IPO/Follow-on tem volume baixo (poucas dezenas/ano), Z-scores e percentis carregam ruído. **Solução:** cada métrica derivada expõe `{amostra, confianca}` no payload; anomalias em `confianca: baixa` marcadas "indicativa, não acionável"; `SeloConfianca` na UI propaga o grau.

6. **Latência do LLM impactava UX do Raio-X** — Ollama local (qwen2.5-coder:7b) tinha cold-start de 20-30s. **Solução:** migração para Groq hospedado (LPU ~150ms, free tier sem cartão, API OpenAI-compatible).

### 4.2 Aprendizados do projeto

- **Honestidade institucional vende mais do que mock bonito.** O selo "ⓘ taxa estimada" diz mais sobre maturidade da solução do que esconder a estimativa atrás de número fixo. Mostrar o que falta é parte do que vende a solução.

- **Arquitetura de agente evoluiu rápido em 2024-2025.** O padrão "router → 1 tool → synthesizer" do LangChain clássico (2023) virou anti-padrão. LangGraph + tool calling nativo do LLM é o novo default — composição e responder-direto-sem-tool sem precisar reescrever lógica.

- **Modelos diferentes para tarefas diferentes.** Llama 8B é ótimo para síntese curta (latência), mas falha em tool calling estruturado. Llama 4 Scout para tool calling. Llama 70B-versatile para extração com schema Pydantic. Não tem "modelo bom pra tudo" — tem trade-off.

- **Pipeline de extração de PDF via LLM é viável, mas exige validador.** Sem `validador.py` que rejeita ranges absurdos (taxa > 50%, prazo < 1m), o LLM alucina silenciosamente. O validador é o que separa POC de produção.

- **Política sem mock silencioso obriga a fazer melhor.** Quando a única opção é "dado real ou erro visível", você é forçado a investir em cache, retry, fallback de fonte secundária — tudo o que faltaria se houvesse um mock fácil para mascarar.

- **Comments nos schemas Pydantic = documentação viva.** Schema declara o contrato; comment declara o porquê. Manutenção fica trivial.

### 4.3 Próximos passos e melhorias possíveis

Detalhados em [`docs/ROADMAP.md`](docs/ROADMAP.md). Resumo dos top 5 por impacto/esforço:

| # | Item | Esforço | Impacto |
|---|---|---|---|
| 1 | **RV — campos de prospecto** (faixa de preço, lockup, diluição, destinação) via extensão do pipeline atual | ~6-8h | Alto — destrava Raio-X RV completo |
| 2 | **Setor RV via CNAE** (reusa conector existente) | ~45min | Médio — cobertura 100% de setor |
| 3 | **Lastro Decoder real de FII** via CDA Trimestral CVM | ~4h | Alto — composição detalhada de cada imóvel/CRI |
| 4 | **Cotação FII via yfinance** (BRAPI free virou paywall) | ~2h | Médio — restaura cotação intraday |
| 5 | **Cron + cloud-ready** (Postgres + S3 + secret manager) | ~1 sprint | Alto — production-ready |

### 4.4 Agradecimentos

- À banca avaliadora pela leitura cuidadosa do escopo e do material entregue.
- À comunidade open-source que mantém **BCB SGS, CVM dados abertos, IBGE, BrasilAPI, BRAPI, Tesouro Transparente** acessíveis e bem documentados — sem esse acervo, uma solução analítica de mercado de capitais brasileiro não seria viável em escopo de projeto acadêmico.
- À **Groq** pelo free tier generoso de inferência LPU sem necessidade de cartão — eliminou a barreira de custo do LLM hospedado.
- Aos mantenedores de **LangChain, LangGraph, FastAPI, Next.js, Pydantic, instructor, pymupdf** — fundação técnica sólida para construção rápida de agentes auditáveis.

---

**Antônio Augusto Tavares Ribeiro André**
[LinkedIn](https://www.linkedin.com/in/antonio-andr%C3%A9/) · 25 de maio de 2026
