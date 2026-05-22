# Pipeline de Extração de Prospecto CVM — Plano D22-extracao

> **Reescrito 20/05/2026 (pós-D22c-fii).** Versão anterior era IPE-based e ficou inválida quando o spike D22a deu cobertura 1%. O texto abaixo é o plano de execução para o **pipeline opcional restante** até 28/05.
>
> O caminho IPE morreu como discovery primário. O caminho novo é **scraping `sistemas.cvm.gov.br/?ofertasdist`** combinado com o **`endereco_emissor_url`** (campo R160 hoje exposto graças ao D22b/D22c-fii).

---

## 1. Status pós-pivot D22a

**Já entregue (não fazer de novo):**

- ✅ **D22b** (`288766b`) — `OfertaCVM` lê 11 campos estruturais do R160 antes ignorados (`tipo_lastro`, `descricao_lastro`, `descricao_garantias`, `avaliador_risco`, `devedores_coobrigados`, `endereco_emissor_url`, `destinacao_recursos`, `agente_fiduciario`, `custodiante`, `escriturador`, `grupo_coordenador`). Mapper RF propaga; Raio-X RF + Compare RF expõem.
- ✅ **D22c-fii** (`cb0a80e`) — `EmissaoFII` espelha 9 campos do slice FII (mais `segmento`/`isin` via Informe Mensal). Mapper FII propaga; Compare FII expõe. Novo `numero_emissao_csv` substitui regex no nome.
- ✅ Spike de cobertura IPE (`scripts/spike_ipe_coverage.py` → 1%, [`spike_d22a_cobertura_ipe.md`](spike_d22a_cobertura_ipe.md)).

**Falta executar:** pipeline real PDF → LLM → DB. Todo o restante deste documento.

---

## 2. Por que isto ainda importa

O parecer sênior (§1.3) classificou esta peça como **"a diferença entre POC e produto"**. Hoje 100% das ofertas RF têm `taxa_estimada=True` via heurística por tipo + curva DI. O Raio-X degrada confiança final para `baixa` quando o input é estimado.

**Resultado esperado:** ≥ 15 ofertas no Screener com taxa real do prospecto + selo "✔ Taxa do prospecto · pg N" + popover citando o trecho do PDF. Restante segue estimado, com selo claro.

---

## 3. Premissa nova — como achar o prospecto

Três vias paralelas, ranqueadas por confiança (refinado em D22h.9 — campo bateu na descontinuação do portal antigo):

1. **`endereco_emissor_url` (do R160, hoje exposto)** — cobertura empírica baixa no slice em distribuição (vimos 0% nas 50 ofertas top em 22/05). Útil quando o emissor de RF expõe RI; FII raramente preenche.
2. **API REST do portal SRE público** — `GET /sre-publico-cvm/rest/sitePublico/pesquisar/documentosPublicados/{idRequerimento}` retorna lista `[{idDocumento, nome, valor (UUID), …}]`. **Esta é a via principal** (90% de cobertura no smoke 22/05). O endpoint `/rest/download/zip/nome/arquivos/identificadores/{uuid}` baixa ZIP com 1 PDF; o downloader detecta ZIP e extrai. _Histórico:_ na entrega D22f a via 2 mirava `sistemas.cvm.gov.br/?ofertasdist` via Playwright; o portal virou frameset hub (sem campo de busca) — D22h.9 reescreveu para a API REST direta.
3. **`web.cvm.gov.br/app/cvmweb/fii/consultacadastro` para FII** — fallback de cobertura para alguns administradores. Cobertura baixa no slice atual; mantido para FII de cadastro antigo.

Critério de decisão por oferta:
```
def descobrir_prospecto(cvm: OfertaCVM) -> URL | None:
    if cvm.endereco_emissor_url:
        url = tentar_via_emissor(cvm)  # 1
        if url: return url
    return tentar_via_scraping_cvm(cvm.numero_requerimento)  # 2 (API SRE)
```

---

## 4. Decisões arquiteturais

