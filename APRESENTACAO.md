# Agente Inteligente de Análise e Contextualização de Ofertas Primárias

## Capa

| | |
|---|---|
| **Projeto** | Agente Inteligente de Análise e Contextualização de Ofertas Primárias |
| **Aluno** | Antônio Augusto Tavares Ribeiro André |
| **LinkedIn** | [antonio-andré](https://www.linkedin.com/in/antonio-andr%C3%A9/) |
| **Data** | 25 de maio de 2026 |
| **Domínio** | Mercado de capitais brasileiro — ofertas primárias (RF, RV, FII) |

## 1. Arquitetura

A solução é estruturada em **5 camadas** com responsabilidade única e contrato explícito entre elas. Toda chamada de cima para baixo passa por interfaces tipadas (Pydantic v2 no backend, TypeScript no frontend). Toda fonte externa entra por um único ponto da camada de ingestão, com cache, retry e política de erro padronizadas.

```mermaid
flowchart TB
    User["Usuário no navegador"]

    subgraph C5["Camada 5 — Apresentação"]
        Next["Next.js 16 · React 19 · TypeScript · 7 itens no Sidebar · Recharts · lucide-react"]
    end

    subgraph C4["Camada 4 — API + Agente"]
        FastAPI["FastAPI · 15 endpoints REST · Pydantic v2 · Swagger em /docs"]
        Agent["Agente ReAct · LangGraph 1.x + Groq tool calling"]
    end

    subgraph TOOLS["4 tools registradas no LLM"]
        T1["screener_tool · RF"]
        T2["compare_tool · head-to-head"]
        T3["rv_tool · RV"]
        T4["macro_tool · macro + calendário"]
    end

    subgraph C3["Camada 3 — Domínio analítico"]
        Math["math_engine · TEA · DU/DC · curva DI"]
        Scoring["scoring · 5-8 critérios por tipo"]
        Anomaly["anomaly · 3 detectores estatísticos"]
        Opp["opportunity · composição Quente/Morna/Fria"]
        XAI["ml/xai_explainer · waterfall aditivo"]
    end

    subgraph C2["Camada 2 — Pipeline de Prospecto"]
        Disc["Discovery · SRE REST CVM"]
        Down["Download · streaming + sha256 dedup"]
        Ext["Extração · PyMuPDF + Groq 70B + instructor"]
        Val["Validador · ranges + mutex schema"]
        DB[("SQLite · ProspectoPDF · ProspectoExtracao")]
    end

    subgraph C1["Camada 1 — Ingestão de fontes reais"]
        CVM["CVM R160 · IPE · Informe FII"]
        BCB["BCB SGS · Olinda · COPOM"]
        IBGE["IBGE v3 · calendário IPCA"]
        ANBIMA["ANBIMA · secundário"]
        TES["Tesouro · Transparente"]
        BRAPI["BRAPI · cotações"]
        CNAE["BrasilAPI · CNAE"]
        RSS["RSS + IPE · notícias"]
    end

    User -->|HTTPS| Next
    Next -->|REST| FastAPI
    FastAPI --> Agent

    Agent -->|LLM decide| T1
    Agent -->|LLM decide| T2
    Agent -->|LLM decide| T3
    Agent -->|LLM decide| T4

    T1 --> C3
    T2 --> C3
    T3 --> C3
    T4 --> C3

    C3 --> C1
    C3 -. lê extrações .-> DB

    Disc --> Down --> Ext --> Val --> DB
    Disc --> CVM
```
### 1.1 Camada 1 — Ingestão de fontes reais

Treze conectores cobrindo todas as fontes oficiais necessárias para o domínio. Cada conector vive em `backend/ingestion/` e segue o mesmo padrão: chamada HTTP com `httpx`, retry com backoff exponencial via `tenacity`, cache em disco com TTL próprio do dataset, parsing tipado para Pydantic, e propagação de `None` quando a fonte não tem o dado (em vez de inventar).

| Conector | Endpoint | Dataset | Cache | TTL |
|---|---|---|---|---|
| `connectors/cvm.py` | `dados.cvm.gov.br/dados/OFERTA/DISTRIB/DADOS/oferta_distribuicao.zip` | R160 — estrutura de toda oferta primária registrada (RF + RV + FII Anexo C). 11 campos enriquecidos (lastro, garantias, devedores, agente fiduciário, etc.) | ZIP em `backend/data/cache/` | 24h |
| `connectors/cvm_fii.py` | `dados.cvm.gov.br/dados/FII/DOC/INF_MENSAL/DADOS/inf_mensal_fii_2026.zip` | Informe Mensal Estruturado — VP/cota, PL, taxa de adm, segmento, decomposição de carteira | ZIP idem | 7 dias |
| `connectors/cad_cia_aberta.py` | `dados.cvm.gov.br/dados/CIA_ABERTA/CAD/DADOS/cad_cia_aberta.csv` | Classificação IPO × Follow-on × Re-IPO via data de listagem | CSV | 24h |
| `connectors/secundario.py` | `anbima.com.br/.../db{yymmdd}.txt` | Taxas indicativas de debêntures no secundário (calibragem do prêmio crédito) | TXT diário | 24h |
| `connectors/tesouro.py` | `tesourotransparente.gov.br/.../precotaxatesourodireto.csv` | Curva de referência LTN/NTN-F/LFT/NTN-B | CSV | 24h |
| `connectors/cnpj.py` | `brasilapi.com.br/api/cnpj/v1/{cnpj}` | Setor do emissor via CNAE primário (16 setores curados) | JSON por CNPJ | 30 dias |
| `connectors/prospecto_discovery.py` | `sre.cvm.gov.br/rest/sitePublico/pesquisar/documentosPublicados/{id}` | Descoberta de documentos da oferta (anúncio de início, prospecto preliminar/definitivo) por `idRequerimento` | metadados | sob demanda |
| `connectors/pdf_downloader.py` | `sre.cvm.gov.br/rest/download/zip/.../{uuid}` | Stream do ZIP contendo o PDF; extração via magic bytes | PDF em `backend/data/pdfs/<sha>.pdf` | permanente (deduplicado por sha256) |
| `macro/bcb.py` | `api.bcb.gov.br/dados/serie` | Séries SGS: SELIC (1178), CDI (12), IPCA mensal (433), IPCA 12m (13522) | JSON | 6h |
| `macro/bcb.py` (Olinda) | `olinda.bcb.gov.br/.../Expectativas` | Focus SELIC fim-de-ano + IPCA fim-de-ano | JSON | 6h |
| `macro/calendar.py` | `bcb.gov.br/api/conteudo/app/copom/calendariocopom` + IBGE v3 + cronograma Tesouro | Calendário macro 30d (COPOM + IPCA + leilões) | JSON | 24h |
| `macro/brapi.py` | `brapi.dev/api/quote/{tickers}` | Cotação de ações líquidas + Ibovespa (benchmark) | JSON | 5min |
| `news/collector.py` + `news/ipe.py` | RSS (G1, InfoMoney, Brazil Journal) + CVM IPE | Fatos Relevantes + notícias com dedupe via `SequenceMatcher` (ratio ≥ 0.85) | RSS feed | 1h |

**Política de erro institucional:** em modo normal, falha de qualquer fonte propaga HTTP 503 com payload `{erro, fonte_indisponivel, dica}`. O frontend renderiza banner `ErroFonte` em vez de substituir por mock. Mock só é servido sob `X-Demo-Mode: 1` ou `DEMO_MODE=1`, e o response carrega `fonte: "mock_demo"` para a UI exibir selo `SeloDemo` em todas as páginas.

### 1.2 Camada 2 — Pipeline de prospecto

A CVM Resolução 160 publica a estrutura administrativa de cada oferta (emissor, CNPJ, tipo, datas, volume, coordenador) mas não publica os termos econômicos — taxa, indexador, prazo, lastro detalhado, lockup, faixa de preço, destinação de recursos. Esses ficam dentro do prospecto preliminar, em PDF de dezenas a centenas de páginas, sem padronização entre emissores. A camada 2 é o pipeline dedicado a essa extração, com 5 etapas isoladas e auditáveis.

**Etapa 1 — Discovery** (`connectors/prospecto_discovery.py`). Para cada oferta, 3 vias paralelas ranqueadas por confiança: (a) `endereco_emissor_url` quando o R160 expõe a página do emissor; (b) API REST do portal SRE público da CVM com `idRequerimento` — devolve lista `[{idDocumento, nome, valor=UUID, categoria}]`, escolhe pela categoria `Prospecto`; (c) cadastro CVMWeb para FII de fundos antigos. Cobertura empírica de 90% via SRE no slice ativo.

**Etapa 2 — Download** (`connectors/pdf_downloader.py`). Streaming HTTP com `tenacity` retry, escreve para arquivo temporário, calcula `sha256` do conteúdo, deduplicação global por sha (uma versão do prospecto compartilhada por múltiplas ofertas é baixada uma vez só), move atômico para `backend/data/pdfs/<sha>.pdf`. Rejeita arquivos < 50KB como falsos positivos. Throttle 2s entre downloads para respeitar a CVM.

**Etapa 3 — Extração de texto** (`core/pdf_extractor.py`). Primário: `pymupdf` (`fitz.open(path).get_text("text")` por página) — born-digital, rápido, preserva ordem. Fallback: `pdfplumber` quando o pymupdf retorna texto vazio. Sem OCR — born-digital + LLM de 128k contexto cobre. Cada PDF vira lista `[{numero, texto}]` + seletor de páginas-chave por regex (`taxa de juros`, `remuneração`, `indexador`, `spread`, `cupom`, `lock-up`, `faixa indicativa`) para reduzir o contexto passado ao LLM.

**Etapa 4 — Extração estruturada via LLM** (`ml/extraction_client.py`). Groq `llama-3.3-70b-versatile` (modelo certificado para tool calling estruturado) + biblioteca `instructor` (patch do `groq.Groq` com schemas Pydantic e retry automático em JSON mode). Schemas declarados em `core/prospecto_schemas.py`: `TermosOfertaRF` (taxa, indexador, prazo_meses, ticket_minimo, página da citação, trecho de até 500 chars), `TermosEmissaoFII` (volume, qtde cotas, preço de emissão, taxa de adm contratual). Prompt instrui `None` quando o campo não aparece literalmente no texto. Temperatura 0.0.

**Etapa 5 — Validação** (`core/prospecto_validador.py`). Gate de qualidade antes de aceitar a extração: (a) `taxa ∈ [spread_esperado_pp - 2, +15]` rejeita hallucination grosseira; (b) `indexador ∈ {"CDI", "IPCA+", "Prefixado", "DI", "%CDI"}`; (c) `prazo_meses ∈ [6, 360]`; (d) coerência indexador↔campo (CDI não pode ter spread em pp; IPCA+ não pode ter %CDI). 1 falha → `DESCARTADA`, mantém estimativa heurística. 2+ falhas → `QUARENTENA`, não usa. Sucesso → `OK`, vira input para o motor de scoring.

**Persistência** (`data/models_db.py` + `data/repos.py`). SQLAlchemy 2.0 declarativo sobre SQLite. Duas tabelas: `ProspectoPDF` com `UNIQUE(sha256)` evita download duplicado; `ProspectoExtracao` com `UniqueConstraint(pdf_id, llm_model)` permite reprocessar o mesmo PDF com modelos diferentes mantendo histórico. Repository pattern (`RepoProspectoPDF`, `RepoProspectoExtracao`) com upsert idempotente — o pipeline pode rodar todo dia sem reprocessar o que já está OK. CLI batch via `scripts/baixar_prospectos.py` e `scripts/extrair_batch.py`.

**Wire na cadeia de dados** (`core/cvm_to_oferta.py`). Sessão SQLite é injetada no mapper como `repo_ext` opcional. Quando existe extração `status='OK'` para o `numero_requerimento`, a `Oferta` resultante sai com taxa real do PDF e `taxa_estimada=False`. Sem extração, cai no caminho heurístico (estimativa por tipo + curva DI ao vivo do BCB) e `taxa_estimada=True`. O selo propaga até a UI: `✔ prospecto · pg N` (verde) com hover do trecho citado e link público do PDF, ou `ⓘ taxa estimada` (amarelo) quando o caminho é heurístico.

### 1.3 Camada 3 — Domínio analítico

Cinco módulos do domínio analítico (`backend/core/` exceto `xai_explainer.py` que vive em `backend/ml/` por dependência do cliente Groq) que transformam dados estruturados em insights mensuráveis. Cada um tem teste unitário próprio (cobertura total: 433 testes pytest).

**`math_engine.py`** — Conversões matemáticas determinísticas. `to_tea(indexador, taxa, cdi, ipca)` normaliza CDI/IPCA+/Prefixado para taxa nominal anual comparável. `du_to_dc()` converte dias úteis para dias corridos via calendário ANBIMA. `calcular_urgency_score(dias_até_fechamento, score_oferta)` produz urgência 0-100. Nenhuma função aqui recebe LLM ou random — saída sempre é deterministicamente reproduzível dado o input.

**`scoring.py`** — Camada 1 do motor. Por tipo de oferta, monta uma lista de `CriterioScore` com payload auditável: `{valor, expressão, fonte_url, data_coleta, amostra, confianca}`. Critérios `n/a` são removidos do denominador da agregação — não distorcem o score. Pesos das 3 variantes:

| Variante | Critérios | Pesos |
|---|---|---|
| RF | TEA, Score oportunidade, Rating, Lastro, Prêmio primário↔secundário, Urgência, Valor mínimo, Incentivo fiscal | 30/20/15/10/10/5/5/5% |
| RV | Tamanho normalizado, Coordenador líder, Faixa de preço, Lock-up, Excess return setor + (Desconto vs tela, Diluição em Follow-on) | 10/20/15/10/20 + 12,5/12,5% |
| FII | Tamanho da emissão, Score gestora, Taxa adm percentilizada, Prêmio/desconto sobre VP, Custos | 15/25/25/20/15% |

Regras de confiança: `baixa` quando N < 5 ou janela < 90 dias; `media` quando 5 ≤ N < 20; `alta` quando N ≥ 20. Cada `CriterioScore` carrega a tag explícita.

**`anomaly.py`** — Camada 2. Três detectores estatísticos sobre features observáveis: (a) `z(residual_emissor) ≥ 2` no waterfall XAI indica que a taxa observada destoa do que os drivers macro+estruturais explicam; (b) `percentil(taxa) ≥ p90` ou `≤ p10` na distribuição da combinação (tipo, indexador, rating) sinaliza outlier setorial; (c) `prazo_zscore ≥ 2.5` contra média do tipo flagga prazo atípico. Regras simples e thresholds documentados — sem ML supervisionado, pelas razões explicadas na seção de limitações.

**`opportunity.py`** — Camada 3. Composição. Veredito `Quente/Morna/Fria` combina (score_scoring, número_de_anomalias_relevantes, urgency_score). Anomalias em critérios com `confianca: baixa` são marcadas "indicativa, não acionável" — bloqueio explícito de overfitting narrativo. Saída é uma `Oportunidade` com lista de razões textuais e link para o Raio-X correspondente.

**`xai_explainer.py`** — Camada 4. Decomposição aditiva da taxa em drivers explicáveis (modelo "waterfall"). Para RF: `taxa_observada = curva_DI_base + premio_prazo + premio_credito + sentiment_30d + residual_emissor`. Para RV: `atratividade = multiplo_setor + faixa_preco_normalizada + score_coordenador + sentiment + tamanho_normalizado`. Curva DI base vem do BCB ao vivo via interpolação por prazo. Prêmio crédito vem da tabela calibrada contra ANBIMA secundário. Sentiment vem do `sentiment_analyzer` sobre janela de 30 dias de IPE + RSS do emissor. Cada driver expõe sua confiança individual; o waterfall final agrega via mínimo.

### 1.4 Camada 4 — API e Agente

**FastAPI** (`backend/api/main.py`). Quinze endpoints REST documentados (chat é `POST` convencional, response síncrono com o agente já tendo terminado o loop ReAct). Schemas Pydantic v2 com `response_model` em cada rota — request/response são validados automaticamente. Geração automática de Swagger UI em `/docs`. Política de erro padronizada: 503 quando fonte oficial cai (modo normal), 404 quando ID não existe, 400 quando filtro inválido.

| Bloco | Endpoints |
|---|---|
| Macro | `GET /api/v1/market/insights` |
| RF | `GET /api/v1/market/screener`, `/offer/{id}`, `/offer/{id}/xai`, `/offer/{id}/lastro`, `/offer/{id}/primario-secundario` |
| RV | `GET /api/v1/market/rv`, `/offer-rv/{id}`, `/offer-rv/{id}/xai` |
| FII | `GET /api/v1/market/emissoes-fii`, `/emissao-fii/{id}` |
| Comparador | `GET /api/v1/compare?a=&b=&tipo=rf\|rv\|fii_emissao` |
| Relatório | `GET /api/v1/relatorio` |
| Co-piloto | `POST /api/v1/chat` |
| Admin | `POST /api/v1/admin/clear-cache` |

**Agente conversacional** (`backend/agents/graph.py`). Implementado como loop ReAct LLM-driven sobre o tool calling nativo da Groq (API OpenAI-compatible). O fluxo de uma pergunta:

1. A pergunta do usuário entra com o `SYSTEM_PROMPT` (descreve papel, regras de citação, formato de output) e o schema JSON das 4 tools disponíveis.
2. O LLM (`meta-llama/llama-4-scout-17b-16e-instruct`) decide entre três caminhos: responder direto (perguntas conceituais como "o que é debênture incentivada?"), chamar uma tool (filtro específico), ou chamar várias tools em sequência (pergunta composta).
3. Cada tool call é executado, resultado vira mensagem `role: "tool"` no histórico, e o LLM é re-invocado para sintetizar a resposta final citando os dados.
4. Limite de 5 iterações para evitar loop infinito.

```mermaid
sequenceDiagram
    participant U as Usuário
    participant API as FastAPI /chat
    participant LLM as Groq Llama 4 Scout
    participant T as Tools (4)
    participant F as Fontes reais

    U->>API: "vale a pena entrar em CRA agora?"
    API->>LLM: pergunta + SYSTEM_PROMPT + schema das 4 tools
    LLM-->>API: tool_calls = [macro_tool, screener_tool(tipo=CRA)]

    par paralelo
        API->>T: macro_tool({})
        T->>F: BCB SGS + IBGE + COPOM + Tesouro
        F-->>T: SELIC 14,40%, IPCA 4,39%, eventos 30d
        T-->>API: texto estruturado
    and
        API->>T: screener_tool(tipo="CRA")
        T->>F: CVM R160 + BCB + CNAE + prospectos
        F-->>T: ofertas reais filtradas
        T-->>API: top 5 CRAs com selos
    end

    API->>LLM: tool_results no histórico
    LLM-->>API: resposta natural citando dados + fonte
    API-->>U: síntese composta
```

**As 4 tools** registradas via decorator `@tool` do `langchain_core`. Cada uma expõe schema Pydantic gerado automaticamente das type hints — o backend converte para o formato OpenAI tools (`{"type": "function", "function": {"name", "description", "parameters"}}`) e passa no campo `tools=[...]` da chamada `chat.completions.create`. Tools são unitariamente testáveis e reusáveis fora do contexto do agente.

| Tool | Fonte | Quando o LLM chama |
|---|---|---|
| `screener_tool` | CVM R160 + BCB + CNAE + extrações de prospecto | Pergunta pede ofertas RF filtradas por tipo, distribuidor, indexador, prazo, "quentes" |
| `compare_tool` | CVM R160 + BCB snapshot | Pergunta cita 2 IDs de oferta (`CVM-NNNNN`) ou pede comparação explícita |
| `rv_tool` | CVM R160 + cadastro CVM + BRAPI + extrações de prospecto | Pergunta envolve emissor específico, ticker B3, operação RV |
| `macro_tool` | BCB SGS + Olinda + IBGE + COPOM + Tesouro | Pergunta envolve SELIC, IPCA, calendário macro, proximidade de eventos |

**Robustez contra falhas do tool calling.** Modelos Llama na Groq às vezes emitem o tool call no formato XML caseiro (`<function=NOME>{"arg":"30"}</function>`) ou JSON com prosa em torno (`Vou tentar: [{"name":...}]`), em vez do canal `tool_calls` nativo. Quando isso acontece, a Groq retorna `400 tool_use_failed` com o conteúdo bruto em `failed_generation`. O agente captura essa exceção, parseia o `failed_generation` em três formatos (XML, JSON array, JSON object embutido em texto), coerciona tipos (string `"30"` vira `int 30` contra o schema da tool), executa a tool manualmente, e injeta o resultado no histórico para o LLM continuar. Resultado: a UI nunca recebe 503 por falha de formato do LLM.

**Política de modelos.** A solução usa três modelos Groq, cada um escolhido para uma tarefa específica. `llama-3.1-8b-instant` (LPU ~150ms, free tier 500k TPD) é o default para síntese textual curta, sentiment qualitativo de notícia, e legendas do XAI. `meta-llama/llama-4-scout-17b-16e-instruct` é o default para tool calling do agente — Llama 4 foi focado em agentic e respeita o canal `tool_calls` nativo de forma mais consistente que os 3.x. `llama-3.3-70b-versatile` é o default para extração estruturada de prospecto via `instructor` + JSON mode, pelo melhor cumprimento de schema Pydantic em texto técnico longo.

### 1.5 Camada 5 — Apresentação

**Next.js 16** com App Router e React 19. Server Components fazem fetch direto da API e entregam HTML hidratado; Client Components (`'use client'`) cuidam de interação (chat, filtros, modais). Sete itens no Sidebar (Dashboard, Screener, RV, FII, Raio-X, Co-Piloto, Relatório) + Compare e Raio-X RV acessíveis via deep link com query string. Sem hierarquia entre RF/RV/FII no menu de navegação.

| Tela | Path | Camada de dados |
|---|---|---|
| Dashboard Macro | `/` | `GET /api/v1/market/insights` |
| Screener RF | `/screener` | `GET /api/v1/market/screener` |
| Renda Variável | `/renda-variavel` | `GET /api/v1/market/rv` |
| Raio-X RF (XAI) | `/raio-x?id=...&tipo=rf` | `GET /api/v1/offer/{id}/xai` |
| Raio-X RV (XAI) | `/raio-x?id=...&tipo=rv` | `GET /api/v1/offer-rv/{id}/xai` |
| Compare multi-tipo | `/compare?a=&b=&tipo=` | `GET /api/v1/compare` |
| Emissões FII | `/fiis/emissoes` | `GET /api/v1/market/emissoes-fii` |
| Co-piloto | `/copiloto` | `POST /api/v1/chat` |
| Relatório | `/relatorio` | `GET /api/v1/relatorio` (com `window.print()` para PDF) |

**Componentes auditáveis** (`src/components/`) compartilhados entre as telas para garantir consistência de rastreabilidade:

- `VerFonte.tsx` — popover plugado em cada número (KPIs do Dashboard, drivers do XAI, critérios do Compare, indicadores do Relatório). Mostra URL da fonte primária, data de coleta, tamanho da amostra, grau de confiança. Catálogo central em `src/lib/fontes.ts`.
- `SeloConfianca.tsx` — badge `alta`/`media`/`baixa` aplicado em cada `CriterioScore` retornado pelo backend.
- `ErroFonte.tsx` — banner amarelo renderizado quando o endpoint responde 503 com `fonte_indisponivel`.
- `SeloDemo.tsx` — selo persistente "DEMO MODE — dados sintéticos" exibido sempre que o payload tem `fonte: "mock_demo"`.
- `DisclaimerFooter.tsx` + `DisclaimerModal.tsx` — disclaimer regulatório (CVM Resoluções 19 e 20) com aceite via cookie de 1 ano + localStorage. Footer em `.no-print` para não poluir o PDF do relatório; disclaimer dedicado `.print-disclaimer` aparece no PDF.

**Stack frontend resumida:**

| Camada | Tecnologia |
|---|---|
| Framework | Next.js 16 (App Router) |
| UI | React 19, TypeScript, CSS variables (sem Tailwind) |
| Charts | Recharts |
| Ícones | lucide-react |
| HTTP | fetch nativo + wrapper `src/lib/api.ts` |
| Mocks | `src/data/mockData.ts` (espelho TS do `mock_data.py` do backend, ativado pelo header opt-in) |

### 1.6 Stack técnica consolidada

| Camada | Tecnologia |
|---|---|
| Backend | Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2.0 |
| Agente | LangChain 1.x (`@tool`, `BaseMessage`) + LangGraph 1.x + Groq tool calling nativo |
| LLM síntese | Groq `llama-3.1-8b-instant` |
| LLM tool calling | Groq `meta-llama/llama-4-scout-17b-16e-instruct` |
| LLM extração estruturada | Groq `llama-3.3-70b-versatile` + `instructor` (JSON mode) |
| HTTP cliente | httpx + tenacity (retry exponencial) |
| PDF | pymupdf (primário) + pdfplumber (fallback) |
| Persistência | SQLite + SQLAlchemy 2.0 declarativo; PDFs em filesystem |
| Frontend | Next.js 16, React 19, TypeScript, Recharts |
| Testes | pytest (433 testes) |

## 2. O que retorna

### 2.1 Exemplo real do agente — pergunta composta

**Input:**
```
Usuário: "vale a pena entrar em CRA agora?"
```

**Trace de execução:**
1. LLM recebe a pergunta + schema das 4 tools.
2. LLM decide chamar `macro_tool({dias_evento: 30})` e `screener_tool({tipo: "CRA"})` em paralelo.
3. `macro_tool` consulta BCB SGS, BCB COPOM, IBGE, Tesouro. Devolve cenário macro do dia + calendário 30d.
4. `screener_tool` consulta CVM R160 (cache 24h), enriquece com setor via CNAE, busca extrações de prospecto no SQLite. Filtra por tipo=CRA. Devolve top 5.
5. LLM recebe os dois resultados e sintetiza a resposta final.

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
*   Taxa: 10,5% (prospecto, pg 100)
*   Prazo: 108 meses
*   Score: 90/100
*   Veredito: Quente

Essa oferta apresenta uma taxa de 10,5% acima do IPCA, o que pode ser
considerado atrativo em um cenário de juros altos. No entanto, é
fundamental avaliar os riscos associados ao investimento em CRA, como
o risco de crédito do emissor e o risco de mercado.

Fontes:
*   macro_tool: BCB SGS + BCB COPOM + IBGE + cronograma Tesouro
*   screener_tool: CVM Resolução 160 + prospecto extraído
```

### 2.2 Origem de cada dado retornado

| Informação | Origem |
|---|---|
| SELIC 14,40% | BCB SGS série 1178 (real, ao vivo) |
| IPCA 12m 4,39% | BCB SGS série 13522 (real, ao vivo) |
| Eventos do calendário | BCB COPOM + IBGE v3 + cronograma Tesouro |
| Emissor LEVERAGE | CVM Resolução 160 (real) |
| Taxa IPCA+10,5% | Prospecto preliminar PDF, página 100 — extraído via Groq 70B + instructor (real) |
| Score 90/100 | `core/scoring.py` — cálculo determinístico em cima de dados reais |
| Veredito "Quente" | `core/opportunity.py` — composição scoring + anomaly |
| Análise textual | Groq `llama-4-scout` — sintetiza, não inventa número |
| Selo "prospecto pg 100" | Link público do PDF da CVM clicável no popover da UI |

### 2.3 Limitações conhecidas

| Limitação | Mitigação |
|---|---|
| Dependência de APIs públicas (CVM, BCB, BRAPI, Groq) | HTTP 503 com banner `ErroFonte` em vez de fallback silencioso de mock |
| R160 não publica taxa/indexador/prazo de RF | Pipeline de prospecto extrai os termos do PDF; ausência → caminho heurístico (taxa estimada por tipo + curva DI) com selo na UI |
| Detecção de anomalia é regra estatística + thresholds, não ML supervisionado | Amostra brasileira (IPO N < 20/ano) inviabiliza ML sério; cada métrica derivada expõe `amostra` e `confianca` no payload |
| Cotação FII no paywall BRAPI desde maio/2026 | UI trata `cotacao_atual: null` como opcional; VP da cota vem do Informe Mensal CVM |
| Llama na Groq emite tool calls em formato fora do canal nativo às vezes | Fallback parseia `failed_generation` em 3 formatos (XML, JSON array, JSON object), coerciona tipos e executa manualmente |
| Cobertura RV pequena (~33 ofertas R160 ativas) | Sem book-building privado; declarado na UI |
| Taxa adm de FII via proxy `Taxa_Adm_Pagar/PL × 12` | Calibrada empiricamente (p50 = 0,60% bate com mercado); banner explicativo |
| Sem dados institucionais privados (Bloomberg, Refinitiv) | Solução opera 100% em fontes públicas; declarado |
| Amostra pequena em métricas RV (Z-score com N < 20) | Cada métrica derivada expõe `{amostra, confianca}` no payload; anomalias em `confianca: baixa` marcadas "indicativa, não acionável" |
| Colinearidade entre critérios (tamanho ↔ score coordenador) | Pesos escolhidos manualmente reconhecendo a colinearidade; refinamento via PCA fica para v1 com N ≥ 50 |

## 3. Demo

Vídeo de demonstração com ~3 minutos (apresentação de 5 minutos exige demo enxuta), cobrindo:

1. **Dashboard** — badge "BCB AO VIVO", SELIC e IPCA do dia, próximo evento macro
2. **Screener RF** — badge "CVM R160 REAL", filtro "Debênture Incentivada + IPCA+" → ofertas reais; tooltip da taxa explica origem (prospecto vs estimada)
3. **Raio-X** sobre uma oferta — taxa decomposta em 5 fatores (curva DI, prêmio crédito, prazo, sentiment, residual); clique em "Ver fonte" → popover com origem do número
4. **Comparador** — 2 ofertas lado a lado, critério por critério, com vencedor
5. **Tela RV** — IPOs e Follow-ons em distribuição direto da CVM Resolução 160
6. **Emissões FII** — emissões primárias reais; FIIs listados com VP/taxa adm via Informe Mensal
7. **Co-piloto** — pergunta "vale a pena entrar em CRA agora?" → agente ReAct chama macro_tool + screener_tool em paralelo, sintetiza resposta citando SELIC real + LEVERAGE CRA real + selo de prospecto
8. **Relatório** — PDF analítico exportado via `window.print()` (síntese Groq real + macro BCB/IBGE real)

Arquivo de vídeo anexo separadamente.
