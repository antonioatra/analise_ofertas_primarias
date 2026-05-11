# Tarefas até 28/05/2026

> **v3 — 10/05/2026** (tarde): refinado após mensagem do usuário sobre
> separação estrita LLM/dados. Substitui v2 de 10/05 manhã.
>
> Convenção: ✅ feito · 🟡 existe mas precisa refazer · 🔴 falta criar · ❌ cortado do escopo.

---

## Sumário do reescopo final

- **Foco 100% TAPI: ofertas primárias.** RF privada (debêntures, CRI, CRA, FIDC, NC, LF) + RV primária (IPO, Follow-on, BDR) + emissões primárias de FII.
- **Ativos listados saem do escopo.** Não há vitrine/screener amplo de ações ou FIIs listados. Dados de listado entram apenas como **benchmark/contexto** (cotação atual de empresa em follow-on, IFIX/Ibov no termômetro, comparação com secundário).
- **Trio principal de fontes:** CVM (R160 + IPE) + ANBIMA + B3 (boletim D-1 oficial).
- **BRAPI removido** ✅ (D1, 10/05). Substituído por conector B3 D-1.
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

Todos esses números vêm de `math_engine` aplicado sobre dados das fontes reais (CVM, BACEN, ANBIMA, B3). O LLM recebe os números prontos e produz a interpretação textual sobre eles.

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
| BRAPI vs B3 | ✅ B3 D-1 oficial; BRAPI removido em 10/05 |
| Política de fallback | ✅ Sem mock silencioso — falha exibida |
| Pipeline pesado de prospecto (PDF→LLM) | ❌ Cortado — curadoria manual atende o prazo |
| Nota de resposta ao `_docs/parecer_assessor_senior.md` | ✅ Adicionar nota datada (10/05) ao final do parecer com o que foi incorporado |
| Critérios das variantes do comparator (IPO×IPO, EmissãoFII×EmissãoFII) | 🟡 **REVISAR** — os critérios da v1 (DY 12m, P/L vs setor) eram para listado e não se aplicam a oferta primária. Definir critérios em D12 antes de codar. |

---

## 1. Backend — Ingestão (Camada 1)

### Conectores existentes — manter
- ✅ `backend/ingestion/connectors/cvm.py` — Sistema de Ofertas (CVM 160) RF + RV.
- ✅ `backend/ingestion/connectors/secundario.py` — ANBIMA debêntures secundário (benchmark, não oferta).
- ✅ `backend/ingestion/connectors/tesouro.py` — Tesouro Transparente (benchmark de curva, não oferta).
- ✅ `backend/ingestion/macro/bcb.py` — SGS BACEN.
- ✅ `backend/ingestion/news/collector.py` — RSS.

### A refazer
- 🟡 `backend/ingestion/macro/bcb.py` — corrigir série Focus IPCA (4188 → Olinda API) e usar 4427/4428 para acumulado 12m (recomendação do parecer sênior).

### Removido
- ✅ `backend/ingestion/macro/brapi.py` deletado em 10/05 (D1).
- ✅ `BRAPI_TOKEN` removido de `.env.local.example`, `scripts/dev.mjs`, `backend/api/main.py`.

### A criar (P0)
- 🟡 `backend/ingestion/connectors/b3.py` — boletim D-1 oficial.
  - **Esqueleto criado em D1** (10/05): assinaturas + stubs.
  - **D2-D3**: implementação real de `fetch_cotacao_d1`, `fetch_proventos`, `fetch_volume_medio`, `fetch_ibovespa`, `fetch_cotacoes_acoes` com cache parquet em `backend/data/b3_d1/{date}.parquet`.
- 🔴 `backend/ingestion/news/ipe.py` — CVM IPE/Fato Relevante como feed prioritário (P1).
  - Endpoint: `dados.cvm.gov.br/dados/CIA_ABERTA/DOC/IPE/DADOS/ipe_cia_aberta_2026.csv`.
  - Output unificado com o RSS collector (mesma interface `Noticia`).
- 🔴 `backend/ingestion/macro/calendar.py` — calendário macro real (P1).
  - COPOM: `bcb.gov.br/api/conteudo/app/copom/calendariocopom`.
  - IPCA IBGE: `servicodados.ibge.gov.br/api/v3/agregados/...`.
  - Leilões Tesouro: cronograma anual.
- 🟡 `news/collector.py` — adicionar dedupe por similaridade de título (Levenshtein > 0.85) e score de matching ponderado (não boolean).

### Cortado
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
| **D1 (10/05) ✅** | Decisões fechadas + BRAPI removido + esqueleto B3 + doc atualizado |
| D2-D3 | Conector B3 D-1 implementação real + cache parquet + testes |
| D4 | `backend/ml/llm_client.py` (wrapper Ollama) + integrar no copiloto e síntese textual do relatório (não nos números) |
| D5-D6 | **PDF analítico P0**: estrutura nova `/relatorio` + CSS print + síntese Ollama + botão exportar |
| D7 | Modo demo opt-in (`X-Demo-Mode` header) + 503 default + componente `ErroFonte` + selo "DEMO MODE" + remover fallback silencioso de `/insights` e `/api/v1/market/rv` |
| D8 | CVM IPE no news collector + dedupe Levenshtein |
| D9-D10 | Calendário macro real (COPOM, IPCA, Tesouro) |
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

- Pipeline contínuo de extração de prospecto PDF → termos econômicos via LLM (era P3, **cortado** do escopo de entrega — fica para v1).
- Integração CVM ITR/DFP automatizada (atualmente fora do escopo).
- Composição completa da carteira de FII (depende de OCR/parser de informe).
- Sentiment analyzer com modelo treinado (não só Ollama genérico).
- Suporte a BDRs e ETFs com camada de "ativo subjacente".
- **Vitrine de listados** (`/fiis`, screener amplo de ações) — se o escopo do produto for expandido pós-TAPI.
