# Tarefas até 28/05/2026

> **v4 — 10/05/2026** (fim de tarde): decisão final sobre fontes de dados.
> B3 oficial fica como evolução futura (custo de integração vs prazo TAPI).
> BRAPI volta como fonte de **benchmark/cotação** apenas (não regulatório).
> Substitui v3.
>
> Convenção: ✅ feito · 🟡 existe mas precisa refazer · 🔴 falta criar · ❌ cortado do escopo.

---

## Sumário do reescopo final

- **Foco 100% TAPI: ofertas primárias.** RF privada (debêntures, CRI, CRA, FIDC, NC, LF) + RV primária (IPO, Follow-on, BDR) + emissões primárias de FII.
- **Ativos listados saem do escopo.** Não há vitrine/screener amplo de ações ou FIIs listados. Dados de listado entram apenas como **benchmark/contexto** (cotação atual de empresa em follow-on, Ibov no termômetro, comparação com secundário).
- **Fontes regulatórias (institucionais):** CVM (R160 + IPE) + ANBIMA + Banco Central. Estes são os dados oficiais que sustentam ofertas, taxas, curvas e macro.
- **BRAPI = benchmark/cotação apenas** (papel restrito): cotação de ações em follow-on, Ibovespa no termômetro, enriquecimento visual. NUNCA usado para dado regulatório (prospectos, taxas oficiais de oferta, documentos primários).
- **B3 integração oficial: fora desta versão.** Custo (API institucional restrita, parser de PDF do boletim, formato fixed-width COTAHIST) incompatível com o prazo TAPI. Documentado como evolução futura.
- **Coordenador líder + sindicato** vira coluna/bloco de destaque em RF e RV.
- **PDF analítico promovido a P0** (era P1). Export via `window.print()` + CSS print, página `/relatorio`.

### Política do LLM (Groq `llama-3.1-8b-instant`)

