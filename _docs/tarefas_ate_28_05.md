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

### Política do LLM (Ollama `qwen2.5-coder:7b`)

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
| Sentiment analyzer | ✅ Ollama `qwen2.5-coder:7b` (já configurado em `backend/.env`) |
| BRAPI vs B3 oficial | ✅ BRAPI mantido como benchmark; B3 oficial fora desta versão (custo vs prazo TAPI). Reversão do D1 manhã feita em 10/05 tarde. |
| Política de fallback | ✅ Sem mock silencioso — falha exibida; modo demo opt-in via `DEMO_MODE` |
| Pipeline pesado de prospecto (PDF→LLM) | ❌ Cortado — curadoria manual atende o prazo |
| Nota de resposta ao `_docs/parecer_assessor_senior.md` | ✅ Adicionar nota datada (10/05) ao final do parecer com o que foi incorporado |
| Critérios das variantes do comparator (IPO×IPO, EmissãoFII×EmissãoFII) | 🟡 **REVISAR** — os critérios da v1 (DY 12m, P/L vs setor) eram para listado e não se aplicam a oferta primária. Definir critérios em D12 antes de codar. |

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
- 🟡 `backend/ingestion/macro/bcb.py` — corrigir série Focus IPCA (4188 → Olinda API) e usar 4427/4428 para acumulado 12m (recomendação do parecer sênior).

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

### A refazer / estender
- 🟡 `backend/core/comparator.py` — estender com variantes para ofertas primárias **após revisão de critérios** (item 0):
  - **IPO/Follow-on × IPO/Follow-on**: tamanho da oferta, faixa de preço vs avaliação independente, qualidade do coordenador líder, dispersão prevista, lock-up, multiplicador de demanda esperado, hot-issue do setor, presença de cornerstone investors. (8 critérios, pesos a definir.)
  - **EmissãoFII × EmissãoFII**: tamanho da emissão, segmento, gestora (track record), prêmio sobre P/VP atual, valor de cota emitida, custos de distribuição, prazo de subscrição, base de cotistas. (8 critérios, pesos a definir.)
  - Refatorar API: `comparar_ofertas(a, b, tipo: Literal["rf","rv","fii_emissao"], ...)`.
- 🟡 `backend/core/models.py` — adicionar:
  - `class CoordenadorSindicato(BaseModel)` — `lider: str`, `demais: list[str]`, `cnpj_lider: str | None`.
  - Adicionar campo `coordenadores: CoordenadorSindicato` em `Oferta` e `OfertaRV` (extrair do CVM).
  - Adicionar `class EmissaoFII(BaseModel)` se houver dataset disponível na CVM.
  - Adicionar `Literal` para `TipoComparacao = "rf" | "rv" | "fii_emissao"`.

### Reorganização (P2 — opcional)
- 🟡 Mover lógica de lastro decoder (se existir solta no `mock_data.py`) para `backend/core/rf/lastro_decoder.py`.
- 🟡 Mover lógica de primário↔secundário para `backend/core/rf/primario_secundario.py`.

### Cortado
- ❌ ~~`backend/core/equity/__init__.py` + `equity_metrics.py` + `equity_scorer.py`~~ — era para screener de ações listadas.
- ❌ ~~`backend/core/fii/__init__.py` + `fii_metrics.py` + `fii_scorer.py`~~ — era para vitrine de FIIs listados.

---

## 3. Backend — ML / XAI

> **Separação estrita** (ver "Política do LLM" no topo): drivers numéricos = `math_engine` sobre dados reais. Texto explicativo = Ollama.
>
> Hoje `mock_data.gerar_xai_drivers()` retorna **valores fictícios** — isso é o que precisa virar cálculo real (math_engine + fontes), **não** chamada LLM. Já `gerar_sintetica_llm()` retorna **string** determinística e essa sim é substituída por Ollama.

- 🔴 `backend/ml/__init__.py`
- 🔴 `backend/ml/xai_explainer.py` (NOVO):
  - `explain_oferta_rf(oferta) -> XAIBreakdown` — calcula numericamente: curva DI base (BACEN), spread (oferta - curva), prêmio prazo (oferta - curva mesmo prazo), prêmio setor (vs mediana ANBIMA do setor), subsídio fiscal (DU/DC). Texto da explicação de cada driver = Ollama. **Valores nunca vêm do LLM.**
  - `explain_oferta_rv(oferta_rv) -> XAIBreakdown` — múltiplo do setor (B3 + curadoria), faixa de preço vs comparáveis, qualidade do coordenador, sentiment 30d (qualitativo, Ollama), tamanho da oferta. Texto = Ollama; números = math_engine.
  - `explain_emissao_fii(emissao) -> XAIBreakdown` — prêmio/desconto sobre P/VP, segmento, custos, base de cotistas (todos numéricos via fontes reais). Texto = Ollama. (Apenas se houver dataset CVM.)