### 4.1 Banco — SQLite + SQLAlchemy 2.0
- Arquivo: `backend/data/case.db` (gitignored).
- Engine: `sqlite:///backend/data/case.db` com `check_same_thread=False`.
- ORM: SQLAlchemy 2.0 declarativo (já em deps).
- Migration: script `backend/data/init_db.py` que roda `Base.metadata.create_all()`. Drop-and-recreate quando schema mudar (dados regeneráveis a partir dos PDFs cacheados).
- **Por que não Postgres**: single-process FastAPI, sem multi-tenant. SQLite resolve em 0 configuração.
- **Por que não DuckDB**: OLTP-leve (lookup por ID, insert batch), não analytics.

### 4.2 PDF extraction
- **Primário**: `pymupdf` (`fitz.open(path).get_text("text")` por página). Born-digital, rápido, preserva ordem.
- **Tabelas se necessário**: `pdfplumber` (`page.extract_tables()`). Algumas taxas vêm em tabela.
- **Não usaremos**: marker, docling, OCR. Born-digital + LLM com 128k contexto resolve.
- Cada PDF vira: `paginas_json` (lista `{numero, texto}`) + heurística "qual página tem termos principais" (regex `taxa de juros`, `remuneração`, `indexador`, `spread`, `cupom`).

### 4.3 LLM extraction — Groq `llama-3.3-70b-versatile` + instructor
- Modelo: `llama-3.3-70b-versatile` (só para extração; sentiment/síntese continuam em `llama-3.1-8b-instant`).
- Lib: `instructor` (patch do `groq.Groq` com schemas Pydantic e retry automático).
- Anti-hallucination: prompt instrui `None` quando o campo não aparece literalmente.
- Custo: free tier Groq cobre 14.4k req/dia desse modelo; ~30k tokens entrada + 1k saída = ~5s. 30 ofertas = 3 min.

### 4.4 Validação automática (gate de qualidade)
Antes de virar `taxa_estimada=False`:
1. `taxa ∈ [spread_esperado_pp - 2, +15]` (rejeita hallucination grosseira).
2. `indexador ∈ {"CDI", "IPCA+", "Prefixado", "DI", "%CDI"}`.
3. `prazo_meses ∈ [6, 360]`.
4. 1 check falha → descarta extração, mantém estimativa, loga warning.
5. 2+ falhas → marca `extraction_status='QUARENTENA'`. Não usa.

### 4.5 Integração — único ponto de mudança consumidora
```python
def mapear(cvm: OfertaCVM, snap: MacroSnapshotBCB, hoje=None) -> Oferta | None:
    ext = repo_extracoes.obter_por_numero_requerimento(cvm.numero_requerimento)
    if ext and ext.extraction_status == "OK":
        return _oferta_de_extracao(cvm, ext, snap, hoje)
    return _oferta_estimada(cvm, snap, hoje)  # caminho atual
```
Mesma assinatura, zero breakage nos 287 testes.

---

## 5. Esquema SQLite

