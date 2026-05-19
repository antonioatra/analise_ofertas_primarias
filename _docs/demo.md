# Demo — O que o projeto faz

> **Plataforma auditável de análise contextual de ofertas primárias** — renda fixa e renda variável.
> Mais do que comparar valores: mostra **de onde vem cada número** e responde perguntas em linguagem natural, sempre com fonte citada.

---

## Em uma frase

Um sistema que coleta ofertas primárias de **renda fixa** (Debêntures, CRI, CRA, CDB, LCI, LCA, LF) e **renda variável** (IPO, Follow-on, Re-IPO, BDR, emissão primária de FII) entre BTG, XP e benchmarks, **classifica e contextualiza** cada oferta a partir de critérios estruturais, desvios relativos ao histórico comparável e contexto macroeconômico — e responde perguntas do assessor em **linguagem natural**, citando fonte, data e link.

> Escopo conforme TAPI: *"ofertas primárias de ativos de renda fixa **e renda variável**"*.

---

## As 9 telas do sistema

Cada tela carrega o status do dado que consome. Política do projeto: **nada de mock silencioso** — se a fonte real cai, a UI mostra erro claro (`ErroFonte`) em vez de mascarar com dado fake.

### 1. Dashboard Macro — ✅ 100% real
Cenário do dia: SELIC, IPCA, CDI, curva DI e eventos próximos (COPOM, IPCA, leilões do Tesouro). Badge "● BCB AO VIVO" no header. Fontes: BCB SGS, IBGE, BCB Olinda, cronograma do Tesouro.

### 2. Screener de Renda Fixa — ✅ CVM real (estrutura) + 🟡 taxa estimada
Lista filtrável de todas as ofertas primárias de RF em distribuição na CVM Resolução 160 — emissor, CNPJ, tipo (Debênture / Debênture Incentivada / CRI / CRA / LF), coordenador líder, datas, volume e flags `incentivada`/`sustentável` reais (badge "● CVM R160 REAL"). Filtros por tipo, distribuidor, indexador, prazo e janela de reserva.
**Taxa e indexador são estimados** por tipo a partir da curva DI ao vivo (BCB) + tabela de prêmio crédito calibrada — cada linha carrega o ícone `ⓘ` "Taxa estimada — ver prospecto". O número definitivo só sai no prospecto.

### 3. Tela de Renda Variável — ✅ estrutura CVM real + 🟡 cotação em revisão
Lista filtrável de IPOs, Follow-ons, Re-IPOs e listagens BDR — dados estruturalmente reais via CVM Resolução 160 (emissor, CNPJ, ticker, tipo, coordenador, volume, datas, status). Filtros por tipo, status (em distribuição / bookbuilding / encerrada) e busca por emissor/ticker. Cada linha tem atalho para o Raio-X RV. Cotação atual via BRAPI (sob revisão; substituição planejada em v1).

### 4. Raio-X (XAI) — Renda Fixa — ✅ motor real, input com taxa estimada
Decompõe a taxa em camadas explicáveis: **Curva DI base → Prêmio crédito → Prêmio de prazo → Sentimento 30d → Residual emissor**. O assessor entende de onde vem cada bp da taxa.
Motor 100% real: curva DI (BCB ao vivo), prêmio crédito (tabela calibrada vs ANBIMA secundário), sentiment (Groq sobre CVM IPE real), síntese textual (Groq), confiança por driver via `SeloConfianca`. Quando o input vem com `taxa_estimada=true`, a confiança final do waterfall é degradada para `baixa` por construção e a UI mostra banner "Decomposição sobre taxa estimada".

### 5. Raio-X (XAI) — Renda Variável — ✅ motor real, input estrutural CVM real
Mesma lógica aplicada a IPOs/Follow-ons: waterfall de decomposição com fatores estruturais (valuation, momentum, qualidade contábil, sentimento de notícias).

### 6. Listagem de Emissões FII — ✅ CVM R160 real + 🟡 taxa adm via proxy
Lista filtrável de emissões primárias de cotas de FII e FIAGRO-FII em distribuição na CVM Resolução 160 (Anexo C — fundos fechados). Estrutura 100% real (emissor, gestor, administrador, volume, quantidade de cotas, datas, status — badge "● CVM R160 REAL"). Para FIIs **já listados emitindo nova série**, VP/cota e taxa de administração são enriquecidos via Informe Mensal Estruturado da CVM (`Taxa_Adm_Pagar / PL × 12` como proxy empírica da taxa contratual anualizada — p50 = 0,6% a.a., bate com a faixa real do mercado). FIIs em 1ª emissão saem sem VP/taxa (fundo ainda não opera) e o scoring degrada `confianca` por construção. Filtros: busca por fundo/gestora/administrador, checkbox "apenas listados". Seleção de 2 → deep-link para `/compare?tipo=fii_emissao`.

