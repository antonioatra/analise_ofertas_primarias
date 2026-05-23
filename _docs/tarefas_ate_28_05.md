# Tarefas até 28/05/2026

> **v8 — 22/05/2026** (pós-D22h): pipeline de prospecto end-to-end vivo —
> SRE API direta, download ZIP, extração estruturada com taxa real, e UI
> mostrando selo "✔ prospecto" no Screener/Raio-X/Compare.

---

## 1. Status (22/05 — pós-D22h)

- **382/382 testes verdes** · `tsc --noEmit` limpo · 7 telas funcionais.
- **Dados reais ao vivo** em todas as rotas-chave: CVM R160 (RF + RV + FII), BCB SGS, IBGE, BCB COPOM, Tesouro, BRAPI (cotação), ANBIMA (secundário).
- **Política sem-mock** ativa: 503 com `fonte_indisponivel` quando fonte cai; mock só com `DEMO_MODE=1` (opt-in, com selo visível).
- **Estrutura R160 exposta** em RF (D22b) e FII (D22c) no Raio-X, Compare e Screener.
- **Pipeline de prospecto end-to-end vivo** (D22e→D22h): SRE API direta lista documentos por `idRequerimento`, download ZIP → PDF dedupado, extração estruturada (Groq 70B + instructor + validador §4.4), wire no `cvm_to_oferta.mapear()` consumindo o DB. Screener/Raio-X/Compare exibem selo "✔ prospecto · pg N" com hover do trecho citado e link pro PDF.

---

## 2. Próximos passos (21/05 → 28/05)

### 2.1 Bug fix Renda Variável — **D22d-rv** ✅ (entregue 20/05, fim de tarde)

3 bugs corrigidos (ver §7 para commit):
- **Bug A** — `fetch_ofertas_rv_cvm` filtrava por `data_fim < hoje`. Agora filtra por `Status_Requerimento ∈ STATUS_RV_EM_DISTRIBUICAO`. Listagem do `/renda-variavel` chama com `apenas_em_distribuicao=false` (universo histórico inteiro, ~33), o filtro de status do dropdown faz o slice.
- **Bug B** — `CNPJ_PARA_TICKER` (mapa estático de 19 emissores) removido. Resolução agora é via `search_ticker_by_name(emissor)` em `brapi.py` com cascade (full → 2 palavras → 1ª palavra), filtro de match por token (anti-falso-positivo: rejeita GOLD11 para emissor "GOL Linhas Aéreas"), paralelismo (ThreadPoolExecutor 8 workers) e cache TTL 6h. Promoção IPO→Follow-on acontece no `_resolver_tickers_via_search` (separado do enriquecimento de cotação, que continua reservado pro Raio-X individual).
- **Bug C** — `/renda-variavel` perdeu Faixa de Preço / Cotação / Volume / Setor; ganhou Valor Ofertado / Qtd Ações / Data Registro. KPI "Em distribuição" e pílulas de status alinhadas com os status reais da R160 (Em distribuição, Em análise, Registro Concedido, Oferta Encerrada, Registro Caducado).

Bugfix bônus: `_fetch_quotes` ficava com `reraise=False` no `@retry` — fazia tenacity embrulhar timeouts em `RetryError` que escapava do catch de `httpx.HTTPError`. Antes do D22d isso era latente (só 1 ticker entrava no enriquecimento via mapa estático); o universo expandido expôs.

Resultado: 28/33 ofertas classificadas como Follow-on com ticker verificado. 5 ficam IPO sem ticker: 2 são fundos de investimento (Álgido, nunca listou), VIA/BRF são deslistadas via fusão/incorporação, GOL é um gap real do BRAPI (`?search=GOL` só devolve ETFs de ouro). Zero falso-positivo.

308 testes verdes (+21 do D22d) · `tsc --noEmit` limpo · cold cache 6–10s, warm 0.5s.

### 2.2 Pipeline de extração de prospecto — **D22-extracao** 🟡 (em andamento)