> **Mudança 15/05/2026**: trocado Ollama local (`qwen2.5-coder:7b`) por Groq API hospedada. Motivo: cold-start de ~20-30s do Ollama deixava o `/xai` pendurado e a UX da Raio-X travada. Groq tem free tier sem cartão, latência ~150ms (LPU) e API OpenAI-compatible. Configuração: `GROQ_API_KEY` em `backend/.env` (chave em https://console.groq.com/keys); modelo via `GROQ_MODEL` (default `llama-3.1-8b-instant`; alternativa `llama-3.3-70b-versatile` para qualidade superior).

**O LLM é usado APENAS para:**
- Interpretação textual de números calculados
- Síntese executiva (parágrafos do relatório)
- Explicações textuais do XAI (legenda dos drivers, não os valores)
- Contextualização macro/notícias
- Copiloto conversacional
- Score **qualitativo** de sentiment de notícia (-1 a +1)

**O LLM NUNCA pode gerar:**
- Preços, taxas, curvas, spreads, prêmios
- Volumes, market caps, P/L, DY, P/VP
- Qualquer métrica quantitativa que afete decisão de investimento

Todos esses números vêm de `math_engine` aplicado sobre dados das fontes reais (CVM, BACEN, ANBIMA, BRAPI como benchmark). O LLM recebe os números prontos e produz a interpretação textual sobre eles.

### Política de fontes / mocks

- **Fluxo principal = dados reais**, nunca `mock_data.py` como fonte primária.
- **Modo demo offline (opt-in)** pode usar mocks para garantir apresentação quando APIs públicas falham. Quando ativo, exibir selo visível **"DEMO MODE — dados sintéticos"** em todas as páginas.
- Em modo normal, se uma fonte cai, exibir "Fonte X indisponível" (banner de erro) em vez de maquiar com mock.

---

## 0. Decisões — RESOLVIDAS em 10/05

| Tema | Decisão |
|---|---|
| ~~Listas curadas de ações para o screener~~ | ❌ N/A — screener de listados cortado |
| ~~Listas curadas de FIIs para o screener~~ | ❌ N/A — vitrine de FIIs cortada |
| ~~CVM ITR/DFP integração~~ | ❌ N/A — sem screener de listados, P/L/ROE só se vier curado no prospecto |
| Sentiment analyzer | ✅ Groq `llama-3.1-8b-instant` (migrado de Ollama em 15/05 — ver "Política do LLM"). `GROQ_API_KEY` em `backend/.env`. |
| BRAPI vs B3 oficial | ✅ BRAPI mantido como benchmark; B3 oficial fora desta versão (custo vs prazo TAPI). Reversão do D1 manhã feita em 10/05 tarde. |
| Política de fallback | ✅ Sem mock silencioso — falha exibida; modo demo opt-in via `DEMO_MODE` |
| Pipeline pesado de prospecto (PDF→LLM) | ❌ Cortado — curadoria manual atende o prazo |
| Nota de resposta ao `_docs/parecer_assessor_senior.md` | ✅ Adicionar nota datada (10/05) ao final do parecer com o que foi incorporado |
| Critérios das variantes do comparator (IPO×IPO, EmissãoFII×EmissãoFII) | ✅ **D12 fechou em 14/05** — critérios v2 inteiramente derivados de distribuições observáveis (sem tabela curada). 6 critérios para IPO/FO, 5 para Emissão FII. Pesos, fórmulas e fontes em [`manual_metricas_ofertas_primarias.md`](manual_metricas_ofertas_primarias.md). Reposicionamento estratégico: o projeto deixa de ser "comparador de ofertas" e passa a ser **motor auditável de detecção contextual de desvios de precificação em ofertas primárias** — combinando scoring estrutural + detection layer + contextualização IA. |
| **DY (Dividend Yield) no comparador de FII Emissão** | ❌ **Decisão 19/05 — adiado para v1**. Os 5 critérios atuais (`tamanho`, `score gestora`, `taxa adm`, `prêmio/desconto VP`, `custos`) ficam como base estável da v0. O DY 12m histórico que avaliamos adicionar como 6º critério informativo (`confianca: media`) **não** entra agora: (a) requer fonte externa (fundsexplorer/status_invest) fora do pipeline auditável CVM+BCB+ANBIMA — viola a regra "tudo que pode ser real, real e oficial"; (b) o Informe Mensal Estruturado da CVM publica `Percentual_Dividend_Yield_Mes`, mas a janela ainda é curta no v0 (1-5 meses por fundo) — DY 12m fica mais robusto quando tivermos histórico 2025+2026 inteiro. DY **projetado** pós-emissão continua dependendo de prospecto PDF (v1). |

---

## 1. Backend — Ingestão (Camada 1)

### Conectores existentes — manter
- ✅ `backend/ingestion/connectors/cvm.py` — Sistema de Ofertas (CVM 160) RF + RV. **Fonte regulatória primária.**
- ✅ `backend/ingestion/connectors/secundario.py` — ANBIMA debêntures secundário (benchmark, não oferta).
- ✅ `backend/ingestion/connectors/tesouro.py` — Tesouro Transparente (benchmark de curva, não oferta).
- ✅ `backend/ingestion/macro/bcb.py` — SGS BACEN. **Fonte macro primária.**
- ✅ `backend/ingestion/macro/brapi.py` — BRAPI (Ibov + cotações de ações). **Benchmark/cotação apenas** — tier free 250 req/dia + cache TTL 5min. Restaurado em 10/05 após reversão do D1 manhã.
- ✅ `backend/ingestion/news/collector.py` — RSS.

### A refazer
- ✅ `backend/ingestion/macro/bcb.py` (D4) — Focus IPCA migrou de SGS 4188 (heurística frágil `if valor >= 2.0`) para Olinda `ExpectativasMercadoTop5Anuais`; IPCA 12m acumulado passou a usar SGS 4427 consolidado pelo BCB (fallback de composição via 433 mantido). Recomendação §1.1 do parecer sênior atendida.

### A criar (P1)
- ✅ `backend/ingestion/news/ipe.py` — CVM IPE/Fato Relevante como feed prioritário (D8).
  - Endpoint: `dados.cvm.gov.br/dados/CIA_ABERTA/DOC/IPE/DADOS/ipe_cia_aberta_2026.csv`.
  - Output unificado com o RSS collector (mesma interface `Noticia`, fonte `"CVM IPE"`).
  - Cache em disco TTL 6h; filtra categorias de notícia (Fato Relevante, Comunicado ao Mercado, Avisos).
- ✅ `backend/ingestion/macro/calendar.py` — calendário macro real (D9-D10).
  - COPOM: `bcb.gov.br/api/conteudo/app/copom/calendariocopom` (JSON `{conteudo:[...]}`).
  - IPCA IBGE: `servicodados.ibge.gov.br/api/v3/calendario?produto=9258` (IPCA cheio + IPCA-15).
  - Leilões Tesouro: snapshot do cronograma anual 2026 (`_CRONOGRAMA_TESOURO_2026`, válido até 30/07/2026 — vencendo, loga aviso). API CKAN do TN tem URLs de resource instáveis; snapshot é a opção pragmática para o prazo TAPI.
  - `fetch_eventos_proximos(dias=30)` agrega as 3 fontes, cada uma falha independente, ordena por (data, relevância). Cache disco TTL 24h.
  - Integrado em `/api/v1/market/insights` e `/api/v1/report`: override de `cenario.eventos_proximos` quando lista real é não-vazia; em modo demo mantém mock. Best-effort (não 503).
- ✅ `news/collector.py` — dedupe por similaridade de título via `difflib.SequenceMatcher` ratio ≥ 0.85 (Levenshtein-like, stdlib) + `score_match_emissor` ponderado (título 0.6 + resumo 0.3 + `emissores_match` 0.1) substituindo o substring boolean. Em duplicatas, prioridade `CVM IPE > Brazil Journal > InfoMoney > G1`. (D8)

### Cortado / adiado
- ❌ ~~`backend/ingestion/connectors/b3.py` (boletim D-1 oficial)~~ — esqueleto criado e descartado em 10/05 (decisão final: custo vs prazo TAPI). Documentado como evolução futura.
- ❌ ~~`backend/ingestion/connectors/cvm_fii.py` (Informe Mensal/Trimestral de FII)~~ — era para vitrine de FIIs listados; sem essa página, não é necessário.

---

## 2. Backend — Domain Core (Camada 3)

### Compartilhado — mantém
- ✅ `backend/core/math_engine.py` — TEA + DU/DC.
- ✅ `backend/core/comparator.py` — variante RF×RF com 8 critérios.
- ✅ `backend/core/relatorio.py` — geração de relatório.
- ✅ `backend/core/mock_data.py` — fixtures explícitas (não usadas como fallback).
- ✅ `backend/core/models.py` — schemas Pydantic.

### A refazer / estender — Refactor em 3 camadas (D13/D13.5/D14.5)

A v4 explicitou que `comparator.py` mistura conceitualmente "qualidade comparável" e "oportunidade/anomalia". Em D12 ficou decidido separar formalmente em três camadas + a camada existente de contextualização IA:

| Camada | Arquivo | Pergunta respondida |
|--------|---------|--------------------|
| 1. Scoring estrutural | `core/scoring.py` (refactor de `comparator.py`) | "quão sólida e comparável é a oferta?" |
| 2. Detection layer | `core/anomaly.py` (**novo**) | "esta oferta foge do esperado dadas as features observáveis?" |
| 3. Composição/Oportunidade | `core/opportunity.py` (**novo**) | "isto vale atenção do assessor?" |
| 4. Contextualização IA | `ml/xai_explainer.py` (já existe) | "por quê?" |

#### Camada 1 — `core/scoring.py` (D13)

Refactor de `comparator.py` com variantes para ofertas primárias. Critérios v2 **inteiramente derivados de distribuições observáveis** — sem tabela curada (decisão D12, ver [`manual_metricas_ofertas_primarias.md`](manual_metricas_ofertas_primarias.md)):

- **IPO/Follow-on × IPO/Follow-on** (6 critérios): tamanho normalizado por percentil, score coordenador líder via volume YTD agregado por CNPJ (R160 12m), amplitude da faixa de preço, lock-up controladores, excess return histórico do setor (R_oferta(D+30) − R_setor(D+30); fallback Ibov), desconto vs tela / diluição (só Follow-on).
- **EmissãoFII × EmissãoFII** (5 critérios — IFIX segmentado **cortado em D12** por inviabilidade de fonte sem curadoria): tamanho normalizado, score gestora derivado (vol 36m + n_emissões + taxa de conclusão), taxa de administração percentilizada, prêmio/desconto sobre VP atual, custos totais de distribuição.
- API: `comparar_ofertas(a, b, tipo: Literal["rf","rv","fii_emissao"], ...)`.

**Contrato do payload por critério** (parte do D13, não anexo):
```json
{"criterio": "...", "valor": ..., "expressao": "...",
 "fonte_url": "...", "data_coleta": "...",
 "amostra": <int>, "confianca": "baixa|media|alta"}
```

Regra de `confianca`:
- `baixa`: N < 5 ou janela < 90d
- `media`: 5 ≤ N < 20
- `alta`: N ≥ 20

Score coordenador/gestora usa **degradação consciente**: janela viva do R160 + cache 90d (decisão D12). Confiança = f(amostra, recência, cobertura). Não é "esticar o conector" — é tornar a degradação explícita no payload.

#### Camada 2 — `core/anomaly.py` (D13.5, ½ dia)

**Implementação inicial baseada em regras estatísticas simples e thresholds auditáveis.** Sem ML pesado, sem promessa de sofisticação que o prazo TAPI não comporta.

- **Detector 1 — Residual XAI anômalo**: z-score do `residual_emissor` (da decomposição em `xai_explainer.explain_oferta_rf`) contra distribuição de residuais do mesmo rating. Threshold |z| ≥ 2.
- **Detector 2 — Spread vs média por tipo**: z-score do spread vs benchmark contra distribuição do mesmo `tipo` (CRI, CRA, Debênture, NC, LF). Threshold |z| ≥ 2.
- **Detector 3 — Prêmio sobre secundário top decil**: só se sobrar tempo. Distribuição já vem do conector ANBIMA secundário.

Output: lista de `AnomalyFlag(criterio, valor, z_score, magnitude, confianca)`. Anomalias em critérios `confianca: baixa` são marcadas como "indicativa, não acionável" — *overfitting narrativo bloqueado por construção*.

#### Camada 3 — `core/opportunity.py` (D14.5, ½ dia)

Arquivo fino (~50 linhas) que combina scoring + anomaly:

```
oportunidade = anomaly_flag AND (score_qualidade ≥ mediana_tipo
                                 OR residual_anomalo_é_explicável)
```

Captura o ponto: *nem toda anomalia é oportunidade; nem toda oportunidade vem de score alto.* Output alimenta a seção "Anomalias detectadas" do PDF analítico (já planejada em [linha 184](#5-frontend--páginas-app-router)).

#### Models (D14)

- 🟡 `backend/core/models.py` — adicionar:
  - `class CoordenadorSindicato(BaseModel)` — `lider: str`, `demais: list[str]`, `cnpj_lider: str | None`.
  - Adicionar campo `coordenadores: CoordenadorSindicato` em `Oferta` e `OfertaRV` (extrair do CVM).
  - Adicionar `class EmissaoFII(BaseModel)` se houver dataset disponível na CVM.
  - Adicionar `Literal` para `TipoComparacao = "rf" | "rv" | "fii_emissao"`.
  - Adicionar `class CriterioScore(BaseModel)` com o contrato do payload acima.
  - Adicionar `class AnomalyFlag(BaseModel)`.

### Reorganização (P2 — opcional)
- 🟡 Mover lógica de lastro decoder (se existir solta no `mock_data.py`) para `backend/core/rf/lastro_decoder.py`.
- 🟡 Mover lógica de primário↔secundário para `backend/core/rf/primario_secundario.py`.

### Cortado
- ❌ ~~`backend/core/equity/__init__.py` + `equity_metrics.py` + `equity_scorer.py`~~ — era para screener de ações listadas.
- ❌ ~~`backend/core/fii/__init__.py` + `fii_metrics.py` + `fii_scorer.py`~~ — era para vitrine de FIIs listados.

---

## 3. Backend — ML / XAI

> **Separação estrita** (ver "Política do LLM" no topo): drivers numéricos = `math_engine` sobre dados reais. Texto explicativo = LLM remoto (Groq `llama-3.1-8b-instant`, ex-Ollama — migrado em 15/05).
>
> Hoje `mock_data.gerar_xai_drivers()` retorna **valores fictícios** — isso é o que precisa virar cálculo real (math_engine + fontes), **não** chamada LLM. Já `gerar_sintetica_llm()` retorna **string** determinística e essa sim é substituída pelo LLM (Groq).

- ✅ `backend/ml/__init__.py`
- 🟡 `backend/ml/xai_explainer.py` (D11):
  - ✅ `explain_oferta_rf(oferta, cdi_anual, ipca_anual, sentiment)` — decomposição aditiva da TEA via `math_engine`: curva DI base (BCB), prêmio prazo (heurística capada), prêmio crédito (tabela por rating), sentiment 30d (driver opcional, conversão qualitativa→pp), residual emissor (fecha a soma). Explicações determinísticas. LLM (Groq) só atua na síntese livre `sintetica_llm` do endpoint (já existia).
  - ✅ `explain_oferta_rf_com_sentiment(oferta, cdi_anual, ipca_anual)` — wrapper que busca `sentiment_emissor_30d` antes; resiliente a falha do agregador.
  - ✅ `explain_oferta_rv(oferta_rv)` — D15 fechado: 5 drivers (múltiplo setor, faixa de preço, qualidade coordenador, sentiment, tamanho normalizado) + wrapper `explain_oferta_rv_com_sentiment`. Endpoint `/api/v1/offer/rv/{id}/xai` plugado. 16 testes em `test_xai_rv.py`.
  - ❌ `explain_emissao_fii(emissao)` — sem dataset CVM público; fora do escopo.
- ✅ `backend/ml/sentiment_analyzer.py` (D11) — renomeado de `sentiment.py`. Mantém `enriquecer_noticias` (best-effort com cache LRU por URL) e adiciona `sentiment_emissor_30d` (agregação ponderada por recência da janela 30d, usada como driver no XAI). Score qualitativo via Groq `llama-3.1-8b-instant`; único output numérico permitido ao LLM.
- ✅ `backend/ml/llm_client.py` — wrapper único do LLM remoto (Groq SDK), singleton via `lru_cache`. Erro: `LLMUnavailable` (alias `OllamaUnavailable` mantido para compat). `score_sentiment` parseia número defensivo (clamp [-1,+1]). **Antes 15/05**: `langchain-ollama` ChatOllama com `qwen2.5-coder:7b` — migrado por cold-start de 20-30s do Ollama travar o `/xai`.

---

## 4. Backend — API & Agentes (Camada 4)

### Endpoints
Como o screener de listados foi cortado, **não é necessário segregar endpoints** por tipo (rf/rv/fii). Os endpoints atuais cobrem ofertas primárias. Mudanças mínimas:

- 🟡 `backend/api/main.py`:
  - Em modo normal: `503` em vez de fallback mock quando `fetch_macro_snapshot()`, `fetch_cotacao_d1()` ou Groq falham. Resposta JSON deve incluir `{"erro": "...", "fonte_indisponivel": "B3"}` para a UI renderizar banner.
  - Em modo demo (header `X-Demo-Mode: 1` ou env `DEMO_MODE=1`): aceitar fallback para `mock_data.py` mas **sempre marcar `fonte: "mock_demo"`** no response.
  - Adicionar parâmetro `?tipo=rf|rv` em `/api/v1/compare` quando comparator multi-tipo estiver pronto.
  - Atualizar docstring de `/api/v1/market/insights` (já feito em D1: B3 D-1 no termômetro).

### Tools LangGraph
- ✅ `backend/agents/tools/screener_tool.py` (RF) — mantém.
- ✅ `backend/agents/tools/compare_tool.py` (RF) — estender para multi-tipo após D12.
- 🔴 `backend/agents/tools/news_rag_tool.py` — pgvector + cita IPE (após CVM IPE conector estar pronto). (P1)
- 🔴 `backend/agents/tools/macro_calendar_tool.py` — usa `macro/calendar.py` novo. (P1)
- 🔴 `backend/agents/tools/lastro_tool.py`, `primario_secundario_tool.py` — extrair do `main.py` para tool reusável. (P2)
- 🔴 `backend/agents/tools/xai_oferta_tool.py` — wrapper sobre `xai_explainer.py`.

### Cortado
- ❌ ~~`screener_acao_tool.py`, `screener_fii_tool.py`~~
- ❌ ~~`equity_metrics_tool.py`, `fii_metrics_tool.py`~~

### Router
- 🟡 `backend/agents/graph.py` — manter classificação por intenção; não precisa de bloco RF/RV/FII separado.

---

## 5. Frontend — Páginas (App Router)

### Existentes — manter
- ✅ `app/layout.tsx`, `app/page.tsx` (Dashboard), `app/copiloto/page.tsx`.
- ✅ `app/screener/page.tsx` — screener RF de ofertas primárias.
- ✅ `app/raio-x/page.tsx` — Raio-X RF de uma oferta primária.
- ✅ `app/compare/page.tsx` — Compare head-to-head RF×RF.
- ✅ `app/renda-variavel/page.tsx` — ofertas primárias RV (IPO/Follow-on/BDR). **Não vira screener de listadas.**

### A refazer (P0)
- 🟡 `app/relatorio/page.tsx` — **PROMOVIDO P0**. Estrutura final:
  - **Resumo executivo** (síntese Ollama)
  - **Panorama macro** (termômetro + curva DI + eventos próximos)
  - **Top ofertas primárias** (RF + RV ordenadas por score)
  - **Anomalias / oportunidades** (anomalias detectadas no screener)
  - **Notícias relacionadas** (filtradas por emissor com oferta viva)
  - **Síntese interpretativa do agente** (Ollama, longa)
  - **Fontes utilizadas + disclaimer regulatório CVM Res. 19/20**
  - Export: botão "Imprimir / Salvar PDF" → `window.print()` + CSS `@media print`.
- ✅ `app/raio-x/page.tsx` — D15 fechado via router fino sob `Suspense` + filho `_RaioXRV.tsx` (não virou rota dinâmica `[id]` — `?id=&tipo=rf|rv` cobre o caso sem mudar a URL):
  - `?tipo=rf` (default) → layout RF (taxa final, waterfall pp, histórico 12m).
  - `?tipo=rv` → header com tipo + faixa de preço; Waterfall em pontos de atratividade (0-100); cards-âncora (volume, setor, status); coordenador líder + sindicato. Compatível com selo de confiança e VerFonte por driver.
- ✅ `app/compare/page.tsx` — aceita `?tipo=rf|rv|fii_emissao` e renderiza tabela de critérios apropriada (D16 commit `933c4db` para RF/RV; D20 commit `491e2fd` para FII).
- ✅ `app/fiis/emissoes/page.tsx` (**D20, 19/05**) — listagem de emissões primárias de FII com badge "● CVM R160 REAL", banner sobre a proxy da taxa adm, KPIs (emissões ativas / volume total / listados), checkbox de seleção (máx 2) e deep-link para `/compare?tipo=fii_emissao`. Entrada "🏢 Emissões FII" no Sidebar.
- 🟡 `app/renda-variavel/page.tsx` — trocar para B3 D-1 (cotação atual da empresa em follow-on como benchmark) e adicionar destaque visual no Coordenador Líder.

### Cortado / reescopado
- ❌ ~~`app/fiis/page.tsx`~~ (vitrine de FIIs listados — fora do escopo)
- ✅ **Entrada "Emissões FII" no Sidebar voltou em D20** — *não* é vitrine de listados, é listagem de **emissões primárias** com fonte regulatória (R160 Anexo C + Informe Mensal), alinhada ao escopo TAPI.

### A criar
- ✅ `src/components/ErroFonte.tsx` — banner reutilizável com `propsDoErro(err)` derivado de `ApiError` (status + `fonte_indisponivel` + dica + retry opcional). Plugado em dashboard, screener, compare, raio-x RF/RV, renda-variável, fiis/emissoes e relatório.
- ✅ `src/components/SeloDemo.tsx` — selo "DEMO MODE — dados sintéticos" exibido quando `X-Demo-Mode` ativo.
- ✅ Print layout — implementado via `@media print` em `app/globals.css` (page A4, page-break-inside avoid, classes `.no-print`, `.print-card`, esconde sidebar/nav/buttons). Abordagem class-based em vez de wrapper component — mais limpa e composável.
- ✅ `src/components/EstadoTabela.tsx` (D21) — `SkeletonTabela` (shimmer animado) + `EmptyTabela` (mensagem + ícone + CTA opcional). Plugado em Screener, Emissões FII e Renda Variável.

---

## 6. Frontend — Tipos e API client

- 🟡 `src/data/mockData.ts`:
  - Adicionar `interface CoordenadorSindicato { lider, demais, cnpj_lider? }`.
  - Adicionar `coordenadores` em `Oferta` e `OfertaRV`.
  - Manter mocks como **fixtures explícitas** (uso em testes/storybook), nunca como fallback de UI.
- 🟡 `src/lib/api.ts`:
  - `fetchRelatorio()` deve receber `tipo?: "rf"|"rv"` e gerar PDF-ready.
  - `fetchCompare(a, b, tipo)` quando comparator multi-tipo chegar.
  - **Política sem-mock**: ao receber 503, propagar erro para a UI (não retornar mock).

### Cortado
- ❌ ~~`interface Acao`, `interface FII` (listados)~~
- ❌ ~~`fetchAcoes`, `fetchAcao`, `fetchAcaoXai`, `fetchFiis`, `fetchFii`, `fetchFiiXai`~~

---

## 7. Tests

- ✅ `backend/tests/test_math_engine.py`.
- ✅ `backend/tests/test_comparator.py` — estender com variantes IPO×IPO e EmissãoFII×EmissãoFII após critérios decididos.
- 🔴 `backend/tests/test_b3_connector.py` — validar formato D-1, cache, retry, ausência de fallback silencioso.
- 🔴 `backend/tests/test_llm_client.py` — wrapper Ollama com mock de `httpx` (não é fallback — é mock de teste, OK).
- 🔴 `backend/tests/test_relatorio_pdf.py` — gerar relatório, validar que síntese veio do Ollama (não do template), checar estrutura.

### Cortado
- ❌ ~~`test_equity_metrics.py`, `test_fii_metrics.py`~~

---

## 8. Compliance / Polish (P2)

- ✅ Disclaimer regulatório fixo em todo rodapé (CVM Res. 19/20). Texto no parecer do assessor sênior, seção 2.3. (D17)
- ✅ Modal de disclaimer no primeiro acesso (cookie de aceite). (D17)
- ✅ Botão "ver fonte" em **cada número exibido** — popover com URL primária + data de coleta + amostra + confiança. (D18)
  - `src/components/VerFonte.tsx` (popover reutilizável: ícone (i) + click-outside + Esc + selo `confianca`).
  - `src/lib/fontes.ts` — catálogo central (BCB SGS, CVM R160, CVM IPE, ANBIMA secundário, BRAPI, IBGE/COPOM, Prospecto) + helper `fonteDaUrl(url, extra)` que reidrata o `CriterioScore.fonte_url` vindo do backend.
  - Plugado em: Dashboard KPIs (SELIC/IPCA/USD/Ibov via `Metric.fonte`), Raio-X RF (taxa final + cada driver XAI mapeado pra sua fonte), Raio-X RV (atratividade + drivers), Compare (cada `CriterioScore` na tabela), Relatório (indicadores macro do §1 via `Indicador.fonte`).
  - Botão escondido na impressão (`.no-print`); popover não polui o PDF gerado pelo `/relatorio`.
- ✅ Loading skeletons nas tabelas pesadas (D21) — `SkeletonTabela` plugado em Screener, Emissões FII, Renda Variável (`linhas × colunas` configuráveis, shimmer via keyframes).
- ✅ Empty states com CTA claro (D21) — `EmptyTabela` distingue "sem dados da fonte" (sem CTA) vs "filtros zerados" (CTA "Limpar filtros/busca" que reseta os filtros da página).
- ✅ **Estados de erro de fonte** (política sem-mock) — `ErroFonte` exibe "{Fonte} indisponível" + mensagem + dica + retry opcional. Cobertura completa: dashboard, screener, compare, raio-x RF/RV, renda-variavel, fiis/emissoes, relatorio. Copiloto trata erro inline (UX adequada ao chat).

---

## 8.5. Elevação a dados reais — CVM R160 no Screener (NOVO, 18/05)

**Decisão 18/05:** o usuário quer que tudo que pode ser real seja real. Hoje o `/api/v1/market/screener` serve mock curado, mas existe um endpoint paralelo `/api/v1/market/cvm/ofertas` que já consome `fetch_ofertas_cvm()` (R160 real). Vamos acoplar o Screener à CVM com um mapper híbrido.

### Trade-off central
A CVM Resolução 160 publica **estrutura** da oferta (emissor, CNPJ, tipo, datas, coordenador, volume, flags `incentivada`/`sustentável`) mas **não** publica `taxa`, `indexador`, `prazo_meses` nem `rating` — esses só ficam firmes no prospecto/bookbuilding. Sem `taxa`, o Raio-X não consegue fechar a decomposição XAI.

### Estratégia híbrida
1. **Campos estruturais → CVM real** (emissor, tipo, coordenador, datas, volume, flags).
2. **Indexador → inferência por regex** no nome do papel (`IPCA+`, `CDI+`, `%CDI`, `Pré`). Cobertura esperada ~70%.
3. **Taxa → estimativa** a partir de (indexador inferido + tipo + rating-padrão-do-setor) usando a curva DI real (BCB) + tabela de prêmio crédito já calibrada. Selo `taxa_estimada=true`.
4. **Selo visual obrigatório**: "Taxa estimada — prospecto não lido" + link para o PDF na CVM em cada linha do Screener.
5. **Raio-X**: quando `oferta.taxa_estimada=true`, agregar selo `estimativa estrutural` na confiança final do waterfall e mencionar explicitamente na síntese Groq.
6. **Mock perpétuo** vira fallback exclusivo de `DEMO_MODE=1` (apresentação sem internet).

### Tarefas concretas

- ✅ `backend/core/cvm_to_oferta.py` — mapper `OfertaCVM → Oferta`:
  - **Heurística por tipo** (CVM não publica indexador no schema): `INDEXADOR_PADRAO` mapeia Debênture Incentivada → IPCA+ (Lei 12.431), Debênture → CDI, CRI/CRA → IPCA+, LF → CDI.
  - `estimar_taxa(tipo, indexador, cdi_anual, ipca_12m)` → `(taxa, unidade)` usando `SPREAD_BASE_PP` calibrado contra distribuição empírica + curva DI ao vivo.
  - `mapear(oferta_cvm, snap, hoje) -> Oferta | None` com `taxa_estimada=True`, `prazo_label="n/d — ver prospecto"`, janela com fallback de 5d quando data_encerramento ausente. Descarta FIDC/Notas Comerciais (fora do schema TipoOferta — entram em v1).
- ✅ `backend/core/models.py` — campos `taxa_estimada: bool = False` e `prospecto_url: str | None = None` em `Oferta`.
- ✅ `backend/api/main.py` — `/api/v1/market/screener` consome `fetch_ofertas_cvm() + mapear_ofertas_cvm()` em modo normal; `gerar_ofertas_mercado()` só em `DEMO_MODE`. Retorna **503** com payload `{"erro", "fonte_indisponivel": "cvm", "dica"}` quando CVM/BCB caem. `_ofertas(demo)` e `_achar_oferta(id, demo)` propagam o flag para todos os endpoints derivados (/offer/{id}, /xai, /lastro, /primario-secundario, /compare, /relatorio).
- ✅ `src/data/mockData.ts` — campos `taxa_estimada?: boolean` e `prospecto_url?: string | null` espelhados na interface `Oferta`.
- ✅ `app/screener/page.tsx` — badge "● CVM R160 REAL" quando IDs começam com `CVM-`; banner de transparência no topo; ícone `Info` ao lado da taxa em cada linha com `taxa_estimada=true` (tooltip explicativo).
- ✅ `app/raio-x/page.tsx` — função `confiancaAgregada(drivers, taxa_estimada)` degrada a confiança final para `baixa` quando input é estimado; banner amarelo abaixo do header explicando a degradação por construção.
- ✅ `backend/tests/test_cvm_to_oferta.py` — **28 testes** cobrindo: mapeamento de tipo (incluindo descarte de FIDC/NC), inferência de distribuidor (BTG/XP/Itaú/Bradesco/Inter, sindicatos, fora do escopo), estimador de taxa (IPCA+ vs % CDI, edge case CDI=0), garantia de schema (Field constraints).
- 🟡 `backend/agents/tools/screener_tool.py` — ajustar resposta do co-piloto para mencionar "taxa estimada" quando aplicável (pendente — não bloqueia demo).

### Critério de aceitação
- Screener mostra ≥ 30 ofertas reais da CVM em distribuição com data de hoje (não 18/05 fixo).
- Cada linha indica se a taxa é estimada (~70-80% serão) ou desconhecida (~20-30%).
- Raio-X funciona em qualquer linha que tenha indexador inferido com sucesso.
- Modo normal devolve 503 se CVM cair, sem fallback silencioso.

---

## 8.6. Pipeline FII com fontes reais (NOVO, 19/05 — D20)

**Decisão 19/05:** seguindo a mesma regra do D19 ("tudo que pode ser real deve ser real"), o comparador de emissões primárias de FII deixa de ser apenas uma função pendurada no scoring (`_comparar_fii` existia desde D13) e passa a ter o pipeline completo desde a fonte oficial.

### Fontes oficiais escolhidas
1. **CVM Resolução 160 (Anexo C)** — emissões primárias e subsequentes de cotas de fundos fechados (FII e FIAGRO-FII). Mesmo dataset que já consumimos para RF/RV, slice diferente. Campos cobertos: emissor (nome do fundo), CNPJ, gestor, administrador, volume, quantidade de cotas, datas, status, prospecto. Cache 24h compartilhado com o conector existente.
2. **Informe Mensal Estruturado de FII (CVM dados abertos)** — `https://dados.cvm.gov.br/dados/FII/DOC/INF_MENSAL/DADOS/inf_mensal_fii_<ANO>.zip`. ZIP com 3 CSVs (geral + complemento + ativo_passivo) entregue mensalmente por cada FII via FundosNET. Cache TTL 7 dias (informe é mensal mesmo). Cobre 1292 FIIs ativos hoje.

### Trade-off da taxa de administração

O campo `Percentual_Despesas_Taxa_Administracao` do informe **não** é a taxa contratual anualizada (mediana p50 = 0,005%a.a., implausível para FII). Inspecionando empiricamente o ZIP de 2026, descobrimos que a proxy correta é:

```
taxa_adm_anual ≈ (Taxa_Administracao_Pagar / Patrimonio_Liquido) × 12 × 100
```

Distribuição empírica desta proxy: p25=0,17%, p50=0,60%, p75=1,21%, p90=3,83% — **bate exatamente com a faixa típica de FII brasileiro**. Documentado no banner da tela `/fiis/emissoes` e no docstring do conector.

### Estratégia híbrida (mesmo padrão do D19)
1. **Estrutura da emissão → CVM R160 real** (nome, gestor, administrador, volume, quantidade, datas).
2. **Preço por cota → derivado** (`volume_total / quantidade_cotas`).
3. **VP da cota + taxa de adm + segmento + ISIN → Informe Mensal** (FIIs já listados emitindo nova série).
4. **1ª emissão → sem VP/taxa** (fundo ainda não opera, não está no informe mensal). Scoring **degrada `confianca` por construção** em `_criterio_premio_vp_fii` e `_criterio_taxa_adm_fii` (já implementado em D13). Ícone `ⓘ` na linha da tabela.
5. **Custos de estruturação/distribuição → None** (só prospecto). Critério `_criterio_custos_fii` aceita None e marca empate.
6. **Mock perpétuo** vira fallback de `DEMO_MODE=1` (apresentação sem internet).

### Tarefas concretas

- ✅ `backend/ingestion/connectors/cvm.py` — `ESCOPO_VALOR_MOBILIARIO_FII = {"Cotas de FII", "Cotas de FIAGRO - FII"}` + `fetch_emissoes_fii_cvm()` (slice R160). `OfertaCVM` ganha campos `gestor` e `administrador` (R160 expõe explicitamente para emissões de FII).
- ✅ `backend/ingestion/connectors/cvm_fii.py` (**NOVO**) — `fetch_informe_mensal_fii()` com cache TTL 7d, processa complemento + geral + ativo_passivo, indexa por CNPJ_Fundo_Classe. Classe `InfoMensalFII` expõe `get(cnpj)` e `taxas_adm_anuais()` para o scoring.
- ✅ `backend/core/cvm_to_emissao_fii.py` (**NOVO**) — `mapear(cvm, info)` mapeia R160 → EmissaoFII (preço derivado, número da emissão por regex ou heurística "listado ⇒ subsequente", enriquecimento via informe quando disponível). `perfis_gestora_de(emissoes)` agrega volume + n_emissões por gestora (proxy local do R160 36m).
- ✅ `backend/api/main.py` — endpoints `/api/v1/market/emissoes-fii` (listagem com filtros administrador + apenas_listados) e `/api/v1/emissao-fii/{id}`. `/api/v1/compare` agora aceita `tipo=fii_emissao` e roteia para `_comparar_fii` com distribuições derivadas (`volume_fii_24m`, `taxa_adm_fii_ativos`, `gestora_perfis_36m`). Cache `_EMISSOES_FII_CACHE_CVM` e `_INFO_FII_CACHE` lazy-built. 503 sem fallback silencioso quando R160 cai.
- ✅ `src/data/mockData.ts` — tipo `EmissaoFII` espelhando o backend.
- ✅ `src/lib/api.ts` — `fetchEmissoesFII`, `fetchEmissaoFII`; `fetchCompare` aceita `TipoComparacao` completo.
- ✅ `app/fiis/emissoes/page.tsx` — listagem com badge "● CVM R160 REAL", banner explicando a proxy da taxa adm, KPIs, busca, filtro "apenas listados", checkbox de seleção (máx 2), deep-link `/compare?tipo=fii_emissao`.
- ✅ `app/compare/page.tsx` — aceita `?tipo=fii_emissao`, busca via `fetchEmissaoFII`, exibe card específico (gestora · volume · preço/cota) e badge "FII — EMISSÃO PRIMÁRIA". Raio-X de FII fica para v1 — links de Raio-X só aparecem em RF/RV.
- ✅ `src/components/Sidebar.tsx` — entrada "🏢 Emissões FII" entre Renda Variável e Raio-X.
- ✅ `backend/tests/test_cvm_to_emissao_fii.py` — **14 testes novos** cobrindo: descarte de não-FII, FIAGRO aceito, preço derivado, fallback sem informe mensal, enriquecimento com informe, regex de número da emissão, agregação de perfis de gestora, lote, status fallback, fonte sempre `cvm_real`, administrador do informe sobrepõe quando R160 ausente.

### Critério de aceitação (cumprido em 19/05)
- ✅ `/api/v1/market/emissoes-fii` devolve ≥ 50 emissões reais da CVM em distribuição (100 no smoke test).
- ✅ Cada linha indica se o FII já está listado (VP/taxa adm preenchidos) ou está em 1ª emissão (ícone `ⓘ` no número da emissão).
- ✅ Compare FII funciona ponta-a-ponta com 5 critérios reais (smoke: TELLUS×ALIANZA, score 55×45).
- ✅ Modo normal devolve 503 se CVM cair, sem fallback silencioso.
- ✅ 276 testes verdes (14 novos só do mapper).

---

## 9. Documentação

- ✅ `_docs/parecer_assessor_senior.md` (D21, 20/05) — nota de resposta datada anexa ao final, item a item (§1.1 → §5), com tabela de status do plano P0/P1 do parecer e releitura da viabilidade dos 7 diferenciais pós-D20. Recomendações marcadas ✅ atendida / 🟡 parcial / ⏭ v1, com justificativa.
- ✅ `README.md` (D21) — reescrito:
  - Escopo TAPI (RF + RV + emissões FII primárias) explícito no topo.
  - **Seção "Recorte do Projeto"** (aderência ao TAPI BTG×XP).
  - **Seção "Política de fontes — sem mock silencioso"** (503 com payload `fonte_indisponivel` em modo normal; mock opt-in via `X-Demo-Mode`).
  - **Seção "Endpoints da API"** segmentada por escopo (macro / RF / RV / FII / compare / relatório / copiloto).
  - **Seção "Stack"** atualizada para Groq (`llama-3.1-8b-instant`, LPU ~150ms) com nota explicativa da migração Ollama→Groq em 15/05.
  - **Seção "Setup local"** com configuração `GROQ_API_KEY` + `GROQ_MODEL` + `DEMO_MODE`.
  - **Seção "Limitações declaradas"** (cópia operacional do §12: APIs públicas, cobertura parcial RV, ausência de feeds proprietários, amostra pequena, R160 sem taxa, proxy taxa adm FII).
  - **Seção "Status atual (D20)"** com 276 testes e 7 telas.
  - **Roadmap v1** com pipeline de prospecto PDF + scraping vitrines + securitizadoras + ratings.
- ✅ `_docs/perguntas_kickoff_btg.md` (D21, 20/05) — tabela "Status — atualizado 20/05/2026" no topo com 16 itens (§1→§13.3) categorizados ✅ resolvido / 🟡 reduzido / ⏸ aberto, apontando para `tarefas_ate_28_05.md` §0. Perguntas originais mantidas como histórico do raciocínio.
- 🔴 `_docs/manual_metricas_ofertas_primarias.md` (NOVO, renomeado do `manual_metricas_rv_fii`) — definição matemática rigorosa de cada métrica de oferta primária (Tamanho, Spread vs benchmark, Prêmio vs secundário, TIR, DU/DC, qualidade do coordenador) com exemplo numérico e fonte.

---

## 10. Cronograma — 22 dias úteis (10/05 → 28/05)

| Dia útil | Bloco principal |
|---|---|
| **D1 (10/05) ✅** | Decisões fechadas + alinhamento sem-mock-silencioso + modo demo opt-in + reversão B3→BRAPI (decisão final) + doc v4 |
| D2-D3 | `backend/ml/llm_client.py` (wrapper LLM — originalmente Ollama, migrado para Groq em 15/05) + integrar no copiloto, síntese executiva do relatório e sentiment qualitativo |
| D4 | Estender `backend/ingestion/macro/bcb.py` (Focus IPCA via Olinda API; 4427/4428 acumulado 12m) + testes |
| D5-D6 ✅ | **PDF analítico P0**: estrutura nova `/relatorio` (resumo executivo no topo + curva DI no macro + síntese interpretativa) + CSS print + síntese LLM (resumo + interpretativa em 1 chamada — Ollama na época, hoje Groq) + botão exportar |
| D7 | Frontend da política sem-mock: componente `ErroFonte` (banner 503) + `SeloDemo` ("DEMO MODE — dados sintéticos") + ajustar `src/lib/api.ts` para propagar erro em vez de devolver `null`. Backend (DEMO_MODE + 503) já foi feito no D1. |
| D8 ✅ | CVM IPE no news collector (`ingestion/news/ipe.py`) + dedupe via `SequenceMatcher` ratio 0.85 + score ponderado de match de emissor (substitui substring boolean) |
| D9-D10 ✅ | Calendário macro real: COPOM (BCB conteudo) + IPCA (IBGE v3/calendario) + Leilões Tesouro (snapshot anual). Agregador `fetch_eventos_proximos` integrado em `/insights` e `/report`. |
| D11 ✅ | `sentiment_analyzer.py` (renomeado de sentiment.py) + `sentiment_emissor_30d` (agregação 30d ponderada por recência). `xai_explainer.explain_oferta_rf` substitui `mock_data.gerar_xai_drivers` no endpoint `/xai`: decomposição aditiva via `math_engine` (curva DI base BCB + prêmio prazo + prêmio crédito por rating + sentiment 30d + residual emissor). 15 testes novos. |
| D12 ✅ (14/05) | **Critérios v2 fechados** — métricas derivadas, sem tabela curada. Decisões: degradação para janela viva + cache 90d (sem esticar conector); Ibov como fallback de setorial; FII corta IFIX segmentado e fica com 5 critérios. Refactor em 3 camadas (`scoring`/`anomaly`/`opportunity`) formalizado. Manual `manual_metricas_ofertas_primarias.md` criado. Pergunta de framing adicionada ao kickoff doc. |
| D13 ✅ | `core/scoring.py` (novo módulo, `comparator.py` preservado como legado RF até D16) — 3 variantes: RF (wrapper sobre comparator v1), RV (5 critérios base + desconto/diluição em FO, total 7 sub-itens), FII Emissão (5 critérios). Payload `CriterioScore` v2 completo. `core/distribuicoes.py` — funções puras (percentile_rank, confianca_de, score_1_5, bandas, magnitude_anomalia). Models estendidos: `CriterioScore`, `AnomalyFlag` (pronto pra D13.5), `CoordenadorSindicato`, `EmissaoFII`, `TipoComparacao`, `ConfiancaScore`, `ComparacaoScore`; +campos opcionais em OfertaRV (`lockup_meses`, `qtd_acoes_existentes`, `cnpj_coordenador_lider`, `demais_coordenadores`). 42 testes novos (185 total, todos verdes). |
| D13.5 ✅ (½d) | `core/anomaly.py` — 3 detectores estatísticos: residual XAI |z|≥2 por rating, spread vs média por tipo, prêmio secundário top decil. API `detectar_anomalias(oferta, drivers_xai, distribuicoes, threshold_z=2.0) -> list[AnomalyFlag]`. N<5 ou janela curta suprime flag (sem falso positivo). 21 testes novos (206 total, todos verdes). |
| D14 ✅ | Coordenador líder + sindicato no Raio-X: campo `coordenadores: CoordenadorSindicato \| None` em `Oferta` (RF) e `OfertaRV`, espelhado em `mockData.ts`; `XAIResponse` propaga `coordenadores`; card no Raio-X exibe líder em destaque + chips do sindicato (oculto quando ausente). Propagação visual da confiança: `XAIDriver.confianca` (BCB→alta, prêmio prazo→media, crédito→media, sentiment→f(N), residual→baixa) + componente reutilizável `SeloConfianca` ao lado do header de taxa, no tooltip do waterfall e em lista compacta com selo por driver. **Operacional 15/05**: trocado Ollama local por Groq hospedado (`llama-3.1-8b-instant`) — eliminou cold-start de 20-30s que travava a UX; carregamento do XAI desacoplado da oferta no Raio-X (renderiza header imediato), com timeout no `apiGet` (20s pro `/xai`). |
| D14.5 ✅ (½d) | `core/opportunity.py` — composição fina `oportunidade = anomaly_flag AND (score ≥ mediana_tipo OR residual_anomalo_explicável)`. API `detectar_oportunidades(ofertas, drivers_xai_por_oferta, distribuicoes, *, threshold_z=2.0)`. Anomalias `confianca: baixa` ficam `acionavel=False` (overfitting narrativo bloqueado por construção). Integrado em `core/relatorio.py` (seção "Anomalias detectadas"). Testes em `test_opportunity.py`. |
| D15 ✅ | Raio-X variante `?tipo=rv` — `explain_oferta_rv` em `ml/xai_explainer.py` (5 drivers: múltiplo setor, faixa de preço, qualidade coordenador, sentiment, tamanho) + `_RaioXRV.tsx` (header com tipo + faixa, waterfall em pontos 0-100, cards-âncora volume/setor/status, coordenador líder + sindicato). Router fino sob `Suspense` em `raio-x/page.tsx`. Endpoint `/api/v1/offer/rv/{id}/xai`. 16 testes em `test_xai_rv.py`. |
| D16 ✅ | Compare UI multi-tipo `?tipo=rf|rv` (commit `933c4db`). Variante `?tipo=fii_emissao` ficou para D20 (lacuna identificada 18/05, fechada em 19/05 — ver D20). |
| D17 ✅ | Disclaimer regulatório fixo + modal de aceite. `src/lib/disclaimer.ts` (cookie 1 ano + localStorage + eventos); `DisclaimerFooter` (rodapé fino em todas as páginas, `.no-print` — o `/relatorio` mantém seu próprio `.print-disclaimer` dedicado); `DisclaimerModal` (auto-abre no primeiro acesso, reabrível pelo botão "Ver completo" do footer). Texto integral do parecer §2.3 (CVM Res. 19/20). Wired em `app/layout.tsx`. |
| D18 ✅ | "Ver fonte" em cada número (popover): `VerFonte` reutilizável + catálogo `src/lib/fontes.ts` espelhando o backend (`_FONTE_RF_POR_CRITERIO`) + `fonteDaUrl` reidratando `CriterioScore.fonte_url`. Plugado no Dashboard, Raio-X RF/RV, Compare e Relatório. Botão `.no-print` (não aparece no PDF). |
| D19 ✅ (18/05) | **Elevação a CVM real — completa em 1 dia**: `core/cvm_to_oferta.py` (heurística por tipo + estimador de taxa) · campo `taxa_estimada` no schema · `/api/v1/market/screener` agora consome CVM R160 real (mock vira fallback DEMO_MODE; 503 sem fallback silencioso) · Screener com badge "● CVM R160 REAL" + ícone `ⓘ` por linha estimada · Raio-X degrada confiança para `baixa` quando input estimado + banner explicativo · **28 testes novos** (262 totais). |
| **D20 ✅ (19/05)** | **Pipeline FII completo com fontes reais (commit `491e2fd`)** — escalada do D20a original (½d → 1d pra cobrir tudo): novo conector `connectors/cvm_fii.py` (Informe Mensal Estruturado, cache TTL 7d, taxa adm via proxy `Taxa_Adm_Pagar/PL × 12` empiricamente calibrada) · `connectors/cvm.fetch_emissoes_fii_cvm()` (slice "Cotas de FII"/"FIAGRO-FII" do R160 Anexo C) · `core/cvm_to_emissao_fii.py` mapper · 3 endpoints novos (`/market/emissoes-fii`, `/emissao-fii/{id}`, `/compare?tipo=fii_emissao`) · tela `app/fiis/emissoes/page.tsx` + integração no `/compare` + entrada no Sidebar · **14 testes novos** (276 totais). Detalhamento em §8.6. Decisão DY adiada pra v1 (ver §0). |
| **D21 ✅ (20/05)** | **Polish + fechamento documental:** (1) `EstadoTabela.tsx` (Skeleton + Empty com CTA) plugado em Screener/Emissões FII/Renda Variável (commit `fe6f11b`); (2) README reescrito com seções "Recorte do Projeto" + "Política sem-mock" + "Configuração Groq" + "Endpoints atuais" + "Limitações declaradas"; (3) **Nota de resposta datada** anexa ao `parecer_assessor_senior.md` (§1.1→§5 + tabela P0/P1 + releitura dos 7 diferenciais); (4) **Tabela de status** no topo do `perguntas_kickoff_btg.md` (16 itens categorizados ✅/🟡/⏸). |
| **D22a (20/05)** ✅ | **Spike cobertura IPE** (`scripts/spike_ipe_coverage.py`). Resultado **1%** (esperado ≥60%) — pivot necessário. Relatório em [`spike_d22a_cobertura_ipe.md`](spike_d22a_cobertura_ipe.md). Plano detalhado revisado em [`extracao_prospecto_cvm.md`](extracao_prospecto_cvm.md) (nota 20/05 no topo). Achado lateral: `news/ipe.py` aponta pra `.csv`, CVM mudou pra `.zip` — conserto adiado (D22c+ era pré-reordenação 20/05). |
| **D22b (20/05)** ✅ | **Enriquecer R160 (RF)** — `OfertaCVM` ganha `tipo_lastro`/`descricao_lastro`/`descricao_garantias`/`avaliador_risco`/`devedores_coobrigados`/`endereco_emissor_url`/`destinacao_recursos`/`agente_fiduciario`/`custodiante`/`escriturador`/`grupo_coordenador`; conector `cvm.py` lê (preenchimento 12–100% por campo); mapper `cvm_to_oferta` propaga; `Oferta` espelhada em `mockData.ts`; Raio-X RF ganha bloco "Estrutura da oferta — CVM R160" (selo `alta`, `VerFonte CVM_R160`); Compare RF ganha tabela "Estrutura da oferta" lado a lado. **5 testes novos** (281 total). |
| **D22c-fii (20/05)** ✅ | **Extração de dados de FII — escopo mínimo fechado em 1 sessão** (deadline 23/05 era 3 dias; entregue antes). Spike de cobertura do R160 no slice FII (n=1234) descartou 7 campos do D22b zerados em FII (lastro/garantias/avaliador/agente_fiduciario/devedores/site/regime_fiduciario — schema de dívida) e descobriu 5 campos com cobertura ≥ 88% específicos do slice: `destinacao_recursos` 99.1%, `custodiante` 99.8%, `escriturador` 100%, `grupo_coordenador` 88.8%, `publico_alvo` 100% — mais 4 do R160 com cobertura 96-100% também úteis em RF: `mercado_negociacao`, `regime_distribuicao`, `bookbuilding`, `tipo_requerimento`. Conector ganhou `_to_int` + leitura do campo `Emissao` (preenchido em ~55% do histórico; ~100% em emissões recentes) — `numero_emissao` agora prioriza CSV sobre regex no nome. Mapper `cvm_to_emissao_fii` propaga 9 novos campos + `segmento` e `isin` do informe mensal. `EmissaoFII` espelhada em `mockData.ts`. `/compare?tipo=fii_emissao` ganha bloco "Estrutura da emissão (CVM R160 — Anexo C FII)" lado-a-lado, espelhando padrão do D22b. **6 testes novos** (287 total, todos verdes). Smoke confirmou: TELLUS 5ª emissão e ALIANZA 4ª emissão pegam número canônico via CSV (antes regex). |
| **D22-opcionais (21-27/05)** 🟡 | **Pipeline de extração do prospecto RF e FII** (caminho B do plano D22 original): scraping `sistemas.cvm.gov.br/?ofertasdist` para discovery do prospecto FII + extração LLM de taxa adm contratual / segmento / política de distribuição (IPE é 0% para FII); conserto `news/ipe.py` (.csv→.zip); pipeline RF (storage SQLite, pymupdf/pdfplumber/instructor, LLM para taxa/indexador/prazo/ticket mínimo). Entram **apenas se** sobrar tempo até 28/05. |
| **D22h (28/05)** | Entrega final |

---

## Itens para v1 (pós-entrega)

### Destravar a oferta-mãe (sair do mock curado)
Insumo do parceiro (Carol, 15/05): fontes oficiais das vitrines + securitizadoras + agências de rating; "CVM tem muito ruído, alinhar com corretora + ANBIMA + B3"; BRAPI não foi considerado confiável.

- **Scraping das vitrines de oferta** com parser dedicado por site:
  - BTG: `btgpactual.com/investment-banking`
  - XP: `ofertaspublicas.xpi.com.br`
  - Genial: `genialinvestimentos.com.br/onde-investir/renda-variavel/ofertas-publicas/listagem-de-ofertas/`
  - Padrão de referência: ligaai-aula01 (`scrape_meelion.py` — Playwright + Firefox + CSS selectors). Atenção: anti-bot e SPA mudam por site, cada vitrine vira um conector próprio.
- **Pipeline de extração de prospecto PDF**: download do link CVM → OCR → LLM com `Pydantic.with_structured_output` (padrão Groq Llama 3.3 70B do ligaai-aula01) → validação contra rating/setor → cache. Esta é a peça que destrava `taxa`, `lastro detalhado`, `urgency_score`, `veredito` reais.
- **Conectores de securitizadoras** para lastro detalhado de CRI/CRA: OPEA (`opea.com.br/pt/`), Habitasec (`habitasec.com.br`), Vert (`vert-capital.com`).
- **Integração com agências de rating** para histórico de rating do emissor: S&P, Moody's, Fitch, Liberum, Austin.
- **Fontes complementares**: ANBIMA Data (institucional), Fundos.net (`fundos.net`), Clube FII, Fundamentus.

### Cotação RV — substituir BRAPI
Parceiro sinalizou em 15/05 que BRAPI "não parece confiável". Avaliar:
- **B3 oficial** (cortada do v0 por custo de integração — boletim D-1 + COTAHIST + proventos).
- **Fundamentus** como benchmark de fundamentos.
- **fundos.net** para cotação de FIIs.

### Critérios adicionais ao comparador (dependem de prospecto ou nova fonte externa)

Três critérios candidatos foram avaliados durante o v0 e movidos para v1 por dependerem de fontes que não estão no pipeline atual (CVM/BCB/ANBIMA/BRAPI). Não foram cortados por falta de relevância — pelo contrário, são tecnicamente importantes — mas custariam mais do que o prazo TAPI comporta.

- **Valuation (P/L, EV/EBITDA) em RV** — critério central de IPO; vem do estudo de viabilidade do prospecto (IPO) ou pode ser calculado em Follow-on com LPA dos últimos 12m. Depende de pipeline de extração de prospecto + integração com demonstrações financeiras (CVM ITR/DFP). **Plano v1**: junto com `cvm_itr_dfp.py` + pipeline de prospecto.
- **DY (Dividend Yield) projetado pós-emissão de FII** — usado por analistas profissionais (Genial, InfoMoney, Investidor10) em análise comparativa; vem do estudo de viabilidade do prospecto do FII. Variante mais barata (DY 12m histórico) já está sendo avaliada para v0 em D20b — esta entrada cobre apenas o **projetado**. **Plano v1**: junto com pipeline de prospecto.
- **Free-float pós-oferta em RV** — avaliado em 18/05 como candidato a D20, **descartado** após verificação. Fórmula correta `(float_pré_existente + qtd_ofertada) / qtd_total_pós_emissão` exige: (a) float pré-existente (não está no BRAPI hoje — `brapi.py:162-173` extrai apenas `marketCap`, `regularMarketPrice`, `volume`; precisaria nova fonte tipo status_invest/fundamentus); (b) qtd retida pelos controladores em IPO (depende do prospecto). O que dá pra calcular sem nova fonte (`qtd_ofertada / qtd_existente`) é **o mesmo número** do critério `diluicao` já implementado — adicionar como "free-float" seria duplicação. **Plano v1**: adicionar fonte externa de float histórico ou aguardar pipeline de prospecto.

### Demais evoluções já planejadas
- Integração CVM ITR/DFP automatizada (atualmente fora do escopo).
- Composição completa da carteira de FII (depende de OCR/parser de informe).
- Sentiment analyzer com modelo treinado (não só LLM genérico via Groq).
- Suporte a BDRs e ETFs com camada de "ativo subjacente".
- **Vitrine de listados** (`/fiis`, screener amplo de ações) — se o escopo do produto for expandido pós-TAPI.

---

## 11. Justificativa Arquitetural

Decisões de stack tomadas conscientemente:

- **Next.js + FastAPI** em vez de Streamlit puro — escolhido para:
  - maior flexibilidade analítica (componentes interativos sob medida)
  - melhor experiência interativa (filtros, navegação, modais)
  - separação clara frontend/backend (cada camada testável isoladamente)
- **Python como núcleo analítico e de IA** — pandas, scikit-learn, SHAP, langchain.
- **LangChain/LangGraph na orquestração** do copiloto — workflow declarativo com nós router → tools → synthesizer.
- **Groq API hospedada** (`llama-3.1-8b-instant`, LPU ~150ms, free tier sem cartão, API OpenAI-compatible). Trade-off consciente: até 15/05 usamos **Ollama local** (`qwen2.5-coder:7b`) por privacidade/custo zero, mas o cold-start de ~20-30s travava a UX da Raio-X — Groq resolveu sem custo.

---

## 12. Limitações Declaradas

O projeto reconhece e documenta explicitamente:

- **Dependência de APIs públicas** (CVM, BACEN, ANBIMA pública, BRAPI free tier). Falhas externas afetam o sistema.
- **Cobertura parcial de RV** — apenas ofertas primárias formalmente em distribuição na CVM R160. Sem cobertura de book-building privado.
- **Ausência de dados institucionais privados** — sem feeds proprietários da Bloomberg, Refinitiv, etc.
- **Limitação de profundidade histórica** — notícias e cotações têm janela limitada pelo cache e pela política dos feeds.
- **Simplificações de modelagem** — scoring é multi-critério ponderado simples; XAI explicativo, não preditivo SHAP completo; `anomaly.py` usa regras estatísticas simples + thresholds, não ML supervisionado.
- **Ausência de integração oficial full-stack da B3** — usa BRAPI como proxy; integração institucional fica para v1.
- **BRAPI tier free: 250 req/dia** — sustentável apenas com cache TTL (5min). Em modo demo intensivo, pode atingir o limite.
- **Amostra pequena nas métricas derivadas** — IPO/FO brasileiro tem volume baixo (poucas dezenas/ano). Z-scores, percentis e excess returns calculados sobre N<20 carregam ruído estatístico. **Mitigação:** cada métrica derivada expõe `amostra` e `confianca` no payload; anomalias em critérios `confianca: baixa` são marcadas "indicativa, não acionável" no `opportunity.py`.
- **Colinearidade entre critérios** — alguns critérios provavelmente capturam o mesmo fator econômico subjacente (tamanho da oferta ↔ score coordenador líder; gestora FII ↔ custos de distribuição; segmento ↔ prêmio P/VP). Não rodamos PCA na v0 (overfitting amostral). **Plano v1:** correlação ex-post quando houver N≥50 observações + ajuste de pesos baseado em variância única.

### Tabela de benchmark e confiança (excess return)

| Benchmark disponível | Granularidade | Confiança atribuída |
|---------------------|---------------|---------------------|
| Índice setorial B3 (IBOV Materials, Financials, etc.) | alta | `alta` |
| IFIX por segmento | média-alta | (não aplicável — cortado em D12) |
| **IBOV total como fallback** | baixa | `media` |
| Sem benchmark disponível | — | `baixa` (campo `excess_return` omitido) |

A escolha do benchmark é **explícita por critério**, não improvisada. Melhor "fallback declarado" do que "benchmark semi-setorial inventado".