### 7. Comparador head-to-head (multi-tipo)
Coloca duas ofertas lado a lado, critério por critério, com vencedor e justificativa em cada linha.

**`?tipo=rf` — 8 critérios (Renda Fixa)**
1. TEA (taxa efetiva anual) — **30%**
2. Score de oportunidade — **20%**
3. Rating de crédito — **15%**
4. Qualidade do lastro (CRI/CRA) — **10%**
5. Prêmio primário ↔ secundário — **10%**
6. Janela de reserva (urgência) — **5%**
7. Valor mínimo — **5%**
8. Incentivo fiscal (IR PF) — **5%**

**`?tipo=rv` — 5 critérios base + 2 só em Follow-on (7 no total)**
1. Tamanho normalizado por percentil — **10%**
2. Score do coordenador líder (volume YTD na CVM R160) — **20%**
3. Amplitude da faixa de preço — **15%**
4. Lock-up de controladores — **10%**
5. Excess return histórico do setor — **20%**
6. Desconto vs tela *(só Follow-on)* — **12,5%**
7. Diluição *(só Follow-on)* — **12,5%**

*Score do coordenador líder vem do volume agregado por CNPJ na R160 dos últimos 12 meses, com cache de 90 dias e degradação consciente quando a amostra é pequena. Excess return usa o índice setorial B3 quando disponível e cai para Ibov como fallback (com a confiança rebaixada de `alta` para `media`).*

**`?tipo=fii_emissao` — 5 critérios (Emissão primária de FII) — ✅ ponta-a-ponta CVM real desde 19/05**
1. Tamanho da emissão — **15%**
2. Score da gestora (volume 36m + nº emissões + taxa de conclusão) — **25%**
3. Taxa de administração percentilizada — **25%**
4. Prêmio/desconto sobre VP da cota — **20%**
5. Custos totais de distribuição — **15%**

*Volume da emissão e gestora vêm do R160 (Anexo C). VP/cota e taxa de adm vêm do Informe Mensal Estruturado da CVM via proxy `Taxa_Adm_Pagar/PL × 12` empiricamente calibrada (p50=0,6%a.a., bate com a faixa real). FIIs em 1ª emissão saem sem VP/taxa — scoring degrada `confianca` por construção. DY (dividend yield) **não entra** hoje — decisão 19/05 adiou para v1 (Informe Mensal ainda tem histórico curto + DY projetado depende de prospecto).*

### 8. Co-piloto conversacional — ✅ real para macro/calendário/notícias
Chat onde o assessor pergunta em português:
> *"Quais debêntures incentivadas BTG estão quentes hoje?"*

O agente decide qual ferramenta chamar (screener, macro, notícias) e responde citando **fonte, data e link**. LLM via Groq (`llama-3.1-8b-instant`). Real ponta-a-ponta quando a pergunta é sobre macro / calendário / notícias; quando é sobre uma oferta RF específica, o input ainda é curado (em flight até 28/05).

### 9. Relatório PDF analítico — ✅ macro real + síntese Groq real
PDF pronto para cliente: resumo executivo (Groq), panorama macro (BCB/IBGE), curva DI real, raio-x da oferta e síntese interpretativa. As ofertas detalhadas seguem o estado do Screener.

---

## Diferenciais arquiteturais

| Diferencial | O que faz |
|---|---|
| **Classificação em 3 camadas explicáveis** | Score estrutural + desvio relativo frente ao histórico comparável + contexto macro — cada camada auditável separadamente, sem caixa-preta |
| **Notícias com sentimento agregado** | Lê CVM IPE + RSS, deduplica via `SequenceMatcher`, calcula sentimento 30d do emissor |
| **Calendário macro inteligente** | Alerta quando a oferta fecha perto de COPOM, IPCA ou leilão do Tesouro |
| **Comparador multi-tipo** | RF, RV e emissão primária de FII no mesmo motor de decomposição |
| **Compliance embutido** | Disclaimer regulatório fixo (CVM Res. 19/20) + modal de aceite no primeiro acesso + botão "Ver fonte" nos números do Dashboard, Raio-X (RF e RV), Comparador e Relatório (popover com origem, data, amostra, confiança). Screener e lista de RV exibem o selo de fonte agregado no header. |
| **Política sem-mock-silencioso** | Se a fonte real cai, UI mostra erro claro em vez de mascarar com dado fake |