Plano detalhado em [`extracao_prospecto_cvm.md`](extracao_prospecto_cvm.md). Premissa pós-pivot D22a: IPE cobre só 1%; entrada agora é via scraping `sistemas.cvm.gov.br/?ofertasdist` + `endereco_emissor_url` (já exposto em D22b).

**Critério de aceitação:** ≥ 15 ofertas no Screener com `taxa_estimada=false` e selo "✔ Taxa do prospecto · pg N".

Progresso por bloco:

- **D22e — Storage** ✅ (21/05, commit `d084b8f`). SQLite + ORM declarativo (`ProspectoPDF` com `sha256 UNIQUE`, `ProspectoExtracao` com `UniqueConstraint(pdf_id, llm_model)`), CLI `python -m backend.data.init_db [--recreate]`, repos com upsert por `(pdf, modelo)` e `obter_por_numero_requerimento`. 10 testes em `:memory:`. Deps: `pymupdf>=1.24`, `pdfplumber>=0.11`, `instructor>=1.6` adicionadas.

- **D22f — Discovery + Download** ✅ (21/05, commit `fdd93fc`). `prospecto_discovery.py` com 3 vias resilientes (`tentar_via_emissor` GET+BS4 com score positivo/negativo, `tentar_via_scraping_cvm` Playwright Firefox via fetcher injetável, `tentar_via_fundos_cvm` cadastro CVMWeb FII) + `descobrir()` com throttle 2s e ativação FII-aware. `pdf_downloader.py` faz streaming tenacity → tmp → sha256 → dedup global → move atômico para `backend/data/pdfs/<sha>.pdf`; rejeita arquivos < 50KB. CLI `scripts/baixar_prospectos.py --top --tipo --csv --skip-discovery` com CSV de cobertura e resumo por via. 22 testes (zero rede real — todos via monkeypatch). Smoke do CLI OK.

- **D22g — Extração + LLM** ✅ (21/05). `prospecto_schemas.py` (`TermosOfertaRF`/`TermosEmissaoFII` Pydantic), `pdf_extractor.py` (pymupdf + fallback pdfplumber + seletor de páginas-chave por regex), `extraction_client.py` (instructor + Groq `llama-3.3-70b-versatile`, JSON mode, T=0.0), `prospecto_validador.py` (gate §4.4 — ranges, mutex spread/%CDI, coerência indexador↔campo), `prospecto_pipeline.py` (orquestrador idempotente por (pdf_id, modelo); 5 caminhos OK/DESCARTADA/QUARENTENA/FALHA/PULADA). 31 testes novos via monkeypatch puro (zero LLM real).

- **D22h — Integração + UI + curadoria** ✅ (22/05). Wire em `cvm_to_oferta.mapear()` via `repo_ext` opcional; `Oferta` ganha `taxa_trecho`/`taxa_pagina` (espelhado em `mockData.ts`); Screener mostra selo verde "✔" (hover: trecho + página + link) ou ⓘ amarelo; Raio-X troca label "TAXA FINAL ESTIMADA"→"TAXA DO PROSPECTO" e cita o trecho via `VerFonte`; Compare RF ganha badge pílula "✔ prospecto · pg N" no card. **D22h.9** (descoberto em campo): discovery D22f apontava pro frameset CVM antigo (0% cobertura no portal real); refeito via API REST do SRE (`/rest/sitePublico/pesquisar/documentosPublicados/{id}`) + endpoint de download ZIP (`/rest/download/zip/.../{uuid}`). Downloader extrai PDF do ZIP por magic bytes; dedup ainda pelo sha do PDF. `scripts/extrair_batch.py` filtra categoria não-Prospecto (Anúncios de Início são curtos demais pro seletor de páginas-chave) e usa throttle anti-RPM Groq.

### 2.3 Polish residual — **D22-polish** 🟡 (P2, ½ dia se quiser)