```sql
CREATE TABLE prospecto_pdf (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sha256 TEXT NOT NULL UNIQUE,
    url_origem TEXT NOT NULL,              -- URL pública do PDF
    via_descoberta TEXT NOT NULL,          -- 'emissor_url' | 'scraping_cvm' | 'fundos_cvm'
    cnpj_emissor TEXT,
    nome_emissor TEXT,
    categoria TEXT,                        -- 'Prospecto Definitivo' | 'Anúncio de Início' | ...
    data_documento DATE,
    path_local TEXT NOT NULL,              -- backend/data/pdfs/<sha>.pdf
    paginas INTEGER,
    baixado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX ix_prospecto_pdf_cnpj ON prospecto_pdf(cnpj_emissor, data_documento DESC);

CREATE TABLE prospecto_extracao (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    prospecto_pdf_id INTEGER NOT NULL REFERENCES prospecto_pdf(id),
    numero_requerimento TEXT NOT NULL,      -- chave de join com OfertaCVM
    cnpj_emissor TEXT NOT NULL,

    -- Extraídos (todos opcionais)
    taxa REAL,
    unidade TEXT,                           -- '%' | '% CDI'
    indexador TEXT,                         -- 'CDI' | 'IPCA+' | 'Prefixado'
    spread_pp REAL,
    prazo_meses INTEGER,
    ticket_minimo_brl REAL,
    rating_emissao TEXT,
    rating_agencia TEXT,
    coordenador_lider TEXT,
    coordenadores_demais TEXT,              -- JSON array como texto
    garantias TEXT,
    lastro_descricao TEXT,
    -- FII-only
    taxa_administracao_anual_pct REAL,
    segmento_prospecto TEXT,
    politica_distribuicao TEXT,

    -- Citação para auditabilidade
    taxa_pagina INTEGER,
    taxa_trecho TEXT,                       -- ±200 chars

    -- Auditoria
    extraction_status TEXT NOT NULL,        -- OK | QUARENTENA | FALHA
    extraction_confidence TEXT NOT NULL,    -- alta | media | baixa
    validation_errors TEXT,                 -- JSON
    extracted_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    llm_model TEXT NOT NULL,
    llm_raw_response TEXT
);

CREATE INDEX ix_prospecto_extracao_numero_req ON prospecto_extracao(numero_requerimento);
CREATE INDEX ix_prospecto_extracao_status ON prospecto_extracao(extraction_status);
```

Separar PDF de extração permite re-extrair sem rebaixar; hash garante dedup; `extracted_at` + `llm_model` versionam o histórico de tentativas.

---

## 6. Schemas Pydantic

```python
# backend/core/prospecto_schemas.py
from typing import Literal
from pydantic import BaseModel, Field

Indexador = Literal["CDI", "IPCA+", "Prefixado"]


class TermosOfertaRF(BaseModel):
    """Schema firme para extração via LLM. Todos opcionais — LLM instruído a
    retornar None quando não encontra literalmente no texto."""
    indexador: Indexador | None = Field(None, description="'IPCA+' para IPCA mais spread; 'CDI' para % CDI ou CDI + spread; 'Prefixado' para taxa nominal fixa.")
    spread_pp: float | None = Field(None, description="Spread em pp/ano sobre o indexador. 'IPCA+ 0,85%a.a.' → 0.85. 'CDI + 1,80%a.a.' → 1.80.")
    percentual_cdi: float | None = Field(None, description="Quando a remuneração é '% CDI' (ex: 108% CDI → 108.0). Use ESTE OU spread_pp, nunca ambos.")
    taxa_prefixada_pct: float | None = Field(None, description="Quando prefixado, taxa nominal anual ('12,5%a.a.' → 12.5).")
    prazo_meses: int | None = Field(None, description="Prazo total em meses. 7 anos → 84; 10 anos → 120.")
    ticket_minimo_brl: float | None = Field(None, description="Aplicação mínima em reais. 'R$ 1.000,00' → 1000.0.")
    rating_emissao: str | None = Field(None, description="Rating da emissão, não do emissor. 'AAA(bra)', 'AA+.br'. Múltiplos → o mais conservador.")
    rating_agencia: str | None = Field(None, description="'Fitch' | 'S&P' | \"Moody's\" | 'Liberum' | 'Austin'.")
    coordenador_lider: str | None = None
    coordenadores_demais: list[str] = Field(default_factory=list)
    garantias_resumo: str | None = Field(None, max_length=500, description="Resumo livre (até 500 chars) das garantias reais e fidejussórias.")
    lastro_descricao: str | None = Field(None, max_length=500, description="Para CRI/CRA: lastro (devedor, setor, concentração). Para Debênture: None.")
    # Auditabilidade
    pagina_da_taxa: int | None = Field(None, description="Página (1-indexed) onde aparece a taxa.")
    trecho_da_taxa: str | None = Field(None, max_length=300, description="Trecho original do PDF (citação exata, não paráfrase).")


class TermosEmissaoFII(BaseModel):
    """Variante para emissões primárias de FII. Foco diferente: taxa adm
    contratual + segmento declarado + política de distribuição."""
    taxa_administracao_anual_pct: float | None = Field(None, description="Taxa de adm anual contratual (ex: '1,15%a.a.' → 1.15). NÃO confundir com taxa de gestão/performance.")
    segmento_prospecto: str | None = Field(None, description="Segmento declarado: 'Tijolo - Logística', 'Recebíveis (CRI)', 'Fundo de Fundos', 'Híbrido'.")
    politica_distribuicao: str | None = Field(None, max_length=300, description="Política de distribuição (frequência + percentual mínimo).")
    ticket_minimo_brl: float | None = Field(None)
    custo_estruturacao_brl: float | None = Field(None, description="Custo total de estruturação (absoluto em BRL).")
    custo_distribuicao_brl: float | None = Field(None, description="Custo total de distribuição (absoluto em BRL).")
    coordenador_lider: str | None = None
    coordenadores_demais: list[str] = Field(default_factory=list)
    pagina_da_taxa_adm: int | None = None
    trecho_da_taxa_adm: str | None = Field(None, max_length=300)
```