---

## Maturidade dos dados (19/05/2026)

A regra do projeto é **explicitar a fronteira** entre dado real e dado curado. Em modo demo offline (opt-in via `DEMO_MODE=1`), todas as telas ganham selo "DEMO MODE — dados sintéticos".

| Camada | Estado | Fonte / Observação |
|---|---|---|
| Macro (SELIC, IPCA, CDI, curva DI) | ✅ Real | BCB SGS, IBGE — APIs públicas estáveis |
| Calendário macro (COPOM, IPCA, leilões) | ✅ Real | BCB conteudo + IBGE v3 + cronograma anual do Tesouro |
| Notícias do emissor + sentiment 30d | ✅ Real | CVM IPE prioritário + RSS, dedupe via `SequenceMatcher`, score qualitativo via Groq |
| Estrutura da oferta (emissor, tipo, datas, coordenador, sindicato) | ✅ Real | CVM Resolução 160 (cache 24h, atualização diária) |
| **Estrutura da emissão FII (fundo, gestor, administrador, volume, qtde cotas, datas)** | ✅ Real | CVM R160 Anexo C — slice "Cotas de FII"/"Cotas de FIAGRO-FII" |
| **VP/cota + taxa adm de FIIs listados** | ✅ Real | Informe Mensal Estruturado da CVM (`Taxa_Adm_Pagar/PL × 12` como proxy empírica, p50=0,6%a.a.) |
| Tesouro Direto (leilões agendados, taxas, PUs) | ✅ Real | Tesouro Transparente / open data |
| Decomposição XAI do Raio-X | ✅ Real | Curva DI base (BCB), prêmio crédito calibrado vs ANBIMA secundário, sentiment Groq sobre CVM IPE+RSS, prêmio prazo (heurística capada), residual emissor (fechamento matemático), confiança por driver propagada na UI |
| Síntese textual (Raio-X, Relatório, Co-piloto) | ✅ Real | Groq `llama-3.1-8b-instant` — sem fallback silencioso (503 quando indisponível) |
| Cotação ações / Ibov (benchmark RV) | 🟡 Em revisão | BRAPI free tier — parceiro sinalizou em 15/05 dúvidas de confiabilidade; substituir é tarefa de v1 |
| **Taxa, veredito, urgência e lastro detalhado da oferta RF** | 🟡 Curado determinístico | Depende do prospecto PDF — ver detalhe abaixo |
| Curva de referência 12m no Raio-X | 🟡 Stub determinístico | Em transição para curva DI/IPCA real (BCB) sobreposta à taxa — ver detalhe abaixo |
| Custos de estruturação/distribuição de FII | 🟡 Não publicado | Só no prospecto PDF — critério `_criterio_custos_fii` marca empate quando ausente |

### Por que a oferta-mãe RF é curada

A CVM Resolução 160 publica a **estrutura** da oferta em CSV/JSON (emissor, CNPJ, tipo, volume, datas, coordenador, link do prospecto). Mas o que **decide** a oferta — a **taxa** (ex.: "IPCA + 6,80%"), o **lastro detalhado** (devedor real, concentração, setor para CRI/CRA), conversibilidade, garantias — está dentro do **prospecto PDF**, com dezenas a centenas de páginas e sem layout padronizado entre emissores/distribuidores.

Pipeline próprio (download → OCR → LLM com extração estruturada → calibração vs rating/setor → cache) foi **conscientemente cortado do v0** porque:
- A oferta-mãe é o **input de todo o resto** — uma taxa errada contamina XAI, scoring, comparador e relatório.
- LLM em extração estrutural alucina sem human-in-the-loop.
- 22 dias úteis de prazo TAPI ≠ projeto à parte de extração documental.

**Caminho escolhido:** construir o motor sobre dados reais nas camadas auditáveis (BCB, IBGE, CVM IPE, ANBIMA, Tesouro, calendário macro) e usar `gerar_ofertas_mercado(seed=42)` como fixture curada com taxas realistas. Decisão registrada em `backend/api/main.py:90`.