- 🟡 `news/ipe.py` — extensão `.csv` → `.zip` (CVM mudou em ~2026, achado lateral do D22a; conector está retornando lista vazia silenciosamente para parte do IPE).
- 🟡 `agents/tools/screener_tool.py` — copiloto não menciona `taxa_estimada=True` quando aplicável.
- 🔴 `_docs/manual_metricas_ofertas_primarias.md` — definição matemática rigorosa por critério (referenciado desde D12, nunca escrito formalmente; lógica está dispersa em comentários de `scoring.py` + `distribuicoes.py`).

### 2.4 Tools LangGraph não extraídas — 🔴 (P2, cosmético)

`news_rag_tool.py`, `macro_calendar_tool.py`, `xai_oferta_tool.py`, `lastro_tool.py`, `primario_secundario_tool.py` — copiloto funciona sem; são refactor de organização. Empurrar para v1.

### 2.5 Entrega final — **D22h (28/05)**

Demo + deck + README atualizado. Sem código novo.

#### Preparar para a demo (manhã do dia 28/05)

Não tem cron — o pipeline de prospecto é stateful local (SQLite + PDFs em
filesystem + chave Groq no `.env`). Manhã da apresentação, rodar:

```powershell
cd C:\Users\User\Documents\case
.venv\Scripts\python.exe -m scripts.baixar_prospectos --top 100 --tipo all
.venv\Scripts\python.exe -m scripts.extrair_batch --tipo all --limite 100 --modelo llama-3.1-8b-instant --throttle 3
npm run dev
```

Conferir no Screener: ofertas com selo verde ✔ (taxa do prospecto) vs ⓘ amarelo
(estimada). Hover do ✔ mostra trecho citado + página + link público pro PDF.

Notas:
- **Sem `--forcar`**: idempotência por (pdf_id, modelo) pula extrações OK do
  dia anterior — economiza cota Groq.
- **Cota Groq reseta diariamente 00:00 UTC** (21:00 BRT). Manhã da demo já tem
  cota fresca de ambos modelos (70B 100k TPD + 8B 500k TPD).
- **Fallback se cota acabar:** o Screener degrada para o caminho D19 (taxa
  estimada por tipo + curva DI) automaticamente. Demo não quebra.

---

## 3. Política do LLM (estável desde 15/05)