**Prompt template (resumido):**
```
Você é um extrator de termos de prospectos de oferta pública brasileira (CVM R160).
Extraia os campos do schema a partir do texto do PDF abaixo.

Regras:
1. Campo NÃO no texto → None. NÃO infira.
2. Spreads negativos não existem em RF privada — se achar, None.
3. Para "X% do CDI" use percentual_cdi. Para "CDI + Y%" use spread_pp.
4. Cite o trecho EXATO (não paráfrase) em trecho_da_taxa.

Texto:
=== Página N === ...
```

---

## 7. Política de fallback (DB ↔ estimativa)

| Estado no DB | UI Screener | Raio-X | Selo |
|---|---|---|---|
| `OK` + `confidence='alta'` | Taxa firme + link da página | Confiança final `alta`; banner some | ✔ Taxa do prospecto · pg N |
| `OK` + `confidence='media'` | Taxa firme + ⓘ | Confiança final `media`; banner curto | ✔ Taxa do prospecto (revisar) |
| `QUARENTENA` | Estimativa (fallback) | Mantém degradação | Taxa estimada (extração descartada) |
| Sem registro | Estimativa (caminho atual D19) | Mantém degradação | Taxa estimada |

Confiança decidida no salvar:
- `alta`: 0 erros de validação **e** `trecho_da_taxa` não-vazio.
- `media`: 0 erros **e** `trecho_da_taxa` vazio (achou número, não citou trecho).
- `baixa` ou `QUARENTENA`: 1+ erros.

---

## 8. Tasks por bloco — cronograma D22e → D22h

Cada bloco é **½ a 1 dia**. Sequencial; cada um destrava o próximo.

### D22e — Storage (½ dia) ✅ (21/05, commit `d084b8f`)
- [x] Deps: `pymupdf>=1.24`, `pdfplumber>=0.11`, `instructor>=1.6` adicionadas em `backend/requirements.txt`. Playwright já estava em 1.48.
- [x] `backend/data/database.py` — `Base` declarativa + engine/sessionmaker singletons + context manager `sessao()`.
- [x] `backend/data/models_db.py` — ORM `ProspectoPDF` (sha256 UNIQUE) e `ProspectoExtracao` (UniqueConstraint pdf+modelo, para coexistência de extrações com modelos diferentes).
- [x] `backend/data/init_db.py` — CLI `python -m backend.data.init_db [--recreate]`.
- [x] `.gitignore` += `backend/data/case.db` (+ journal/wal/shm) e `backend/data/pdfs/`.
- [x] `backend/data/repos.py` — `RepoProspectoPDF.inserir_se_novo` (idempotente por sha) + `RepoProspectoExtracao.obter_por_numero_requerimento` / `salvar` (upsert por pdf+modelo) / `quarentenar`. Helpers `sha256_de_bytes/arquivo`.
- [x] `backend/tests/test_storage.py` — 10 testes em `:memory:` cobrindo schema, UNIQUE sha256, idempotência, upsert, coexistência de modelos, quarentena, ordenação por mais recente.

