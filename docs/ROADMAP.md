# Roadmap — Passos futuros

> Itens conscientemente cortados do v0 para caber no prazo de entrega, ordenados por relação **impacto/esforço**.

## v1 — Primeiros 30 dias pós-entrega

### 1. RV — campos de prospecto (alta prioridade, ~6-8h)

Hoje a tabela de RV expõe estrutura R160 (emissor, coordenador, volume, status) mas falta o conteúdo analítico do prospecto preliminar. Estender o pipeline D22h (que hoje cobre RF + FII) para RV:

- `prospecto_schemas.py` ganha `TermosOfertaRV` Pydantic com:
  - `preco_minimo` / `preco_maximo` / `preco_definido` (faixa indicativa)
  - `lockup_meses` (lock-up controladores)
  - `qtd_acoes_existentes` (calcular diluição vs `numero_acoes_ofertadas`)
  - `free_float_pos_pct`
  - `lote_suplementar_pct` / `lote_adicional_pct`
  - `destinacao_recursos` (texto livre)
  - Citação `pagina_dos_termos` + `trecho_dos_termos`
- `pdf_extractor.py` ganha `TERMOS_RV` com regex de páginas-chave RV ("faixa indicativa", "lock-up", "recursos serão destinados", "diluição", "lote suplementar")
- `extraction_client.py` ganha `extrair_termos_rv` com system prompt específico
- `cvm_to_oferta_rv.py` (novo) consome `OfertaRV` + extração e devolve enriquecido
- UI: bloco "Dados do Prospecto" no `/raio-x?tipo=rv` com 6-7 campos novos + link pro PDF

### 2. RV — quick-wins reaproveitando infra existente (~45min)

- `OfertaRV.setor` via BrasilAPI/CNAE — reusa `connectors/cnpj.py`. Hoje setor só sai do BRAPI quando ticker existe; com CNAE pega ~100%.
- `OfertaRV.destinacao_recursos` direto do R160 — campo já existe em `OfertaCVM`, só propagar no mapper RV.

### 3. FII — Lastro Decoder real (alto valor, ~4h)

CDA Trimestral CVM (`dataset/fii-doc-cda`) tem composição detalhada por FII: cada imóvel (com vacância, m², setor), cada CRI (devedor, rating, concentração). Único caminho para decompor lastro de FII de papel para além das fatias agregadas (`pct_tijolo/papel/fof/caixa`) que já temos.

- Conector novo `connectors/cvm_fii_cda.py` (TTL 90d, ZIP por trimestre)
- Schema `LastroFII` (similar ao `Lastro` RF, mas multi-ativo)
- UI: bloco "Composição" no `/raio-x?tipo=fii_emissao` com top 5 ativos + HHI de concentração

### 4. Cotação de FII e ações ilíquidas (depende de paywall)

BRAPI free tier não cobre FII desde ~22/05/2026; tickers como GOLL4 também caíram. Opções:

- **BRAPI token pago** (~R$ 39/mês — libera FII e ações ilíquidas)
- **yfinance** (Python lib, gratuito, suffix `.SA`) — **recomendado** pelo custo zero e manutenção razoável
- **Scrape StatusInvest** (frágil mas legal)

### 5. ANBIMA ETTJ (mid-prioridade)

Hoje a curva DI vem do BCB SGS (proxy). ANBIMA publica ETTJ pré/IPCA estruturada como referência institucional, mas o público é PDF; o JSON estruturado é paywall ANBIMA Data. Útil pra refinar `estimar_taxa` no `cvm_to_oferta.py` (hoje usa só CDI + spread fixo por tipo).

---

## v1+ — Backlog de produção

### 6. Cron / agendamento automatizado

Pipeline de prospecto é stateful local (SQLite + PDFs em filesystem + chave Groq no `.env`). Para automatizar diário:

- **Curto prazo**: Windows Task Scheduler com `.bat` rodando os 2 scripts
- **Longo prazo (cloud-ready)**: migrar SQLite → Postgres + PDFs → S3 + `GROQ_API_KEY` como secret. Aí qualquer scheduler de container funciona.

### 7. Métricas derivadas — PCA / ajuste de pesos

Colinearidade conhecida entre critérios (tamanho ↔ score coordenador; gestora FII ↔ custos). Quando o agregador R160 acumular N≥50 por tipo, rodar correlação ex-post + ajuste de pesos. Pesos atuais foram escolhidos manualmente reconhecendo essa colinearidade.

### 8. Scraping das vitrines de distribuidores

Hoje o universo cobre CVM R160 (ofertas reguladas). Para cobrir o que cada distribuidor efetivamente oferece ao cliente PF, precisamos cruzar com as vitrines das principais corretoras (BTG Investimentos, XP, Genial, etc).

- Playwright + parser dedicado por site
- Match com R160 via CNPJ emissor + série + data de início

### 9. Conectores de securitizadoras

OPEA, Habitasec, Vert publicam dados de lastro detalhado de CRI/CRA (devedor, concentração, performance histórica) que não estão na CVM. Conectores dedicados pra enriquecer o **Lastro Decoder** de RF além do que o R160 entrega.

### 10. Integração com agências de rating

S&P, Moody's, Fitch, Liberum, Austin publicam ações de rating em páginas públicas. Pipeline de scraping → histórico de rating do emissor com data + outlook. Hoje a estimativa de rating no XAI usa tabela curada por setor.

### 11. CVM ITR/DFP para fundamentos em RV

Para Follow-on, o assessor compara múltiplos do follow-on com a empresa em mercado. Integrar dados do **CVM Informações Periódicas (ITR/DFP)** dá P/L, EV/EBITDA, ROIC e margem reais sem depender de API paga.

### 12. B3 oficial para cotação institucional

Hoje usa BRAPI como proxy. B3 tem boletim D-1 e COTAHIST (parser fixed-width). Substitui BRAPI pra cotação institucional + Ibov fechamento sem rate limit.

### 13. Sentiment analyzer com modelo treinado

Hoje sentiment de notícia é via Groq llama-3.1-8b (-1 a +1 qualitativo). Modelo dedicado treinado em notícias financeiras BR (FinBERT pt-BR, ou fine-tune com dataset CVM IPE + corpus de mercado) reduziria ruído e custo de inferência.

### 14. Vitrine de listados (`/fiis`, screener amplo de ações)

Se o escopo do produto for expandido para incluir mercado secundário amplo (não só ofertas primárias em distribuição), seria preciso uma camada nova: `connectors/b3/listados.py`, `core/screener_listados.py`, e telas `/fiis/listados` + `/acoes`. Mantido fora do v0 por aderência estrita ao escopo de ofertas primárias.

### 15. LangGraph tools — refactor cosmético

Extrair tools dedicadas (`news_rag_tool.py`, `macro_calendar_tool.py`, `xai_oferta_tool.py`, `lastro_tool.py`, `primario_secundario_tool.py`) — copiloto funciona sem; é refactor puro de organização.

---

## Princípios para decidir v1

1. **Honestidade institucional > novas features**: cada v1 deve manter "Ver fonte" + selo de confiança + degradação consciente quando amostra é pequena.
2. **Política sem-mock-silencioso**: novas fontes obrigatoriamente retornam 503 quando caem, não fallback de fixture sem aviso.
3. **Sem dependência de pago se houver alternativa pública**: yfinance > BRAPI pago; CVM ITR/DFP > Refinitiv.
4. **Cada métrica derivada expõe `amostra` e `confianca`**: o usuário sabe quando um número é estatisticamente fraco.

---

**Última atualização:** 25/05/2026 · **Autor:** [Antônio Augusto Tavares Ribeiro André](https://www.linkedin.com/in/antonio-andr%C3%A9/)