- 🔴 `backend/ml/sentiment_analyzer.py` — score qualitativo de sentiment de notícia (-1 a +1) via Ollama. Esse é o único output **numérico** permitido ao LLM, e é qualitativo (não financeiro).
- 🔴 `backend/ml/llm_client.py` — wrapper único do Ollama (`http://localhost:11434/api/generate`) usado por XAI (texto), sentiment, copiloto, síntese de relatório. Em caso de erro/offline:
  - **Modo normal**: propaga exceção, endpoint vira 503, UI mostra "LLM indisponível, síntese omitida" (números calculados continuam visíveis).
  - **Modo demo**: pode usar template determinístico explicitamente sinalizado.

---

## 4. Backend — API & Agentes (Camada 4)

### Endpoints
Como o screener de listados foi cortado, **não é necessário segregar endpoints** por tipo (rf/rv/fii). Os endpoints atuais cobrem ofertas primárias. Mudanças mínimas:

- 🟡 `backend/api/main.py`:
  - Em modo normal: `503` em vez de fallback mock quando `fetch_macro_snapshot()`, `fetch_cotacao_d1()` ou Ollama falham. Resposta JSON deve incluir `{"erro": "...", "fonte_indisponivel": "B3"}` para a UI renderizar banner.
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
- 🟡 `app/raio-x/page.tsx` — virar `app/raio-x/[id]/page.tsx` com switch por `?tipo=rf|rv`:
  - `?tipo=rf` (default) → layout atual.
  - `?tipo=rv` → header com tipo de oferta + faixa de preço; Waterfall (múltiplo setor, faixa vs comparáveis, qualidade coordenador, sentiment, tamanho); cards-âncora; notícias do emissor.
- 🟡 `app/compare/page.tsx` — aceitar `?tipo=rf|rv` e renderizar tabela de critérios apropriada (após critérios revisados em D12).
- 🟡 `app/renda-variavel/page.tsx` — trocar para B3 D-1 (cotação atual da empresa em follow-on como benchmark) e adicionar destaque visual no Coordenador Líder.

### Cortado
- ❌ ~~`app/fiis/page.tsx`~~ (vitrine de FIIs listados — fora do escopo)
- ❌ ~~entrada "FIIs" no Sidebar~~

### A criar
- 🔴 `src/components/ErroFonte.tsx` — banner reutilizável "Fonte X indisponível, tente novamente em N min" (modo normal, 503).
- 🔴 `src/components/SeloDemo.tsx` — selo "DEMO MODE — dados sintéticos" exibido em todas as páginas quando `X-Demo-Mode` ativo.
- 🔴 `src/components/PrintLayout.tsx` — wrapper com CSS `@media print` (margens, page-break, esconder sidebar).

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

- 🔴 Disclaimer regulatório fixo em todo rodapé (CVM Res. 19/20). Texto no parecer do assessor sênior, seção 2.3.
- 🔴 Modal de disclaimer no primeiro acesso (cookie de aceite).
- 🔴 Botão "ver fonte" em **cada número exibido** — popover com URL primária + data de coleta + data de referência.
- 🔴 Loading skeletons em todas as tabelas pesadas.
- 🔴 Empty states com CTA claro ("nenhuma oferta corresponde aos filtros — limpar filtros").
- 🔴 **Estados de erro de fonte** (política sem-mock) — banner amarelo "Fonte X indisponível desde HH:MM, dado pode estar desatualizado" em cada bloco.

---

## 9. Documentação

- 🔴 `_docs/parecer_assessor_senior.md` — adicionar nota de resposta datada de 10/05/2026 ao final, listando como cada recomendação foi incorporada (incluindo as que foram cortadas e por quê).
- 🟡 `README.md` — atualizar:
  - Escopo (foco TAPI: ofertas primárias RF + RV + emissões primárias FII).
  - Política sem-mock (comportamento em caso de fonte indisponível).
  - Endpoints atuais (sem segregação rf/rv/fii por enquanto).
  - Como subir Ollama local (`ollama pull qwen2.5-coder:7b`).
  - Cache local B3 D-1.
  - **Seção "Recorte do Projeto"**: foco em ofertas primárias por aderência ao TAPI BTG×XP.
  - **Seção "Limitações"**: cobertura parcial RV, dependência de scraping/APIs públicas, ausência de dados institucionais privados, limitação temporal de notícias, simplificações de modelagem.
