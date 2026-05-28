# Solução Técnica — Agente Inteligente de Ofertas Primárias

**Autor:** [Antônio Augusto Tavares Ribeiro André](https://www.linkedin.com/in/antonio-andr%C3%A9/)
**Última atualização:** 25/05/2026

Documento técnico descrevendo a solução em profundidade — escopo do domínio, arquitetura em camadas, fontes oficiais, modelagem analítica, pipeline de extração de prospecto, agente conversacional, política de erro, e limitações declaradas.

## 1. Recorte do produto

A solução cobre estritamente **ofertas primárias** do mercado de capitais brasileiro, em três linhas:

| Linha | Cobertura | Fonte regulatória |
|---|---|---|
| Renda Fixa primária | Debênture (incluindo Lei 12.431 — incentivada), CRI, CRA, LF, NC, FIDC | CVM Resolução 160 |
| Renda Variável primária | IPO, Follow-on, Re-IPO, BDR | CVM Resolução 160 + cadastro CVM |
| Emissões primárias de FII | Cotas de FII e FIAGRO-FII (Anexo C do R160) | CVM R160 + Informe Mensal Estruturado |

Mercado secundário entra apenas como benchmark: Ibovespa no termômetro macro, cotação de empresa em Follow-on, prêmio primário↔secundário em debêntures via TXT diário ANBIMA. Não há execução de ordens, simulação de bookbuilding ou integração com terminais profissionais (Bloomberg, Refinitiv, B3 institucional).

O recorte é deliberado: a solução cobre o ciclo de **decisão sobre oferta em distribuição**, não análise de carteira em mercado secundário.

## 2. Arquitetura

A solução é estruturada em 5 camadas com responsabilidade única e contrato explícito entre elas. Toda chamada de cima para baixo passa por interfaces tipadas (Pydantic v2 no backend, TypeScript no frontend). Toda fonte externa entra por um único ponto da camada de ingestão, com cache, retry e política de erro padronizadas.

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
        Ext["Extração · PyMuPDF + LLM plugável (Groq 70B / Gemini Flash) + instructor"]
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
### 2.1 Camada 1 — Ingestão de fontes reais

Treze conectores em `backend/ingestion/`, organizados em três subdiretórios: `connectors/` (datasets administrativos da CVM e correlatos), `macro/` (séries econômicas e calendário), `news/` (notícias e fatos relevantes). Cada conector segue um padrão único: chamada HTTP com `httpx`, retry com backoff exponencial via `tenacity`, cache em disco com TTL próprio do dataset, parsing tipado para Pydantic, e propagação de `None` quando a fonte não tem o dado.

| Conector | Endpoint | Dataset | Cache | TTL |
|---|---|---|---|---|
| `connectors/cvm.py` | `dados.cvm.gov.br/dados/OFERTA/DISTRIB/DADOS/oferta_distribuicao.zip` | R160 — estrutura de toda oferta primária registrada (RF + RV + FII Anexo C); 11 campos enriquecidos (lastro, garantias, devedores, agente fiduciário, custodiante, escriturador, grupo coordenador, destinação de recursos, endereço do emissor) | ZIP em `backend/data/cache/` | 24h |
| `connectors/cvm_fii.py` | `dados.cvm.gov.br/dados/FII/DOC/INF_MENSAL/DADOS/inf_mensal_fii_2026.zip` | Informe Mensal Estruturado de FII: ZIP com 3 CSVs (geral, complemento, ativo_passivo); VP/cota, PL, taxa adm via proxy calibrada, segmento, decomposição da carteira em tijolo/papel/FoF/caixa (cobertura 93,9% dos FII ativos) | ZIP idem | 7 dias |
| `connectors/cad_cia_aberta.py` | `dados.cvm.gov.br/dados/CIA_ABERTA/CAD/DADOS/cad_cia_aberta.csv` | Cadastro de companhia aberta — classificação IPO × Follow-on × Re-IPO via data de listagem (substitui inferência heurística) | CSV | 24h |
| `connectors/secundario.py` | `anbima.com.br/.../db{yymmdd}.txt` | Taxas indicativas diárias de debêntures no secundário (insumo para calibragem do prêmio crédito e cálculo de prêmio primário↔secundário) | TXT diário, parser fixed-width | 24h |
| `connectors/tesouro.py` | `tesourotransparente.gov.br/.../precotaxatesourodireto.csv` | Histórico de taxas e PU de LTN, NTN-F, LFT, NTN-B — curva de referência soberana | CSV | 24h |
| `connectors/cnpj.py` | `brasilapi.com.br/api/cnpj/v1/{cnpj}` | Setor do emissor via CNAE primário (16 setores curados em `CNAE_SETOR`) — paralelização com 16 workers + budget de 10s para amortizar cold cache | JSON por CNPJ | 30 dias |
| `connectors/prospecto_discovery.py` | `sre.cvm.gov.br/rest/sitePublico/pesquisar/documentosPublicados/{id}` | Descoberta de documentos da oferta (anúncio de início, prospecto preliminar, prospecto definitivo) via API REST do portal SRE público, por `idRequerimento` da R160 | metadados em memória | sob demanda |
| `connectors/pdf_downloader.py` | `sre.cvm.gov.br/rest/download/zip/.../{uuid}` | Download do ZIP contendo o PDF; extração via magic bytes; dedup global por sha256 do PDF | PDF em `backend/data/pdfs/<sha>.pdf` | permanente |
| `macro/bcb.py` | `api.bcb.gov.br/dados/serie` | Séries SGS: SELIC (1178), CDI (12), IPCA mensal (433), IPCA acumulado 12m (13522, validada após descontinuação da 4427 em 2014), dólar PTAX venda | JSON | 6h |
| `macro/bcb.py` (Olinda) | `olinda.bcb.gov.br/.../Expectativas/versao/v1/odata/ExpectativasMercadoTop5Anuais` | Expectativa Focus SELIC fim-de-ano e IPCA fim-de-ano | JSON | 6h |
| `macro/calendar.py` | `bcb.gov.br/api/conteudo/app/copom/calendariocopom` + `servicodados.ibge.gov.br/api/v3/calendario?produto=9258` + cronograma anual do Tesouro | Calendário macro 30 dias: COPOM, IPCA cheio, IPCA-15, leilões LTN/NTN-F/LFT/NTN-B; cada fonte falha independentemente sem derrubar as demais | JSON | 24h |
| `macro/brapi.py` | `brapi.dev/api/quote/{tickers}` | Cotação de ações líquidas + Ibovespa (benchmark); free tier 250 req/dia | JSON | 5min |
| `news/collector.py` + `news/ipe.py` | RSS de G1 Economia, InfoMoney, Brazil Journal + `dados.cvm.gov.br/dados/CIA_ABERTA/DOC/IPE/DADOS/ipe_cia_aberta_2026.zip` | Fatos Relevantes + Comunicados + Avisos a Debenturistas (insumo para sentiment e co-piloto); dedupe entre fontes via `SequenceMatcher` com ratio ≥ 0,85; score ponderado de match de emissor (0,6 título + 0,3 resumo + 0,1 emissor) | feed | 1h |

**Política de erro institucional.** Em modo normal, qualquer falha em fonte propaga HTTP 503 com payload `{erro, fonte_indisponivel, dica}`. O frontend renderiza banner `ErroFonte` em vez de fallback silencioso de mock. Mock só é servido sob `X-Demo-Mode: 1` (header) ou `DEMO_MODE=1` (env), e o response carrega `fonte: "mock_demo"`; a UI exibe selo `SeloDemo` persistente em todas as páginas, sinalizando explicitamente que o conteúdo não é real.

### 2.2 Camada 2 — Pipeline de prospecto

A CVM Resolução 160 publica a estrutura administrativa de cada oferta (emissor, CNPJ, tipo, datas, volume, coordenador líder, flags de incentivada/sustentável) mas não publica os termos econômicos: taxa, indexador, prazo, lastro detalhado, lockup de controladores, faixa indicativa de preço, destinação de recursos. Esses termos estão dentro do prospecto preliminar, em PDF de dezenas a centenas de páginas, sem padronização entre emissores e coordenadores.

A camada 2 é o pipeline dedicado a essa extração, com 5 etapas isoladas e auditáveis:

**Etapa 1 — Discovery** (`connectors/prospecto_discovery.py`). Para cada oferta com `numero_requerimento`, 3 vias paralelas ranqueadas por confiança:

1. `endereco_emissor_url` quando o R160 expõe a página de RI do emissor — útil em RF de emissores estabelecidos, raro em FII.
2. **Via principal**: API REST do portal SRE público da CVM, `GET /rest/sitePublico/pesquisar/documentosPublicados/{idRequerimento}`. Retorna lista `[{idDocumento, nome, valor=UUID, categoria}]`; o discovery filtra por `categoria='Prospecto'`. Cobertura empírica de 90% no slice ativo.
3. Cadastro CVMWeb para FII de fundos antigos — fallback de cobertura para administradores legados.

A ordem é preservada: tenta (1), se vazio tenta (2), se vazio tenta (3). Throttle de 2s entre requests para respeitar limite da CVM.

**Etapa 2 — Download** (`connectors/pdf_downloader.py`). Streaming HTTP com `tenacity` (retry exponencial em 5xx e timeouts), escreve para arquivo temporário (`tmp_<uuid>.pdf`), calcula `sha256` do conteúdo completo, faz lookup no `RepoProspectoPDF`. Se já existe PDF com mesmo sha, deduplica — uma versão do prospecto compartilhada por múltiplas ofertas é baixada uma única vez. Caso novo, move atômico (`Path.rename`) para `backend/data/pdfs/<sha>.pdf` e registra no banco. Rejeita arquivos < 50KB como falsos positivos. Quando o endpoint devolve ZIP em vez de PDF direto, extrai pelo primeiro PDF do arquivo via magic bytes (`%PDF-`).

**Etapa 3 — Extração de texto** (`core/pdf_extractor.py`). Primário: `pymupdf` (`fitz.open(path).get_text("text")` por página) — born-digital, rápido (3-5s para PDFs de 100+ páginas), preserva ordem natural do documento. Fallback: `pdfplumber` quando `pymupdf` retorna texto vazio (alguns PDFs têm camada de texto codificada de forma exótica). Não há OCR — PDFs de prospecto da CVM são born-digital. Cada PDF vira lista `[{numero, texto}]`. Em cima disso roda um seletor de páginas-chave por regex (`taxa de juros`, `remuneração`, `indexador`, `spread`, `cupom`, `lock-up`, `faixa indicativa`, `destinação dos recursos`) para reduzir o contexto passado ao LLM de ~80k tokens para ~10k, mantendo o que importa.

**Etapa 4 — Extração estruturada** (`ml/extraction_client.py`). Provider plugável via `EXTRACTION_PROVIDER`: a biblioteca `instructor` patcha o client (`groq.Groq` ou `google-genai`) com schemas Pydantic e retry automático em JSON mode. O default de config é Groq `llama-3.3-70b-versatile`, mas o free tier do Groq esgota a cota diária de extração (TPD 100k tokens ÷ ~10k por prospecto ≈ 9/dia); por isso o batch que produziu a cobertura atual rodou em **Gemini 2.5 Flash** (free tier, TPM ~1M, absorve todo o backlog num passe). Schemas declarados em `core/prospecto_schemas.py`:

- `TermosOfertaRF`: `taxa`, `indexador`, `prazo_meses`, `ticket_minimo`, `pagina_dos_termos`, `trecho_dos_termos` (até 500 chars).
- `TermosEmissaoFII`: `volume`, `qtde_cotas`, `preco_emissao`, `taxa_adm_contratual`, `pagina`, `trecho`.

Prompt do system instrui o LLM a retornar `None` quando o campo não aparece literalmente no texto. Temperatura 0.0. Throttle entre prospectos: 3s no Groq, para respeitar o TPM de 12k do free tier; dispensável no Gemini, cujo TPM ~1M absorve o batch sem espaçamento.

**Etapa 5 — Validação** (`core/prospecto_validador.py`). Gate de qualidade antes de aceitar a extração como válida:

1. `taxa ∈ [spread_esperado_pp − 2, +15]` — rejeita hallucination grosseira (taxa de 50% a.a. em CRI investment-grade é alucinação).
2. `indexador ∈ {"CDI", "IPCA+", "Prefixado", "DI", "%CDI"}` — apenas valores conhecidos.
3. `prazo_meses ∈ [6, 360]` — prazo entre 6 meses e 30 anos.
4. Coerência indexador↔campo: CDI não pode ter spread em pp; IPCA+ não pode ter %CDI; mutex schema.

1 falha → status `DESCARTADA`, mantém estimativa heurística + log de warning. 2+ falhas → status `QUARENTENA`, não usa nem deixa cair em estimativa. Sucesso → status `OK`, vira input para o motor de scoring com `taxa_estimada=False`.

**Persistência** (`data/models_db.py` + `data/repos.py`). SQLAlchemy 2.0 declarativo sobre SQLite. Duas tabelas com constraints estritos:

- `ProspectoPDF`: `id`, `numero_requerimento`, `url_origem`, `sha256 UNIQUE`, `path_local`, `tamanho_bytes`, `criado_em`. O `UNIQUE(sha256)` evita download duplicado.
- `ProspectoExtracao`: `id`, `pdf_id FK`, `llm_model`, `status` (OK/DESCARTADA/QUARENTENA/FALHA/PULADA), `termos_json`, `validacao_falhas_json`, `criado_em`, `UniqueConstraint(pdf_id, llm_model)`. A constraint composta permite reprocessar o mesmo PDF com modelo diferente sem perder histórico.

`RepoProspectoPDF` e `RepoProspectoExtracao` implementam o repository pattern com upsert idempotente: o pipeline pode rodar todo dia sem reprocessar o que já está OK. SQLite resolve em zero configuração para o caso single-process; quando o projeto evoluir para multi-tenant cloud, a troca para Postgres é localizada nas duas classes do repo.

**Wire na cadeia de dados** (`core/cvm_to_oferta.py`). Sessão SQLite é injetada no mapper como `repo_ext` opcional. Quando existe `ProspectoExtracao` com `status='OK'` para o `numero_requerimento`, a `Oferta` resultante sai com taxa real do PDF e `taxa_estimada=False`; o `trecho_dos_termos` vira `taxa_trecho`, a `pagina_dos_termos` vira `taxa_pagina`. Sem extração, o mapper cai no caminho heurístico (estimativa por tipo + curva DI ao vivo do BCB via `estimar_taxa(tipo, indexador, cdi_anual, ipca_12m)` com `SPREAD_BASE_PP` calibrado) e marca `taxa_estimada=True`.

O selo propaga até a UI:

- Selo verde "✔ prospecto · pg N" com hover do trecho citado e link público do PDF clicável — quando a taxa veio do PDF.
- Selo amarelo "ⓘ taxa estimada — ver prospecto" — quando a taxa é heurística.
- O Raio-X degrada `confianca` final do waterfall para `baixa` por construção quando o input é estimado, e renderiza banner "Decomposição sobre taxa estimada".

### 2.3 Camada 3 — Domínio analítico

Cinco módulos do domínio analítico (`backend/core/` exceto `xai_explainer.py`, que vive em `backend/ml/` pela dependência do cliente Groq usado para sentiment qualitativo) que transformam dados estruturados em insights mensuráveis. Cada módulo tem teste unitário próprio (cobertura total: 433 testes pytest).

**`math_engine.py`** — Conversões matemáticas determinísticas. `to_tea(indexador, taxa, cdi_anual, ipca_anual)` normaliza CDI%/IPCA+/Prefixado para taxa nominal anual comparável; é a função usada pelo critério TEA do comparador. `du_to_dc(dias_uteis)` converte dias úteis para dias corridos via calendário ANBIMA. `interpolar_vertice_di(prazo_dc)` produz vértice da curva DI por interpolação linear entre vértices SGS observados. `calcular_urgency_score(dias_até_fechamento, score_oferta)` produz urgência em [0, 100] combinando proximidade do encerramento com qualidade da oferta. Nenhuma função aqui recebe LLM ou random: saída sempre é deterministicamente reproduzível dado o input.

**`scoring.py`** — Camada 1 do motor (decisão D12, refactor D13). Por tipo de oferta, monta uma lista de `CriterioScore` com payload auditável:

```json
{
  "criterio": "excess_return_setor_12m",
  "valor": 0.018,
  "expressao": "median(R_oferta(D+30) - R_setor(D+30))",
  "fonte_url": "https://brapi.dev/api/quote/ibov-materials",
  "data_coleta": "2026-05-14T14:30:00-03:00",
  "amostra": 4,
  "confianca": "baixa"
}
```

Critérios `n/a` são removidos do denominador da agregação — não distorcem o score. As 3 variantes:

| Variante RF (8 critérios) | Peso | Fonte |
|---|---|---|
| TEA (taxa efetiva anual) | 30% | `math_engine.to_tea` + macro BCB |
| Score de oportunidade | 20% | `core/opportunity.py` |
| Rating | 15% | Avaliador R160 ou prospecto |
| Qualidade do lastro (CRI/CRA) | 10% | `core/lastro_decoder.py` (v1) |
| Prêmio primário↔secundário | 10% | ANBIMA secundário diário |
| Janela de reserva (urgência) | 5% | `math_engine.calcular_urgency_score` |
| Valor mínimo | 5% | R160 ou prospecto |
| Incentivo fiscal (IR PF) | 5% | R160 (`titulo_incentivado`) + `TipoOferta` |

| Variante RV (5 + 2 só em Follow-on) | Peso | Fonte |
|---|---|---|
| Tamanho normalizado por percentil | 10% | CVM R160 (universo 24m) |
| Score do coordenador líder (volume YTD R160 normalizado) | 20% | R160 agregado por CNPJ, cache 90d |
| Amplitude da faixa de preço | 15% | Prospecto |
| Lock-up de controladores | 10% | Prospecto, seção "restrições à venda" |
| Excess return histórico do setor | 20% | CVM R160 (IPOs anteriores) + BRAPI |
| Desconto vs tela D-1 (só FO) | 12,5% | BRAPI + prospecto |
| Diluição (só FO) | 12,5% | Prospecto |

| Variante FII Emissão (5 critérios) | Peso | Fonte |
|---|---|---|
| Tamanho da emissão | 15% | CVM R160 histórico |
| Score da gestora (vol 36m + nº emissões + taxa de conclusão) | 25% | R160 agregado por CNPJ, cache 90d |
| Taxa de administração percentilizada | 25% | Prospecto + Informe Mensal |
| Prêmio/desconto sobre VP da cota | 20% | BRAPI (preço atual) + Informe Mensal (VP) |
| Custos totais de distribuição | 15% | Prospecto |

Regras de confiança (uniformes nas 3 variantes): `baixa` quando N < 5 ou janela disponível < 90 dias; `media` quando 5 ≤ N < 20; `alta` quando N ≥ 20. Cada `CriterioScore` carrega a tag explícita; degradação consciente quando o agregador R160 retorna amostra insuficiente.

**`anomaly.py`** — Camada 2 (D13.5). Três detectores estatísticos sobre features observáveis:

1. **Residual XAI anômalo** — z-score do resíduo do waterfall (`residual_emissor`) contra distribuição da combinação `(tipo, indexador, rating)`. `z ≥ 2` flagga taxa que destoa do que os drivers macro+estruturais explicam.
2. **Percentil de taxa atípico** — `percentile_rank(taxa_observada) ≥ 0.90` ou `≤ 0.10` na distribuição do mesmo `(tipo, indexador, rating)` sinaliza outlier setorial (oferta muito acima ou abaixo do par).
3. **Prazo atípico** — `z(prazo) ≥ 2.5` contra média do tipo flagga prazo destoante (debênture com 30 anos em mercado onde a moda são 5-7 anos).

Cada anomalia carrega `severidade` (`alto`/`medio`/`baixo`) e tag `confianca`. Anomalias em critérios com `confianca: baixa` são marcadas "indicativa, não acionável" pelo `opportunity.py` — bloqueio explícito de overfitting narrativo. Regras simples e thresholds documentados; sem ML supervisionado, pelas razões expostas na seção 8.

**`opportunity.py`** — Camada 3 (D14.5). Composição final. Veredito `Quente/Morna/Fria` combina três sinais: score do scoring (camada 1), número e severidade de anomalias relevantes (camada 2), urgência calculada pelo `math_engine`. A saída é uma `Oportunidade` com lista de razões textuais auditáveis e link para o Raio-X correspondente. Não há LLM aqui — a composição é determinística.

**`xai_explainer.py`** — Camada 4 (D11). Decomposição aditiva da taxa em drivers explicáveis (modelo "waterfall"):

- Para RF: `taxa_observada = curva_DI_base(prazo) + prêmio_prazo + prêmio_crédito(rating) + sentiment_30d + residual_emissor`.
- Para RV: `atratividade = múltiplo_setor + faixa_preço_normalizada + score_coordenador + sentiment + tamanho_normalizado`.

Curva DI base vem do BCB ao vivo via interpolação por prazo. Prêmio crédito vem da tabela calibrada contra ANBIMA secundário (decisão D12: substitui curadoria por tabela observável). Sentiment vem do `sentiment_analyzer` sobre janela de 30 dias de IPE + RSS do emissor (-1 a +1 qualitativo via Groq). Cada driver expõe sua própria confiança individual; o waterfall final agrega via mínimo (confiança mais fraca puxa o conjunto para baixo).

**`comparator.py`** — Comparador head-to-head legado para RF (preservado por compatibilidade). `comparar_ofertas(a, b, cdi_anual, ipca_anual)` produz `ComparacaoOfertas` com: decomposição critério-a-critério, vencedor por critério com explicação curta, score ponderado A vs B em [0, 100], vencedor geral, síntese determinística substituível por LLM, recomendações por perfil (conservador e arrojado), e alerta de compatibilidade quando os tipos comparados são distintos (ex.: CRI vs Debênture).

### 2.4 Camada 4 — API e Agente

**FastAPI** (`backend/api/main.py`). Quinze endpoints REST organizados por bloco. Schemas Pydantic v2 com `response_model` em cada rota — request/response validados automaticamente, geração automática de Swagger UI em `/docs`. Política de erro padronizada: 503 quando fonte oficial cai (modo normal), 404 quando ID não existe, 400 quando filtro inválido, 200 com `fonte_macro: "mock_demo"` apenas em modo demo opt-in.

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

Há também endpoints utilitários expostos pelo app mas não promovidos no contrato público da UI: `/api/v1/market/secundario` (ANBIMA secundário), `/api/v1/market/cvm/ofertas` (visão bruta do R160), `/api/v1/news`, `/api/v1/macro/tesouro` — usados internamente em telas de diagnóstico e scripts de cobertura.

Caches em RAM nos handlers: `_OFERTAS_CACHE_CVM`, `_EMISSOES_FII_CACHE_CVM`, `_INFO_FII_CACHE`, com TTL de 15min. Caches em disco persistem TTL próprio do dataset (24h para CVM, 7 dias para Informe Mensal, 30 dias para CNAE, 6h para BCB). O endpoint admin força reset dos caches em RAM para o cenário em que um fix de schema/limit do conector entrou mas o backend está com o cache do código antigo.

**Agente conversacional** (`backend/agents/graph.py`). Implementado como loop ReAct LLM-driven sobre o tool calling nativo da Groq (API OpenAI-compatible). O fluxo de uma pergunta:

1. A pergunta do usuário entra com o `SYSTEM_PROMPT` (descreve o papel de analista do mercado de capitais brasileiro, regras de citação de fonte, formato de output, regras de rotulação para RV) e o schema JSON das 4 tools disponíveis.
2. O LLM (`meta-llama/llama-4-scout-17b-16e-instruct`) decide entre três caminhos:
   - Responder direto, sem chamar tool (perguntas conceituais como "o que é debênture incentivada?").
   - Chamar uma única tool (filtro específico).
   - Chamar várias tools em paralelo na mesma resposta (perguntas compostas como "vale a pena entrar em CRA agora?" → `macro_tool` + `screener_tool(tipo=CRA)`).
3. Cada tool call é executada, o resultado vira mensagem `role: "tool"` no histórico de mensagens, e o LLM é re-invocado para sintetizar a resposta final citando os dados retornados.
4. Limite de 5 iterações para evitar loop infinito.

```
User → LLM decide (com lista de tools no contexto)
        ↓
    chama 0+ tools → LLM responde
        ↑                  ↓
        └── loop ReAct ────┘
```

**As 4 tools** registradas via decorator `@tool` do `langchain_core`. Cada uma expõe schema Pydantic gerado automaticamente das type hints; o backend converte para o formato OpenAI tools (`{"type": "function", "function": {"name", "description", "parameters"}}`) e passa no campo `tools=[...]` da chamada `chat.completions.create`. Tools são unitariamente testáveis e reusáveis fora do contexto do agente.

| Tool | Fonte | Quando o LLM chama |
|---|---|---|
| `screener_tool` | CVM R160 + BCB + CNAE + extrações de prospecto (via `_ofertas_cvm()` que reaproveita o caminho do endpoint `/api/v1/market/screener`) | Pergunta pede ofertas RF filtradas por tipo, distribuidor, indexador, prazo, "quentes" |
| `compare_tool` | CVM R160 + BCB snapshot (`fetch_macro_snapshot()` para CDI/IPCA reais) | Pergunta cita 2 IDs de oferta (`CVM-NNNNN`) ou pede comparação explícita |
| `rv_tool` | CVM R160 + cadastro CVM + BRAPI + extrações de prospecto | Pergunta envolve emissor específico, ticker B3, operação RV |
| `macro_tool` | BCB SGS + BCB Olinda + BCB COPOM + IBGE + cronograma Tesouro | Pergunta envolve SELIC, IPCA, calendário macro, proximidade de eventos |

**Robustez contra falhas de tool calling.** Modelos Llama na Groq às vezes emitem o tool call em formato XML caseiro (`<function=NOME>{"arg":"30"}</function>`) ou JSON com prosa em torno (`Vou tentar: [{"name":...}]`), em vez do canal `tool_calls` nativo. Quando isso acontece, a Groq retorna `400 tool_use_failed` com o conteúdo bruto em `failed_generation`. O loop captura essa exceção e roda três fallbacks em sequência:

1. Parser de XML — regex sobre `<function=NOME>{...}</function>` extrai pares `(nome, args_json)`.
2. Parser de JSON — extração do primeiro `[...]` ou `{...}` balanceado no texto, mesmo com prosa antes/depois; aceita formato Scout `[{"name":..., "parameters":{...}}]` ou objeto solto.
3. Resposta de texto puro — quando o `failed_generation` é texto válido sem JSON/XML, retorna direto (Groq às vezes classifica erroneamente uma resposta válida).

Antes de executar a tool, aplica coerção de tipos contra o schema declarado: string `"30"` vira `int 30` quando o campo é `integer`; `"true"` vira `bool True`. O resultado da tool é injetado como mensagem `role: "user"` com prefixo `[Resultado das ferramentas que você tentou chamar:]`, e o loop segue. Resultado: a UI nunca recebe 503 por falha de formato do LLM.

**Política de modelos.** A solução usa dois modelos Groq fixos (síntese e agente) e um provider plugável para a extração, cada um escolhido para uma tarefa específica:

| Caso | Modelo | Por quê |
|---|---|---|
| Síntese textual, sentiment qualitativo de notícia, legendas do XAI | `llama-3.1-8b-instant` | Rápido (~150ms via LPU), free tier generoso (500k TPD), tamanho de saída ideal para 2-3 parágrafos |
| Tool calling do agente | `meta-llama/llama-4-scout-17b-16e-instruct` | Llama 4 focado em agentic, respeita o canal `tool_calls` nativo de forma mais consistente que os 3.x; quota separada |
| Extração estruturada de prospecto | `llama-3.3-70b-versatile` (default) ou `gemini-2.5-flash` (provider plugável) | Melhor cumprimento de schema Pydantic via `instructor` + JSON mode em texto técnico longo. A cobertura atual foi produzida em Gemini Flash: o free tier do Groq esgota ~9 prospectos/dia (TPD 100k), o Gemini cobre o backlog num passe (TPM ~1M) |

Variáveis de ambiente (espelho do `backend/.env.example`):

| Variável | Default | Obrigatório | Função |
|---|---|---|---|
| `GROQ_API_KEY` | — | sim | Chave do Groq (free tier sem cartão) |
| `GROQ_MODEL` | `llama-3.1-8b-instant` | não | Modelo de síntese textual |
| `GROQ_TOOL_MODEL` | `meta-llama/llama-4-scout-17b-16e-instruct` | não | Modelo do agente (tool calling) |
| `GROQ_EXTRACTION_MODEL` | `llama-3.3-70b-versatile` | não | Modelo de extração de prospecto |
| `EXTRACTION_PROVIDER` | `groq` | não | Toggle `groq` ou `gemini` na pipeline de extração |
| `GEMINI_API_KEY` | — | só se `EXTRACTION_PROVIDER=gemini` | Chave Google Gemini |
| `GEMINI_EXTRACTION_MODEL` | `gemini-2.5-flash` | não | Modelo Gemini de extração |
| `BRAPI_TOKEN` | — | não | Token BRAPI (sobe limite de 250 req/dia para 15k/mês) |
| `DEMO_MODE` | `0` | não | `1` habilita fallback de mock (com selo na UI) |

No frontend (`.env.local`):

| Variável | Default | Função |
|---|---|---|
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | URL base do backend FastAPI |

### 2.5 Camada 5 — Apresentação

**Next.js 16** com App Router e React 19. Server Components fazem fetch direto da API e entregam HTML hidratado; Client Components (`'use client'`) cuidam de interação (chat, filtros, modais). Sete itens no Sidebar (Dashboard, Screener, RV, FII, Raio-X, Co-Piloto, Relatório) + Compare e Raio-X RV acessíveis via deep link com query string (`?tipo=rv` ativa variante RV em `/raio-x`). Sem hierarquia entre RF/RV/FII no menu.

| # | Tela | Path | Camada de dados |
|---|---|---|---|
| 1 | Dashboard Macro | `/` | `GET /api/v1/market/insights` |
| 2 | Screener RF | `/screener` | `GET /api/v1/market/screener` |
| 3 | Renda Variável | `/renda-variavel` | `GET /api/v1/market/rv` |
| 4 | Raio-X RF (XAI) | `/raio-x?id=...&tipo=rf` | `GET /api/v1/offer/{id}/xai` |
| 5 | Raio-X RV (XAI) | `/raio-x?id=...&tipo=rv` | `GET /api/v1/offer-rv/{id}/xai` |
| 6 | Emissões FII | `/fiis/emissoes` | `GET /api/v1/market/emissoes-fii` |
| 7 | Comparador multi-tipo | `/compare?a=&b=&tipo=` | `GET /api/v1/compare` |
| 8 | Co-piloto | `/copiloto` | `POST /api/v1/chat` |
| 9 | Relatório | `/relatorio` | `GET /api/v1/relatorio` + `window.print()` para PDF |

**Componentes auditáveis compartilhados** (`src/components/`):

- `VerFonte.tsx` — popover plugado em cada número exibido. Mostra URL da fonte primária, data de coleta, tamanho da amostra, grau de confiança. Plugado em: KPIs do Dashboard (SELIC, IPCA, USD, Ibov), Raio-X RF e RV (taxa final + cada driver XAI), Compare (cada `CriterioScore` da tabela), Relatório (indicadores macro). Catálogo central em `src/lib/fontes.ts` (BCB SGS, CVM R160, CVM IPE, ANBIMA secundário, BRAPI, IBGE/COPOM, Prospecto).
- `SeloConfianca.tsx` — badge `alta`/`media`/`baixa` aplicado em cada `CriterioScore` retornado pelo backend.
- `ErroFonte.tsx` — banner amarelo renderizado quando o endpoint responde 503 com `fonte_indisponivel`.
- `SeloDemo.tsx` — selo persistente "DEMO MODE — dados sintéticos" exibido sempre que o payload contém `fonte: "mock_demo"`.
- `DisclaimerFooter.tsx` + `DisclaimerModal.tsx` — disclaimer regulatório (CVM Resoluções 19 e 20) com aceite via cookie de 1 ano + localStorage. Footer em `.no-print` para não poluir o PDF do relatório; disclaimer dedicado `.print-disclaimer` aparece no PDF exportado.

## 3. Métricas — formalização

Esta seção formaliza as métricas computadas pela camada 3, com fórmula explícita, fonte e regra de confiança. Implementação em `backend/core/scoring.py` (D13), `backend/core/anomaly.py` (D13.5), `backend/core/opportunity.py` (D14.5).

### 3.1 Variante RF — 8 critérios

| # | Critério | Fórmula | Banda de empate | Direção |
|---|---|---|---|---|
| 2.1 | TEA | `tea = to_tea(indexador, taxa, cdi, ipca)` — normaliza CDI%, IPCA+ e Prefixado para taxa nominal anual comparável | ±5 bps | maior = melhor |
| 2.2 | Score Oportunidade | Score composto (camada 3) em [0, 100] | <3 pontos | maior = melhor |
| 2.3 | Rating | `idx = RATING_ORDER[rating]` (AAA=0 … B=13) | exato | menor índice = melhor |
| 2.4 | Lastro (CRI/CRA) | `quality_score` do Lastro Decoder; `n/a` se nenhum dos dois é CRI/CRA | banda livre | maior = melhor |
| 2.5 | Prêmio primário↔secundário | `premio_bps = (tea_primario − tea_secundario) × 10000`; `n/a` se ambos sem referência secundária | <10 bps | maior = melhor |
| 2.6 | Urgência | `urgency = f(dias_até_fechamento, score_oferta)` em [0, 100] | <10 pontos | menor = melhor (mais tempo de decisão) |
| 2.7 | Valor mínimo | Valor em BRL | banda livre | menor = melhor (mais acessível) |
| 2.8 | Incentivo fiscal | Boolean: `tipo ∈ {"Debênture Incentivada", "LCI", "LCA"}` | exato | isento > tributado |

Agregação:
```
score_a = Σᵢ (peso_i × indicador_a_venceu_i) / Σᵢ peso_i_aplicável
```
Onde `indicador_a_venceu_i ∈ {1, 0.5, 0}` (vence, empate, perde) e `peso_i_aplicável = 0` para critérios `n/a`.

**Efeito da flag `taxa_estimada`** (D22h):

| `taxa_estimada` | Origem | Confiança | Selo UI |
|---|---|---|---|
| `False` | Prospecto extraído via pipeline (status OK do validador) | `alta` | "✔ prospecto · pg N" verde |
| `True` | Heurística por tipo + curva DI ao vivo | `baixa` | "ⓘ taxa estimada" amarelo |

### 3.2 Variante RV — 5 critérios base + 2 só em Follow-on

| # | Critério | Fórmula | Direção | Fonte |
|---|---|---|---|---|
| 3.1 | Tamanho normalizado | `score = 1 + 4 × percentile_rank(volume, dist. IPO/FO 24m)` | contextual | CVM R160 histórico |
| 3.2 | Score coordenador líder | `score = 1 + 4 × percentile_rank(vol_YTD_R160, dist. coordenadores)` | maior = melhor | R160 agregado por CNPJ |
| 3.3 | Amplitude da faixa de preço | `amplitude = (preco_max − preco_min) / midpoint` — bandas: <20% score 5, 20-40% score 3, >40% score 1 | menor = melhor (sinaliza convicção do banco) | Prospecto |
| 3.4 | Lock-up de controladores | Bandas: <90d score 1, 90-180d score 3, ≥180d score 5 | maior = melhor | Prospecto, seção "restrições à venda" |
| 3.5 | Excess return histórico do setor | `er = median(R_oferta(D+30) − R_setor(D+30))` para últimos 5 IPO/FO do mesmo setor B3; fallback IBOV total com `confianca: media` | maior = melhor | CVM R160 + BRAPI |
| 3.6a | Desconto vs tela D-1 (só FO) | `desconto = (preco_tela_D-1 − preco_midpoint) / preco_tela_D-1` — bandas: <0% score 1, 0-3% score 3, 3-8% score 5, >8% score 3 (sinal de socorro) | banda contextual | BRAPI + prospecto |
| 3.6b | Diluição (só FO) | `diluicao = qtd_ofertada / qtd_existente` — bandas: <15% score 5, 15-30% score 3, >30% score 1 | menor = melhor | Prospecto |

### 3.3 Variante Emissão FII — 5 critérios

| # | Critério | Fórmula | Banda | Fonte |
|---|---|---|---|---|
| 4.1 | Tamanho normalizado | `score = 1 + 4 × percentile_rank(volume_emissao, dist. FII 24m)` | sigmoide em torno da mediana (~R$300M) | CVM R160 histórico |
| 4.2 | Score gestora | `score = 0.5 × percentile_rank(vol_36m) + 0.3 × percentile_rank(n_emissoes_36m) + 0.2 × taxa_conclusao` | [0, 1] → [1, 5] | R160 por CNPJ, cache 90d |
| 4.3 | Taxa de administração | `score = 1 + 4 × (1 − percentile_rank(taxa_adm, dist. FII ativos))` — bandas: <0,8%a.a. score 5, 0,8-1,2% score 3, >1,2% score 1 | menor = melhor | Prospecto + Informe Mensal |
| 4.4 | Prêmio/desconto sobre VP | `delta = (preco_emissao − VP_cota) / VP_cota` — bandas: <−5% score 5, ±5% score 3, >+5% score 1 | desconto = melhor | BRAPI (preço atual) + Informe Mensal (VP) |
| 4.5 | Custos totais de distribuição | `custos = (taxa_estruturacao + taxa_distribuicao) / volume_total` — bandas: <3% score 5, 3-5% score 3, >5% score 1 | menor = melhor | Prospecto |

## 4. Política do LLM

O LLM é tratado como interpretador, não como fonte de números. Distinção rígida no código entre dois usos:

**O LLM é usado APENAS para:**

- Interpretação textual de números já calculados pelo `math_engine` ou pelo scoring.
- Síntese executiva (parágrafos do relatório analítico).
- Explicações textuais do XAI (legenda dos drivers, não os valores).
- Contextualização macro/notícias.
- Decisão de tool calling no co-piloto conversacional.
- Score qualitativo de sentiment de notícia em [-1, +1] — única saída numérica permitida ao LLM, e mesmo assim qualitativa (não monetária).
- Extração estruturada de prospecto via `instructor` + Pydantic schema (e mesmo aqui, gate de validação rejeita ranges absurdos antes de aceitar).

**O LLM NUNCA pode gerar:**

- Preços, taxas, curvas, spreads, prêmios.
- Volumes, market caps, P/L, DY, P/VP.
- Qualquer métrica quantitativa que afete decisão de investimento.

Todos esses números vêm do `math_engine` sobre dados das fontes reais. O LLM recebe os números prontos e produz a interpretação textual sobre eles. Em extração de prospecto, o LLM extrai o número do PDF mas o `prospecto_validador` rejeita ranges fora do esperado antes de aceitar.

## 5. Compliance e rastreabilidade

### 5.1 Disclaimer regulatório

Texto fundamentado nas CVM Resoluções 19 (consultoria) e 20 (análise de valor mobiliário):

> Material de caráter exclusivamente informativo, elaborado para fins ilustrativos. Não constitui recomendação de investimento, análise de valor mobiliário (CVM Resolução 20) ou consultoria (CVM Resolução 19). Investimentos em ofertas primárias envolvem riscos de crédito, liquidez e prazo. Consulte sempre o prospecto da oferta e seu assessor de investimentos antes de decidir.

Aplicação:
- Modal de aceite no primeiro acesso ao sistema, cookie de 1 ano + localStorage.
- Rodapé fixo em todas as páginas (classe `.no-print` para não poluir o PDF).
- Disclaimer dedicado em PDFs exportados (`.print-disclaimer` aparece só na impressão).

### 5.2 "Ver fonte" em cada número

Cada número exibido na UI tem um botão "Ver fonte" que mostra:

- URL da fonte primária.
- Data e hora de coleta.
- Data de referência do dado (quando aplicável).
- Tamanho da amostra (para métricas derivadas).
- Grau de confiança (`alta`/`media`/`baixa`).

Implementação via `src/components/VerFonte.tsx` + catálogo central `src/lib/fontes.ts` + helper `fonteDaUrl(url, extra)` que reidrata o `CriterioScore.fonte_url` vindo do backend.

## 6. Estrutura do projeto

```
case/
├── README.md                          # Introdução + setup
├── docs/
│   ├── SOLUCAO_TECNICA.md             # Este documento
│   └── ROADMAP.md                     # Passos futuros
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
│   ├── components/                    # ErroFonte, VerFonte, SeloConfianca, DisclaimerModal, etc.
│   ├── data/mockData.ts               # Fixture (modo demo opt-in)
│   └── lib/                           # api.ts, fontes.ts, disclaimer.ts, demoMode.ts
│
├── backend/
│   ├── api/main.py                    # FastAPI app, 15 endpoints
│   ├── core/                          # scoring, anomaly, opportunity, math_engine,
│   │                                  # cvm_to_oferta, cvm_to_emissao_fii, comparator,
│   │                                  # relatorio, pdf_extractor, prospecto_pipeline,
│   │                                  # prospecto_schemas, prospecto_validador
│   ├── ml/                            # llm_client (Groq wrapper), xai_explainer, sentiment_analyzer,
│   │                                  # extraction_client (instructor + Groq 70B / Gemini Flash)
│   ├── agents/
│   │   ├── graph.py                   # Loop ReAct LLM-driven
│   │   ├── state.py                   # AgentState (LangGraph)
│   │   └── tools/                     # screener_tool, compare_tool, rv_tool, macro_tool
│   ├── ingestion/
│   │   ├── connectors/                # cvm, cvm_fii, cad_cia_aberta, secundario, tesouro,
│   │   │                              # cnpj, prospecto_discovery, pdf_downloader
│   │   ├── macro/                     # bcb, brapi, calendar
│   │   └── news/                      # collector (RSS), ipe (CVM)
│   ├── data/
│   │   ├── database.py                # Engine + session SQLAlchemy
│   │   ├── models_db.py               # ORM declarativo (ProspectoPDF, ProspectoExtracao)
│   │   ├── repos.py                   # Repository pattern com upsert idempotente
│   │   ├── init_db.py                 # CLI: cria/recria schema
│   │   ├── case.db                    # SQLite (gitignored)
│   │   ├── pdfs/                      # PDFs extraídos por sha256 (gitignored)
│   │   ├── cobertura/                 # CSVs de batch (gitignored)
│   │   └── cache/                     # Caches em disco (gitignored)
│   └── tests/                         # 433 testes pytest
│
└── scripts/                           # baixar_prospectos.py, extrair_batch.py, spike_ipe_coverage.py
```

## 7. Limitações declaradas

| Limitação | Mitigação |
|---|---|
| Dependência de APIs públicas (CVM, BACEN, ANBIMA, BRAPI, Groq) | HTTP 503 com banner `ErroFonte` em vez de fallback silencioso de mock |
| Cobertura parcial de RV (~33 ofertas R160 ativas) | Sem book-building privado; declarado na UI |
| Ausência de dados institucionais privados (Bloomberg, Refinitiv) | Solução opera 100% em fontes públicas; declarado |
| `anomaly.py` usa regras estatísticas + thresholds, não ML supervisionado | Amostra brasileira (IPO N < 20/ano) inviabiliza ML; cada métrica derivada expõe `amostra` e `confianca`; anomalias em `confianca: baixa` marcadas "indicativa, não acionável" |
| Cotação FII no paywall BRAPI desde 22/05/2026 | UI trata `cotacao_atual: null` como opcional; VP da cota vem do Informe Mensal CVM e alimenta o critério "Prêmio/desconto vs VP" do scoring |
| R160 não publica taxa/indexador/prazo de RF | Pipeline de prospecto extrai os termos; ausência → caminho heurístico (estimativa por tipo + curva DI) com selo `taxa_estimada` propagado até a UI |
| Cobertura de extração: 21 ofertas com taxa real do PDF hoje (10 RF + 11 FII, 0 RV) | Dos 202 documentos R160 baixados, só 32 são prospectos com termos econômicos (o resto é anúncio de início, sem taxa); o seletor de páginas por regex barra ~23 prospectos válidos — gargalo atual é o recall do localizador, não a cota do LLM. Demais ofertas caem no caminho heurístico com selo `taxa_estimada`. Migração para Gemini (TPM ~1M) permite alimentar o PDF inteiro e dispensar o pré-corte por regex |
| Taxa adm de FII via proxy (`Taxa_Adm_Pagar/PL × 12`) | Calibrada empiricamente (p50 = 0,60%a.a. bate com a faixa real do mercado); banner explicativo na tela de emissões FII |
| Colinearidade entre critérios (tamanho ↔ score coordenador; gestora FII ↔ custos) | Pesos escolhidos manualmente reconhecendo a colinearidade; refinamento via PCA + ajuste de pesos fica para v1 quando N ≥ 50 por tipo |
| Amostra pequena em métricas RV (Z-score com N < 20 carrega ruído) | Cada métrica derivada expõe `amostra` e `confianca` no payload; `SeloConfianca` na UI propaga o grau |
| Llama na Groq às vezes emite tool calls fora do canal nativo | Fallback parseia `failed_generation` em 3 formatos (XML, JSON array, JSON object embutido em texto), coerciona tipos contra schema e executa manualmente |
| BRAPI free tier: 250 req/dia | Cache TTL 5min mitiga; em demo intensivo pode atingir o limite |
| Discovery de prospecto via SRE não cobre 100% | 3 vias paralelas ranqueadas (endereço do emissor, SRE REST, cadastro CVMWeb FII); cobertura empírica 90% no slice ativo |