### D22f — Discovery + Download (1 dia) ✅ (21/05, commit `fdd93fc`)
- [x] `backend/ingestion/connectors/prospecto_discovery.py` — 3 vias resilientes: (1) `tentar_via_emissor(url)` GET + BS4 com `_score_link_prospecto` (PDF + tokens prospecto, filtro negativo ata/assembleia/relatorio); (2) `tentar_via_scraping_cvm(num_req)` Playwright Firefox via fetcher injetável (default resolvido no body → permite monkeypatch sem binário do Playwright nos testes); (3) `tentar_via_fundos_cvm(cnpj)` cadastro CVMWeb FII com score ≥ 5 (PDF + token). Orquestrador `descobrir()` com throttle 2s e ativação fundos_cvm FII-aware.
- [x] `backend/ingestion/connectors/pdf_downloader.py` — streaming httpx tenacity (3x retries) → arquivo tmp → sha256 → dedup via `RepoProspectoPDF.obter_por_sha256` → move atômico para `backend/data/pdfs/<sha>.pdf`. `DownloadFalhou` em rede ou arquivo < 50KB. Retorna `ResultadoDownload(pdf, novo, bytes_baixados)`.
- [x] `scripts/baixar_prospectos.py --top --tipo {rf,fii,all} --csv --skip-discovery` — coleta top N por valor desc (com dedup por num_req), chama `descobrir()` + `baixar_pdf()` por oferta, escreve CSV (colunas: numero_requerimento, valor_mobiliario, emissor, cnpj, valor, endereco_emissor_url, via_vencedora, url_pdf, categoria, sha256, bytes, status, erro). Resumo por status + cobertura por via no stdout.
- [x] 22 testes (`test_prospecto_discovery.py` 16 + `test_pdf_downloader.py` 6) com monkeypatch total — zero rede real. Smoke do CLI OK (`--skip-discovery`).
- ⏸️ **Meta dia (cobertura por via real)**: pendente. Quando rodar com rede de verdade, gerar `_docs/d22f_cobertura_<tipo>.csv` e anotar % por via aqui.

### D22g — Extração + LLM (1 dia) ✅ (21/05)
- [x] `backend/core/prospecto_schemas.py` — `TermosOfertaRF` + `TermosEmissaoFII` Pydantic com `Literal["CDI","IPCA+","Prefixado"]`, todos campos opcionais (`None` quando não consta no PDF), citação (`pagina_da_taxa`/`trecho_da_taxa`) embutida.
- [x] `backend/core/pdf_extractor.py` — `extrair_texto(path) -> list[PaginaPDF]` pymupdf primário, pdfplumber fallback quando total<100 chars. `selecionar_paginas_termos(paginas, tipo)` com regex de termos por tipo (TERMOS_RF / TERMOS_FII), top-12 em ordem natural. `montar_texto_para_llm` serializa com cabeçalho `=== Página N ===` para o LLM referenciar a página.
- [x] `backend/ml/extraction_client.py` — `instructor.from_groq(_get_client(), mode=Mode.JSON)` cacheado por processo; `extrair_termos_rf` / `extrair_termos_fii` com `temperature=0.0`, `max_retries=2`, propagação de `LLMUnavailable`. System prompts firmam regras anti-hallucination (null vs inferir; spread_pp vs percentual_cdi; trecho exato).
- [x] `backend/core/prospecto_validador.py` — `validar(termos, tipo) -> ValidationResult` com ranges (spread `[-2, 15]`, %CDI `[50, 200]`, prefix `[4, 25]`, prazo `[6, 360]`, taxa adm FII `[0.1, 5]`), mutex spread_pp/percentual_cdi, coerência indexador↔campo. `.decisao` ∈ {OK, DESCARTAR, QUARENTENA} e `.confidence(tem_trecho)` ∈ {alta, media, baixa}.
- [x] `backend/core/prospecto_pipeline.py` — `processar_oferta(cvm, pdf, session, *, tipo=None, modelo=None, forcar=False) -> ResumoPipeline`. Idempotente por (pdf_id, modelo); cinco caminhos: OK (DB OK), DESCARTADA (1 erro, nada gravado), QUARENTENA (2+ erros, gravada para auditoria), FALHA (LLM cai ou PDF ilegível, gravada para retry com outro modelo), PULADA (já tinha OK). Inferência de tipo via `valor_mobiliario`; achatamento dos termos Pydantic→colunas TEXT/REAL inclui `taxa` + `unidade` resolvidas a partir de spread_pp/percentual_cdi/taxa_prefixada_pct.
- [x] Testes: 14 do validador (cobre matriz §4.4: OK alta/media, DESCARTAR, QUARENTENA, FII feliz/sem termos/range) + 6 do extractor (seletor RF/FII, in-branco, ordem, top) + 11 do pipeline (OK RF/FII, DESCARTADA, QUARENTENA, FALHA LLM/PDF/sem-páginas, PULADA, forçar re-extração, inferência FII). Todos via monkeypatch — zero LLM real, zero binário PDF real.
- ⏸️ Fixture de PDF real (`backend/tests/fixtures/prospecto_exemplo.pdf`) + smoke E2E: pendente. Quando rodar `scripts/extrair_batch.py` (D22h) com um prospecto cacheado, anotar latência + cobertura aqui.