- 🟡 `_docs/perguntas_kickoff_btg.md` — marcar perguntas que viraram decisões e mover para histórico.
- 🔴 `_docs/manual_metricas_ofertas_primarias.md` (NOVO, renomeado do `manual_metricas_rv_fii`) — definição matemática rigorosa de cada métrica de oferta primária (Tamanho, Spread vs benchmark, Prêmio vs secundário, TIR, DU/DC, qualidade do coordenador) com exemplo numérico e fonte.

---

## 10. Cronograma — 22 dias úteis (10/05 → 28/05)

| Dia útil | Bloco principal |
|---|---|
| **D1 (10/05) ✅** | Decisões fechadas + alinhamento sem-mock-silencioso + modo demo opt-in + reversão B3→BRAPI (decisão final) + doc v4 |
| D2-D3 | `backend/ml/llm_client.py` (wrapper Ollama) + integrar no copiloto, síntese executiva do relatório e sentiment qualitativo |
| D4 | Estender `backend/ingestion/macro/bcb.py` (Focus IPCA via Olinda API; 4427/4428 acumulado 12m) + testes |
| D5-D6 ✅ | **PDF analítico P0**: estrutura nova `/relatorio` (resumo executivo no topo + curva DI no macro + síntese interpretativa) + CSS print + síntese Ollama (resumo + interpretativa em 1 chamada) + botão exportar |
| D7 | Frontend da política sem-mock: componente `ErroFonte` (banner 503) + `SeloDemo` ("DEMO MODE — dados sintéticos") + ajustar `src/lib/api.ts` para propagar erro em vez de devolver `null`. Backend (DEMO_MODE + 503) já foi feito no D1. |
| D8 ✅ | CVM IPE no news collector (`ingestion/news/ipe.py`) + dedupe via `SequenceMatcher` ratio 0.85 + score ponderado de match de emissor (substitui substring boolean) |
| D9-D10 ✅ | Calendário macro real: COPOM (BCB conteudo) + IPCA (IBGE v3/calendario) + Leilões Tesouro (snapshot anual). Agregador `fetch_eventos_proximos` integrado em `/insights` e `/report`. |
| D11 | `sentiment_analyzer.py` (Ollama) + integração no XAI da Oferta |
| D12 | **Revisão de critérios** comparator IPO×IPO e EmissãoFII×EmissãoFII (alinhamento humano) |
| D13 | Implementação variantes do comparator + testes |
| D14 | Coordenador líder + sindicato em todos Raio-X (UI + backend) |
| D15 | Raio-X variante `?tipo=rv` (header + waterfall com critérios primários) |
| D16 | Compare UI multi-tipo (`?tipo=rf|rv`) |
| D17 | Disclaimer regulatório fixo + modal de aceite |
| D18 | "Ver fonte" em cada número (popover) |
| D19 | Loading skeletons + empty states + estados de erro de fonte |
| D20-D21 | Polish, README/deck atualizado (Recorte + Limitações), nota de resposta no parecer |
| **D22 (28/05)** | Entrega final |

---

## Itens para v1 (pós-entrega)

- **Integração oficial B3 D-1 full-stack** — boletim oficial, COTAHIST histórico, proventos. Cortado da v0 por custo vs prazo TAPI.
- Pipeline contínuo de extração de prospecto PDF → termos econômicos via LLM (era P3, **cortado** do escopo de entrega — fica para v1).
- Integração CVM ITR/DFP automatizada (atualmente fora do escopo).
- Composição completa da carteira de FII (depende de OCR/parser de informe).
- Sentiment analyzer com modelo treinado (não só Ollama genérico).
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
- **Ollama local** (`qwen2.5-coder:7b`) — privacidade, custo zero, sem dependência de API externa para LLM.

---

## 12. Limitações Declaradas

O projeto reconhece e documenta explicitamente:

- **Dependência de APIs públicas** (CVM, BACEN, ANBIMA pública, BRAPI free tier). Falhas externas afetam o sistema.
- **Cobertura parcial de RV** — apenas ofertas primárias formalmente em distribuição na CVM R160. Sem cobertura de book-building privado.
- **Ausência de dados institucionais privados** — sem feeds proprietários da Bloomberg, Refinitiv, etc.
- **Limitação de profundidade histórica** — notícias e cotações têm janela limitada pelo cache e pela política dos feeds.
- **Simplificações de modelagem** — comparator é multi-critério ponderado simples; XAI explicativo, não preditivo SHAP completo.
- **Ausência de integração oficial full-stack da B3** — usa BRAPI como proxy; integração institucional fica para v1.
- **BRAPI tier free: 250 req/dia** — sustentável apenas com cache TTL (5min). Em modo demo intensivo, pode atingir o limite.