> Trocado Ollama local (`qwen2.5-coder:7b`) por Groq API hospedada em 15/05. Motivo: cold-start de ~20-30s travava UX do `/xai`. Groq tem free tier sem cartão, latência ~150ms (LPU), API OpenAI-compatible. Configuração: `GROQ_API_KEY` em `backend/.env` (chave em https://console.groq.com/keys); modelo via `GROQ_MODEL` (default `llama-3.1-8b-instant`; alternativa `llama-3.3-70b-versatile` para extração estruturada).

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

Todos esses números vêm de `math_engine` sobre dados das fontes reais. O LLM recebe os números prontos e produz a interpretação textual sobre eles.

---

## 4. Política de fontes / mocks

- **Fluxo principal = dados reais.** `mock_data.py` nunca é fonte primária.
- **Modo demo offline (opt-in)** via header `X-Demo-Mode: 1` ou env `DEMO_MODE=1`. Quando ativo, exibir selo "DEMO MODE — dados sintéticos" e marcar `fonte: "mock_demo"` no payload.
- **Sem mock silencioso.** Falha de fonte em modo normal retorna 503 com `{"erro", "fonte_indisponivel": "...", "dica": "..."}` — UI renderiza banner via `ErroFonte`.

---

## 5. Limitações Declaradas

- **Dependência de APIs públicas** (CVM, BACEN, ANBIMA pública, BRAPI free tier). Falhas externas afetam o sistema.
- **Cobertura parcial de RV** — apenas ofertas primárias formalmente em distribuição na CVM R160. Sem cobertura de book-building privado.
- **Ausência de dados institucionais privados** — sem feeds proprietários da Bloomberg, Refinitiv, etc.
- **Limitação de profundidade histórica** — notícias e cotações têm janela limitada pelo cache e pela política dos feeds.
- **Simplificações de modelagem** — scoring é multi-critério ponderado simples; XAI é explicativo, não preditivo SHAP completo; `anomaly.py` usa regras estatísticas simples + thresholds, não ML supervisionado.
- **B3 oficial fora do v0** — usa BRAPI como proxy para cotação RV (free tier sem token cobre ações líquidas: PETR4, VALE3, ITUB4 etc.); integração institucional fica para v1.
- **Cotação de FII no paywall do BRAPI** (descoberto em D22-polish.6, 23/05). BRAPI passou a exigir `BRAPI_TOKEN` (plano pago) para QUALQUER ticker FII (`XYZ11`) — free tier devolve 401. `EmissaoFII.cotacao_atual` fica `None` no fluxo CVM real. **Mitigação:** UI já trata o campo como opcional (não renderiza quando vazio); VP da cota continua vindo do Informe Mensal CVM e alimenta o critério "Prêmio/desconto vs VP" do scoring com `vp_cota_atual`. Alternativas para v1: token pago BRAPI, Yahoo via `XPLG11.SA`, scrape StatusInvest.
- **Cotação de ações pequenas também caiu no paywall BRAPI** (mesmo dia). Tickers ilíquidos (vimos GOLL4) voltam 401. Impacto: `OfertaRV.cotacao_atual` fica `None` para alguns ativos. Os campos do mapper já são `None`-safe.
- **Amostra pequena nas métricas derivadas** — IPO/FO brasileiro tem volume baixo (poucas dezenas/ano). Z-scores, percentis e excess returns calculados sobre N<20 carregam ruído. **Mitigação:** cada métrica derivada expõe `amostra` e `confianca` no payload; anomalias em critérios `confianca: baixa` são marcadas "indicativa, não acionável" no `opportunity.py`.
- **R160 não publica taxa/indexador/prazo** — em RF essas saem do prospecto. Hoje 100% das ofertas RF têm `taxa_estimada=True` via heurística por tipo + curva DI. Pipeline em §2.2 destrava isso para ≥ 15 ofertas.
- **Taxa adm de FII via proxy** — `Taxa_Adm_Pagar/PL × 12` empiricamente calibrada (p25/p50/p75 batem com mercado), mas não é a taxa contratual do prospecto.
- **Colinearidade entre critérios** — alguns capturam o mesmo fator econômico (tamanho ↔ score coordenador; gestora FII ↔ custos). Não rodamos PCA na v0. **Plano v1:** correlação ex-post com N≥50 + ajuste de pesos.

### Tabela de benchmark e confiança (excess return)

| Benchmark disponível | Granularidade | Confiança |
|---|---|---|
| Índice setorial B3 (IBOV Materials, Financials, etc.) | alta | `alta` |
| IFIX por segmento | média-alta | (n/a — cortado em D12) |
| IBOV total como fallback | baixa | `media` |
| Sem benchmark disponível | — | `baixa` (`excess_return` omitido) |

---

## 6. Justificativa Arquitetural

- **Next.js + FastAPI** em vez de Streamlit puro — flexibilidade analítica, melhor UX interativa, separação clara front/back testável.
- **Python como núcleo analítico/IA** — pandas, scikit-learn, SHAP, langchain.
- **LangChain/LangGraph na orquestração** do copiloto — workflow declarativo (router → tools → synthesizer).
- **Groq hospedado** sobre Ollama local — LPU ~150ms, free tier sem cartão, API OpenAI-compatible. Eliminou cold-start de 20-30s que travava o Raio-X.

---

## 7. Histórico — referência (D1 → D22f)

| Bloco | Data | Commit | Entrega |
|---|---|---|---|
| D1 | 10/05 | — | Decisões fechadas: sem-mock-silencioso · demo opt-in · BRAPI mantido (B3 cortado) · doc v4 |
| D2-D3 | 11-12/05 | — | `llm_client.py` (wrapper); copiloto + síntese executiva + sentiment qualitativo |
| D4 | 13/05 | — | `bcb.py`: Focus IPCA via Olinda; IPCA 12m via SGS 4427 |
| D5-D6 | 13-14/05 | — | PDF analítico `/relatorio` + CSS print + síntese LLM + botão exportar |
| D7 | 14/05 | — | Política sem-mock frontend: `ErroFonte` + `SeloDemo` + `api.ts` propaga erro |
| D8 | 14/05 | `1c3cedc` | CVM IPE no news collector + dedupe SequenceMatcher + score match emissor |
| D9-D10 | 14/05 | `7912ea0` | Calendário macro real: COPOM + IPCA IBGE + leilões Tesouro |
| D11 | 14/05 | `9b8bdf8` | `sentiment_analyzer.py` + decomposição XAI aditiva via math_engine |
| D12 | 14/05 | `3654a50` | Critérios v2 derivados + refactor 3 camadas + manual de métricas |
| D13/13.5 | 14/05 | `57245a3` | `core/scoring.py` + `core/anomaly.py` (3 detectores) + 63 testes novos |
| D14 | 14/05 | `57245a3` | Coordenadores no Raio-X + `SeloConfianca` |
| D14.5 | 14/05 | `f1852fd` | `core/opportunity.py` — composição score+anomaly |
| D15 | 15/05 | `ef4f75e` | Raio-X variante `?tipo=rv` + endpoint `/api/v1/offer/rv/{id}/xai` |
| D16 | 15/05 | `933c4db` | Compare UI multi-tipo `?tipo=rf|rv` |
| Migração LLM | 15/05 | `b3b5074` | Ollama → Groq (`llama-3.1-8b-instant`) |
| D17 | 15/05 | `92d6f10` | Disclaimer regulatório fixo + modal de aceite |
| D18 | 15/05 | `a00c123` | "Ver fonte" em cada número (popover) + catálogo `fontes.ts` |
| D19 | 18/05 | `114c197` | Screener consome CVM R160 real + selo `taxa_estimada` |
| D20 | 19/05 | `491e2fd` | Pipeline FII completo (CVM R160 + Informe Mensal) + tela `/fiis/emissoes` |
| D21 | 20/05 | `fe6f11b`, `f9a9a1b` | Skeletons + empty states + README reescrito + nota no parecer + tabela status kickoff |
| D22a | 20/05 | `f64a77e` | Spike cobertura IPE (1%) + pivot para enriquecer R160 |
| D22b | 20/05 | `288766b` | R160 enriquecido (RF): 11 campos estruturais + bloco Estrutura no Raio-X/Compare |
| D22c-fii | 20/05 | `cb0a80e` | R160 enriquecido (FII): 9 campos do slice FII + bloco Estrutura no Compare |
| D22d-rv | 20/05 | `1b98781` | RV bug-fix: filtro por Status_Requerimento + ticker via BRAPI search + colunas vivas no `/renda-variavel` |
| D22e | 21/05 | `d084b8f` | Storage do pipeline de prospecto: SQLite + ORM (`ProspectoPDF`, `ProspectoExtracao`) + repos com dedup sha256 e upsert por modelo + CLI `init_db` |
| D22f | 21/05 | `fdd93fc` | Discovery (3 vias: emissor / scraping CVM / fundos.cvm) + downloader streaming com dedup global + CLI `baixar_prospectos` com CSV de cobertura |
| D22g | 21/05 | `74cd897` | Pipeline de extração LLM completo: schemas Pydantic + pdf_extractor (pymupdf + fallback + seletor) + extraction_client (instructor+Groq 70B JSON-mode) + validador §4.4 + orquestrador idempotente. 31 testes novos. |
| D22h | 22/05 | `34bc8f8` | Wire em `cvm_to_oferta.mapear()` via `repo_ext`; `Oferta` ganha `taxa_trecho`/`taxa_pagina`; selo "✔ prospecto" no Screener/Raio-X/Compare; `scripts/extrair_batch.py` orquestra extração em lote. **D22h.9**: discovery D22f reescrito para API REST do SRE (`/rest/sitePublico/...`) — frameset antigo foi descontinuado; cobertura saltou de 0% → 90% no portal real. Downloader extrai PDF de ZIP. 11 testes novos. |

---

## 8. Convenções

✅ feito · 🟡 existe mas precisa refazer · 🔴 falta criar · ❌ cortado do escopo.