- **Afeta:** Screener, Raio-X (input), Comparador, Scoring/Anomaly/Opportunity, Relatório PDF, Co-piloto sobre oferta específica.
- **Não afeta:** Dashboard Macro, Co-piloto sobre macro/calendário/notícias, a **decomposição XAI como método** (matemática + curva DI real + prêmio crédito calibrado + sentiment real + confiança por driver — idêntico com oferta real; o que é curado é o input).

Para virar produção real é uma **troca pontual** no produtor de `Oferta`: o resto do motor consome o objeto independente de onde ele veio. O custo está em construir o produtor (scraping de vitrine + extração de prospecto PDF), não em refazer o motor.

### Por que `historico_12m` é stub

Oferta primária é um **evento pontual** (janela de distribuição), **não** papel continuamente negociado. O histórico que faria sentido seria do secundário pós-listagem (ANBIMA tem por emissor/série, não por oferta) ou da curva de referência — esta já está real no Dashboard. B3 oficial (boletim D-1, COTAHIST) ficou fora do v0 por custo de integração. O sufixo `_stub` em `gerar_historico_oferta_stub` é marca de auditoria deliberada — não alimenta nenhum cálculo, é apenas placeholder visual.

---

## Roteiro de demo (5 min)

1. **Dashboard** → badge "● BCB AO VIVO", SELIC e IPCA do dia, próximo COPOM.
2. **Screener RF** → badge "● CVM R160 REAL", filtro "Debênture Incentivada + BTG + IPCA+" → ofertas primárias reais da CVM. Tooltip `ⓘ` da taxa explica que é estimada (tipo + curva DI + tabela de prêmio crédito).
3. **Raio-X** sobre uma oferta → taxa decomposta em 5 fatores. Banner amarelo "Decomposição sobre taxa estimada", confiança final cai para `baixa`. Clico em "Ver fonte" → popover com origem do número.
4. **Comparador** → 2 ofertas lado a lado, critério por critério.
5. **Tela RV** → IPOs/Follow-ons em distribuição direto da CVM Resolução 160.
6. **Emissões FII** → emissões primárias reais da CVM (R160 Anexo C); FIIs listados com VP/taxa adm via Informe Mensal; seleção de 2 → compare FII com 5 critérios.
7. **Co-piloto** → pergunto *"o que mudou nos emissores hoje?"* → resposta natural citando CVM IPE e data. Real ponta-a-ponta.
8. **Gerar relatório** → PDF analítico baixa (síntese Groq real + macro BCB/IBGE real).

---

## APIs externas — origem dos dados (por produto)

Endpoints reais consumidos pelo backend, agrupados por linha de produto. Toda oferta, preço, taxa, notícia ou indicador macro que aparece na UI vem de uma destas fontes.

### Renda Fixa (RF)
Ofertas primárias de Debêntures, Debêntures Incentivadas, CRI, CRA, FIDC, Notas Comerciais, Letras Financeiras.

- **CVM Resolução 160** — `https://dados.cvm.gov.br/dados/OFERTA/DISTRIB/DADOS/oferta_distribuicao.zip` — lista de ofertas em distribuição: emissor, CNPJ, tipo, datas, volume, coordenador, flags `incentivada`/`sustentável`, link do prospecto. *(`backend/ingestion/connectors/cvm.py:30`)*
- **CVM IPE** — `https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/IPE/DADOS/ipe_cia_aberta_{ano}.csv` — Fatos Relevantes / Comunicados / Avisos a Debenturistas (insumo de sentiment e co-piloto). *(`backend/ingestion/news/ipe.py:34`)*
- **BCB SGS** — `https://api.bcb.gov.br/dados/serie` — séries 1178 (SELIC), 433 (IPCA mensal), 4427 (IPCA 12m), 12 (CDI). Base da curva DI usada no **estimador de taxa do Screener** e na **decomposição XAI do Raio-X**. *(`backend/ingestion/macro/bcb.py:28`)*
- **BCB Olinda Expectativas (Focus)** — `https://olinda.bcb.gov.br/olinda/servico/Expectativas/versao/v1/odata` — expectativa Focus SELIC (série 4189) e IPCA fim-de-ano (contexto macro). *(`backend/ingestion/macro/bcb.py:29`)*
- **ANBIMA Mercado Secundário** — `https://www.anbima.com.br/informacoes/merc-sec-debentures/arqs/db{yymmdd}.txt` — taxas indicativas de debêntures no secundário (calibragem da tabela de prêmio crédito + cálculo de prêmio primário↔secundário). *(`backend/ingestion/connectors/secundario.py:33`)*
- **Tesouro Transparente** — `https://www.tesourotransparente.gov.br/ckan/dataset/df56aa42-484a-4a59-8184-7676580c81e3/resource/796d2059-14e9-44e3-80c9-2d9e30b405c1/download/precotaxatesourodireto.csv` — taxas e PU de LTN/NTN-F/LFT/NTN-B (curva de referência). *(`backend/ingestion/connectors/tesouro.py:24`)*