### D22h — Integração + UI + curadoria (1 dia) ✅ (22/05)
- [x] `core/cvm_to_oferta._oferta_de_extracao(cvm, ext, snap, base, *, tipo)` — Oferta com taxa real + `taxa_estimada=False` + `prospecto_url`/`taxa_trecho`/`taxa_pagina`. Reaproveita defaults de score/veredito/perfil até D14.5 reescrever sobre extrações reais.
- [x] Wire em `cvm_to_oferta.mapear()` via `repo_ext: RepoProspectoExtracao | None = None` (default None preserva assinatura). `mapear_lote` também propaga; loga `N/total com taxa do prospecto`.
- [x] `backend/api/main.py._ofertas_cvm` abre `sessao()` e passa repo. Try/except degrada silenciosamente para estimativa quando DB indisponível (política sem-mock preservada).
- [x] `backend/tests/test_cvm_to_oferta_real.py` — 11 testes cobrindo caminho real OK, fallback estimativa, gate `_extracao_utilizavel`, conversão `pp`→`% CDI`, mistura lote, normalizador puro.
- [x] `Oferta` ganha `taxa_trecho` / `taxa_pagina` (espelhado em `mockData.ts`).
- [x] `app/screener/page.tsx` — selo 3 estados (✔ verde com hover do trecho + link / ⓘ amarelo / —); banner topo atualizado.
- [x] `app/raio-x/page.tsx` — label "TAXA FINAL ESTIMADA" → "TAXA DO PROSPECTO" quando real; `VerFonte` cita trecho do PDF em vez da ficha R160. Banner de degradação já era condicional em `taxa_estimada`.
- [x] `app/compare/page.tsx` — `CardData.taxaProspecto` em RF; pílula verde "✔ prospecto · pg N" no `OfertaCard`. Compare FII fica para v1 (mapper FII não foi wirado com repo nesta entrega — débito declarado).
- [x] `scripts/extrair_batch.py` — CLI com `--tipo all|rf|fii --limite --forcar --throttle --modelo --csv`. Filtra categoria não-Prospecto (anúncios curtos), throttle anti-RPM, CSV de cobertura + resumo com critério §10.

**D22h.9 — discovery refeito** (descoberto rodando em campo): `tentar_via_scraping_cvm` apontava pro frameset `sistemas.cvm.gov.br/?ofertasdist` (descontinuado — sem campo de busca real, 0% no portal vivo). Reescrito para a API REST do SRE: `GET /rest/sitePublico/pesquisar/documentosPublicados/{idRequerimento}` devolve lista de documentos com UUID; download via `GET /rest/download/zip/nome/arquivos/identificadores/{uuid}` traz ZIP com 1 PDF. `pdf_downloader` detecta ZIP por magic bytes (`PK\x03\x04`) e extrai. Cobertura subiu de 0% → 90% (45/50 em smoke real 22/05). Implementação preserva o nome antigo `_buscar_documentos_cvm_via_playwright` para não quebrar monkeypatches dos testes existentes.