### Renda Variável (RV)
Ofertas primárias de IPO, Follow-on, Re-IPO e listagens BDR.

- **CVM Resolução 160** — mesmo endpoint da RF, slice diferente: IPO, Follow-on, BDR — emissor, CNPJ, ticker, tipo, coordenador, volume, datas, status. *(`backend/ingestion/connectors/cvm.py:30`)*
- **CVM IPE** — mesmo endpoint da RF, recortado por emissor com oferta de RV ativa. *(`backend/ingestion/news/ipe.py:34`)*
- **BRAPI** — `https://brapi.dev/api/quote/{tickers}` — cotação atual da empresa em follow-on (preço, delta dia, volume, market cap) + Ibovespa (`^BVSP`) como benchmark de contexto. Free tier 250 req/dia + cache TTL 5min. **Em revisão** (parceiro sinalizou em 15/05). *(`backend/ingestion/macro/brapi.py:28`)*

### Emissões primárias de FII
Cotas de FII e FIAGRO-FII em distribuição pública.

- **CVM Resolução 160 (Anexo C)** — mesmo endpoint da RF/RV, slice "Cotas de FII" e "Cotas de FIAGRO - FII": nome do fundo, CNPJ, gestor, administrador, volume, quantidade de cotas, datas, status, prospecto. *(`backend/ingestion/connectors/cvm.py:fetch_emissoes_fii_cvm`)*
- **CVM Informe Mensal Estruturado de FII** — `https://dados.cvm.gov.br/dados/FII/DOC/INF_MENSAL/DADOS/inf_mensal_fii_{ano}.zip` — ZIP com 3 CSVs (geral + complemento + ativo_passivo) entregue mensalmente por cada FII via FundosNET. Cache TTL 7d. Cobre 1292 FIIs ativos; fornece VP/cota, PL, taxa de adm anualizada (via proxy `Taxa_Adm_Pagar/PL × 12`), DY mensal, segmento e administrador para enriquecimento de emissões subsequentes. *(`backend/ingestion/connectors/cvm_fii.py`)*

### Comum aos dois (macro, calendário, notícias, IA)

- **BCB COPOM** — `https://www.bcb.gov.br/api/conteudo/app/copom/calendariocopom` — datas das próximas reuniões (alerta de calendário macro). *(`backend/ingestion/macro/calendar.py:37`)*
- **IBGE Calendário** — `https://servicodados.ibge.gov.br/api/v3/calendario?produto=9258` — datas de divulgação IPCA / IPCA-15. *(`backend/ingestion/macro/calendar.py:38`)*
- **RSS agregado** — G1 Economia, InfoMoney, Brazil Journal — dedupe via `SequenceMatcher` (ratio ≥ 0.85). *(`backend/ingestion/news/collector.py:35-37`)*
- **Groq API** — `llama-3.1-8b-instant` hospedado — síntese executiva (Relatório / Raio-X), co-piloto conversacional, sentiment qualitativo (-1..+1) sobre notícias do emissor. Único output numérico permitido ao LLM. *(`backend/ml/llm_client.py:10`)*

---

## Fora do escopo

- **Mercado secundário amplo** — entra apenas como referência (cálculo de prêmio primário↔secundário, marcação de RV).
- **Execução / transmissão de ordens** — sistema é decisório e analítico, não transacional.
- **Bookbuilding proprietário** — não simulamos o processo institucional de formação de preço.
- **Integração Bloomberg / Refinitiv / B3** — usamos fontes públicas (CVM, BCB, IBGE, Tesouro, BRAPI), não terminais profissionais.
- **OCR automatizado de prospectos** — extração estruturada de prospectos PDF não está implementada.