- [x] Suite verde (382 testes).

---

## 9. Riscos

| # | Risco | Probabilidade | Impacto | Mitigação |
|---|---|---|---|---|
| R1 | Scraping CVM bloqueado por anti-bot | Baixa | Alto | API REST do SRE pública sem auth (D22h.9). Throttle 2s+ entre lotes. Fallback `endereco_emissor_url` mantido. |
| R2 | Cobertura combinada < 60% | Baixa | Alto | 90% no smoke 22/05 via SRE API direta. |
| R3 | LLM hallucina taxa coerente mas falsa | Média | Alto | Validador §4.4 com range check; revisão manual de 30% das extrações na curadoria; rejeitar `confidence!=alta` na demo se sentir risco. |
| R4 | PDF >500pg estoura contexto 128k / Groq TPM | Média | Médio | `TOP_PAGINAS_DEFAULT=6` + `MAX_CHARS_POR_PAGINA=6000` mantêm payload < 12k tokens (TPM Groq free tier llama-3.3-70b). |
| R5 | Groq free tier rate-limit em batch | Média | Médio | `DEFAULT_MAX_RETRIES=0` no instructor + throttle 5s+ no batch + retry 30/60s para 429 no client. |
| R6 | PDF protegido (sem texto) | Baixa | Baixo | Skip + log; oferta volta para estimativa. |
| R7 | Quebra de schema no front | Baixa | Médio | Campos novos opcionais em `mockData.ts`. Backward compat por construção. |

---

## 10. Critérios de aceitação (28/05 manhã)

- [ ] ≥ 15 ofertas no Screener com `taxa_estimada=false` e selo "✔ Taxa do prospecto · pg N".
- [ ] Cada uma tem `prospecto_url` clicável.
- [ ] Popover "ver fonte" da taxa mostra trecho citado (até 300 chars).
- [ ] Raio-X dessas ofertas não exibe banner amarelo de degradação; waterfall fecha em confiança ≥ `media`.
- [ ] `python -m scripts.extrair_batch --top 30` roda end-to-end < 10 min e gera CSV.
- [ ] Suite verde (~295 testes).
- [ ] README documenta o pipeline; `tarefas_ate_28_05.md` atualizado.
- [ ] `DEMO_MODE=1` continua funcionando (pipeline desativado, mock).
- [ ] Política sem-mock preservada: Groq cai durante extração → oferta volta para estimativa silenciosamente (não derruba screener).

---

## 11. Pós-v0 (não cabe no D22)

- Lastro Decoder estruturado para CRI/CRA (decomposição do lastro, concentração por devedor).
- Garantias e covenants estruturados (hoje texto livre).
- Cronjob diário do pipeline (`extrair_batch.py` agendado).
- Re-extração com modelos melhores (Llama 4, Claude via API). Arquitetura já comporta: `extracted_at` + `llm_model` versionam.
- UI de admin para revisar QUARENTENA e promover manualmente.
- Tabela curada de ratings como fallback quando extração for `None`.

---

## Apêndice — Decisões técnicas registradas

- **SQLite escolhido sobre Postgres**: zero ops, perfeito pro tamanho.
- **`instructor` sobre LangChain `with_structured_output`**: menos camadas, idiomático para Pydantic.
- **`llama-3.3-70b-versatile` só para extração**: latência maior tolerável (batch); qualidade compensa. Sentiment/síntese seguem no 8b.
- **Born-digital assumido (sem OCR)**: CVM 2025+ é born-digital.
- **Sem chunking de PDF na v0**: 128k contexto + seletor de páginas resolve.
- **Sem Alembic**: 1 dev, schema regenerável a partir de PDFs cacheados.
