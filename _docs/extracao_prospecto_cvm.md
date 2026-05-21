# Pipeline de Extração de Prospecto CVM — Plano D22

> ### ⚠ NOTA DE REVISÃO 2 — 20/05/2026 (fim do dia, pós-D22b)
>
> D22b fechado (commit pendente): R160 enriquecido para RF (11 campos novos lidos, mapper propaga, Raio-X + Compare expostos, 5 testes novos, 281 verde). Mas a prioridade do plano mudou:
>
> **Decisão do usuário 20/05**: extração de **dados de FII** vira fatia obrigatória do v0, com prazo até **23/05**. O caminho B do plano original (scraping `sistemas.cvm.gov.br/?ofertasdist` + LLM para taxa/indexador/prazo de RF) fica em fila **opcional** — entra só se sobrar tempo depois do FII.
>
> **Nova ordem**:
> 1. **D22c-fii (21-23/05)** 🔴 — Extração de dados de FII (prioridade). Mínimo: espelhar enriquecimento R160 em `EmissaoFII` + mapper + UI + testes. Estendido (se der): scraping da página da oferta no `sistemas.cvm.gov.br/?ofertasdist` (IPE é 0% para FII) + LLM para taxa adm contratual / segmento / política de distribuição.
> 2. **D22-opcionais (24-27/05)** — Pipeline de extração de prospecto RF (caminho B abaixo), apenas se D22c-fii fechar antes do prazo. Inclui conserto do `news/ipe.py` (.csv→.zip).
> 3. **D22h (28/05)** — Entrega final.
>
> O resto deste documento (§1-11) é o plano **original baseado em IPE para RF** — mantido como referência caso o caminho opcional entre. As seções §4 (schema SQLite), §5 (Pydantic schemas), §6 (política de fallback) continuam aplicáveis ao caminho B se ele for executado.

> ### Histórico — Nota 1, 20/05/2026 (pós-spike D22a.1)
>
> Spike de cobertura IPE rodado (`scripts/spike_ipe_coverage.py`, relatório em [`spike_d22a_cobertura_ipe.md`](spike_d22a_cobertura_ipe.md)) deu **1%** (esperado ≥ 60%). R1 do §9 confirmado — IPE só cobre cias abertas, e R160 é dominado por SPVs/FII/FIDC. Pivot original (Opção C) era: enriquecer R160 (D22b ✅) → consertar IPE (D22c) → pipeline prospecto (D22d-g). A nota 2 acima superpõe esse cronograma.

---

> **Criado:** 20/05/2026 (fim do D21)
> **Janela:** 21/05 → 28/05 (8 dias até a entrega final)
> **Origem:** o parecer sênior (§1.3) classificou esta peça como **"a diferença entre POC e produto"**. No D19 (18/05) optamos por estratégia híbrida `CVM real estrutural + taxa estimada` para ganhar cobertura — agora elevamos para **dado real do prospecto** com o mesmo selo de auditabilidade.
> **Decisão de banco:** SQLite + SQLAlchemy 2.0 (já em `requirements.txt`). Arquivo único em `backend/data/case.db`, schema versionado via migration manual (sem Alembic — overhead desnecessário para 1 desenvolvedor).
>
> **Resultado esperado:** Screener mostra ≥ 15 ofertas com **taxa real extraída do prospecto** (selo "✔ taxa do prospecto") substituindo o selo "Taxa estimada". Restante continua estimado. Cada número extraído tem link clicável para o trecho do PDF (página).

---

## 1. Contexto

### 1.1 O que está cru hoje (D21)
- `core/cvm_to_oferta.py` mapeia R160 → `Oferta` com taxa **estimada** por heurística (`SPREAD_BASE_PP[tipo] + curva DI ao vivo`).
- `taxa_estimada=True` propagado em toda a cadeia + selo na UI.
- `prospecto_url=None` (`cvm_to_oferta.py:213` — TODO explícito).
- IPE já é consumido para Fato Relevante (`ingestion/news/ipe.py`) mas com **categorias filtradas**: hoje só pega Fato Relevante / Comunicado / Avisos — **NÃO** pega Anúncio de Início, Prospecto Definitivo, etc.

### 1.2 O que o parecer pediu (§1.3)
1. Para cada oferta CVM em distribuição, buscar link do anúncio de início no campo `URL_Documento` do IPE.
2. Baixar PDF, extrair texto.
3. LLM com Pydantic structured output → schema `{taxa, indexador, prazo_anos, ticket_minimo, rating_inicial, coordenadores, garantias, lastro_descricao}`.
4. Persistir com `source_pdf_url` e `extraction_confidence`.

Custo declarado: 3-5 dias pipeline + 1 dia curadoria. **Cabe no D22** com cortes conscientes (sem Lastro Decoder estrutural, sem garantias detalhadas — campos básicos primeiro).

### 1.3 O que muda na cadeia
| Camada | Hoje | Depois |
|---|---|---|
| `cvm_to_oferta.mapear()` | Sempre estima | Consulta DB; usa estimativa só se DB vazio para a oferta |
| `Oferta.taxa_estimada` | Sempre `True` para ofertas CVM | `False` quando vier do DB |
| `Oferta.prospecto_url` | `None` | URL real do PDF na CVM |
| Raio-X confiança final | Degradada para `baixa` | `alta` quando extraído; banner explicativo some |
| Screener selo | "Taxa estimada" + ícone `ⓘ` | "✔ Taxa do prospecto" + link página |

---

## 2. Escopo do pipeline v0

### Dentro
- Discovery de documentos via **IPE** (`ipe_cia_aberta_<ANO>.csv`, expandindo `CATEGORIAS_NOTICIA` para incluir docs de oferta).
- Download + cache local de PDFs (`backend/data/pdfs/<hash>.pdf`).
- Extração de texto via **pymupdf** (texto + páginas) e **pdfplumber** (tabelas quando precisar).
- LLM extraction via Groq `llama-3.3-70b-versatile` com `instructor` + Pydantic.
- Validação automática: taxa dentro de [-2pp, +15pp] do spread esperado; indexador ∈ enum.
- Persistência em SQLite com hash do PDF (dedup) + `extracted_at` + `confidence`.
- Integração: `cvm_to_oferta.mapear()` consulta DB; UI propaga selo.
- **Curadoria batch**: rodar pipeline contra top 30 ofertas em distribuição (por volume), aceitar os que passam validação automática. Meta: ≥15 ofertas reais na demo.

### Fora (empurrado para v1.1)
- Scraping da página da oferta no portal CVM (`sistemas.cvm.gov.br/ofertas.asp`) para SPV de securitizadora — usar só se cobertura IPE < 60% (validar dia 1).
- Extração de **lastro detalhado** (CRI/CRA) — campo `lastro_descricao` texto livre, não decomposto.
- Extração de **garantias e covenants** — texto livre, não estruturado.
- OCR de PDFs escaneados (assumimos born-digital — CVM 2025+ é sempre born-digital pelo que vimos).
- Pipeline incremental em produção (cronjob diário). v0 é manual via CLI.
- Extração de termos para **emissões FII** (foco v0 = RF; FII em v1.1 com schema próprio).
- Tabela curada de ratings — fica para v1.1 (rating real só vem com extração; v0 mantém estimativa por setor no XAI).

---

## 3. Decisões arquiteturais

### 3.1 Banco — SQLite via SQLAlchemy
- Arquivo: `backend/data/case.db` (gitignored).
- Engine: `sqlite:///backend/data/case.db` com `check_same_thread=False` para uso no FastAPI.
- ORM: SQLAlchemy 2.0 (declarative, já em deps).
- Migration: script `backend/data/init_db.py` que roda `Base.metadata.create_all()`. Quando o schema mudar, drop-and-recreate (dados são derivados de PDFs cacheados, regenerável).
- **Por que não Postgres**: single-process FastAPI, sem multi-tenant, sem concorrência alta. SQLite resolve em 0 configuração.
- **Por que não DuckDB**: ele brilha em analytics; nosso caso é OLTP-leve (lookup por ID, insert por batch).

### 3.2 Discovery — IPE primeiro, scraping é v1.1
Hoje `news/ipe.py` baixa `ipe_cia_aberta_<ANO>.csv` e filtra 4 categorias. Vamos:
1. **Não mexer** no `news/ipe.py` (preserva contrato do news collector).
2. Criar **novo módulo** `backend/ingestion/connectors/cvm_docs.py` que reusa o cache do CSV IPE mas filtra por categorias de oferta.
3. Join: por `CNPJ_Companhia` + janela de datas (anúncio de início costuma vir até 30d antes da data_registro do R160).

**Risco crítico — validar em D22a**: se cobertura IPE < 60% das ofertas em distribuição, fazemos triagem: priorizar emissores **listados** (debêntures de Petrobras/Vale/Eletrobras etc.) onde IPE é certeiro, e declarar limitação para SPVs (que continuam estimadas).

### 3.3 Extração de PDF
- **Primária**: `pymupdf` (`fitz.open(path).get_text("text")` por página). Rápido, born-digital, preserva ordem.
- **Tabelas quando necessário**: `pdfplumber` (`page.extract_tables()`). Algumas taxas/cronogramas vêm em tabela.
- **Não usaremos**: marker, docling, OCR. Born-digital + LLM com contexto longo resolve.
- Cada PDF processado vira: `raw_text` por página (json em `pdf_extracao.paginas_json`) + heurística "qual página tem termos principais" (regex por "taxa de juros", "remuneração", "indexador").

### 3.4 LLM extraction — Groq llama-3.3-70b-versatile + instructor
- Trocamos para `llama-3.3-70b-versatile` **só para extração** (sentiment e síntese continuam no `llama-3.1-8b-instant`).
- Justificativa: 128k contexto cobre prospecto de até ~500 pgs sem chunking; qualidade superior em extração estruturada.
- Lib: **`instructor`** (patch do client `groq.Groq`, schemas Pydantic, retry automático com validação).
- Alternativa: LangChain `with_structured_output` — descartada pois adiciona uma camada que não usamos em outro lugar.
- Anti-hallucination: prompt instrui o LLM a usar `None` quando o campo não aparece literalmente no texto, em vez de inferir.
- Custo: free tier Groq cobre 14.400 req/dia para esse modelo; cada extração ~30k tokens entrada + 1k saída = ~5 segundos. 30 ofertas = ~3 min. Tranquilo.

### 3.5 Validação automática (gate de qualidade)
Cada extração passa por checks antes de virar `taxa_estimada=False`:
1. `taxa` ∈ `[spread_esperado_pp - 2, spread_esperado_pp + 15]` (afasta hallucination grosseira).
2. `indexador` ∈ `{"CDI", "IPCA+", "Prefixado", "DI", "%CDI"}` (normalizado para schema).
3. `prazo_meses` ∈ `[6, 360]`.
4. Se 1 check falhar: descarta extração, mantém estimativa, loga warning.
5. Se 2+ checks falharem: marca PDF como `extraction_status='QUARENTENA'` e flag no DB. Não usa.

### 3.6 Integração — `cvm_to_oferta.mapear()`
Único ponto de mudança consumidora:
```python
def mapear(cvm: OfertaCVM, snap: MacroSnapshotBCB, hoje: date | None = None) -> Oferta | None:
    # NOVO: consulta DB de extrações antes de estimar
    extracao = repo_extracoes.obter_por_numero_requerimento(cvm.numero_requerimento)
    if extracao and extracao.extraction_status == "OK":
        return _oferta_de_extracao(cvm, extracao, snap, hoje)
    # Fallback (caminho atual) — estimativa
    return _oferta_estimada(cvm, snap, hoje)
```

Mesma assinatura, zero breakage em testes existentes. Repository é injetável (defaults para singleton).

---

## 4. Esquema SQLite

```sql
-- backend/data/init_db.py cria via Base.metadata.create_all()

CREATE TABLE prospecto_pdf (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sha256 TEXT NOT NULL UNIQUE,                -- hash do conteúdo (dedup)
    url_origem TEXT NOT NULL,                   -- IPE Link_Download
    cnpj_emissor TEXT,
    nome_emissor TEXT,
    categoria_ipe TEXT,                         -- "Anúncio de Início..." | "Prospecto Definitivo" | ...
    data_entrega DATE,
    path_local TEXT NOT NULL,                   -- backend/data/pdfs/<sha>.pdf
    paginas INTEGER,
    baixado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX ix_prospecto_pdf_cnpj ON prospecto_pdf(cnpj_emissor, data_entrega DESC);

CREATE TABLE prospecto_extracao (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    prospecto_pdf_id INTEGER NOT NULL REFERENCES prospecto_pdf(id),
    numero_requerimento TEXT NOT NULL,          -- chave de join com OfertaCVM
    cnpj_emissor TEXT NOT NULL,

    -- Campos extraídos (todos opcionais — None se não achou)
    taxa REAL,                                  -- ex: 0.85 (% para IPCA+) ou 108.5 (% CDI)
    unidade TEXT,                               -- "%" | "% CDI"
    indexador TEXT,                             -- "CDI" | "IPCA+" | "Prefixado"
    spread_pp REAL,                             -- pp sobre o indexador
    prazo_meses INTEGER,
    ticket_minimo_brl REAL,
    rating_emissao TEXT,                        -- "AAA(bra)" | "AA+(bra)" | etc.
    rating_agencia TEXT,                        -- "Fitch" | "S&P" | "Moody's"
    coordenador_lider TEXT,
    coordenadores_demais TEXT,                  -- JSON array como texto
    garantias TEXT,                             -- texto livre
    lastro_descricao TEXT,                      -- texto livre

    -- Trechos-fonte (para "ver fonte" funcionar)
    taxa_pagina INTEGER,                        -- página onde achou a taxa
    taxa_trecho TEXT,                           -- contexto ±200 chars do número

    -- Auditoria
    extraction_status TEXT NOT NULL,            -- "OK" | "QUARENTENA" | "FALHA"
    extraction_confidence TEXT NOT NULL,        -- "alta" | "media" | "baixa"
    validation_errors TEXT,                     -- JSON array de checks que falharam
    extracted_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    llm_model TEXT NOT NULL,                    -- "llama-3.3-70b-versatile"
    llm_raw_response TEXT                       -- JSON cru do LLM (debug)
);

CREATE INDEX ix_prospecto_extracao_numero_req ON prospecto_extracao(numero_requerimento);
CREATE INDEX ix_prospecto_extracao_status ON prospecto_extracao(extraction_status);
```

**Por que separar `prospecto_pdf` de `prospecto_extracao`**: um PDF pode ser re-extraído com modelo/prompt melhor sem rebaixar o arquivo. Hash garante dedup. Múltiplas tentativas viram histórico via `extracted_at`.

---

## 5. Schemas Pydantic de extração

```python
# backend/core/prospecto_schemas.py

from typing import Literal
from pydantic import BaseModel, Field

Indexador = Literal["CDI", "IPCA+", "Prefixado"]

class TermosOferta(BaseModel):
    """Schema firme para extração via LLM. Todos os campos opcionais —
    o LLM é instruído a usar None quando o texto não menciona explicitamente."""

    indexador: Indexador | None = Field(
        None,
        description="Indexador da remuneração. 'IPCA+' se for IPCA mais spread; "
                    "'CDI' se for percentual de CDI ou CDI + spread; "
                    "'Prefixado' se for taxa nominal fixa."
    )
    spread_pp: float | None = Field(
        None,
        description="Spread em pontos percentuais anuais sobre o indexador. "
                    "Para 'IPCA+ 0,85%a.a.' → 0.85. Para 'CDI + 1,80%a.a.' → 1.80. "
                    "Para '110% CDI' → use percentual_cdi em vez deste campo."
    )
    percentual_cdi: float | None = Field(
        None,
        description="Quando a remuneração é expressa como % do CDI (ex: '108% CDI' → 108.0). "
                    "Use este campo OU spread_pp, nunca ambos."
    )
    taxa_prefixada_pct: float | None = Field(
        None,
        description="Quando prefixado, taxa nominal anual (ex: '12,5%a.a.' → 12.5)."
    )
    prazo_meses: int | None = Field(
        None,
        description="Prazo total da oferta em meses. Para 7 anos → 84. Para 10 anos → 120."
    )
    ticket_minimo_brl: float | None = Field(
        None,
        description="Aplicação mínima em reais. 'R$ 1.000,00' → 1000.0."
    )
    rating_emissao: str | None = Field(
        None,
        description="Rating da emissão (não do emissor). 'AAA(bra)', 'AA+.br', etc. "
                    "Se houver múltiplos ratings, retornar o mais conservador."
    )
    rating_agencia: str | None = Field(
        None,
        description="Agência que atribuiu o rating. 'Fitch', 'S&P', 'Moody's', 'Liberum'."
    )
    coordenador_lider: str | None
    coordenadores_demais: list[str] = Field(default_factory=list)
    garantias_resumo: str | None = Field(
        None, max_length=500,
        description="Resumo livre (até 500 chars) das garantias reais e fidejussórias."
    )
    lastro_descricao: str | None = Field(
        None, max_length=500,
        description="Para CRI/CRA: descrição do lastro (devedor cedente, setor, concentração). "
                    "Para Debênture: None."
    )

    # Citações para auditabilidade
    pagina_da_taxa: int | None = Field(
        None,
        description="Número da página (1-indexed) onde aparece a taxa de remuneração."
    )
    trecho_da_taxa: str | None = Field(
        None, max_length=300,
        description="Trecho original do PDF que contém a taxa (até 300 chars). "
                    "Citação textual, não paráfrase."
    )
```

**Prompt template (resumido)**:
```
Você é um extrator de termos de prospectos de oferta pública brasileira (CVM R160).
Extraia os campos do schema a partir do texto do PDF abaixo.

Regras:
1. Se um campo NÃO aparece literalmente no texto, retorne None. NÃO infira.
2. Spreads negativos não existem em RF privada — se achar, retorne None.
3. Para "X% do CDI", use percentual_cdi. Para "CDI + Y%", use spread_pp.
4. Cite o trecho EXATO do PDF que contém a taxa (campo trecho_da_taxa).

Texto:
<conteúdo do PDF concatenado por página, com marcador "=== Página N ===">
```

---

## 6. Política de fallback (DB ↔ estimativa)

| Estado no DB | UI Screener | Raio-X | Selo |
|---|---|---|---|
| `extraction_status='OK'` + `confidence='alta'` | Taxa firme + link página | Confiança final `alta`; banner some | `✔ Taxa do prospecto · pg N` |
| `extraction_status='OK'` + `confidence='media'` | Taxa firme + ícone `ⓘ` | Confiança final `media`; banner curto explicando | `✔ Taxa do prospecto (revisar)` |
| `extraction_status='QUARENTENA'` | Estimativa (fallback) | Mantém degradação | `Taxa estimada (extração descartada)` |
| Sem registro | Estimativa (caminho atual) | Mantém degradação | `Taxa estimada` |

Confiança é decidida no salvar da extração:
- `alta`: 0 erros de validação + LLM retornou trecho_da_taxa não-vazio
- `media`: 0 erros de validação + trecho_da_taxa vazio (LLM achou número mas não citou trecho)
- `baixa` ou QUARENTENA: 1+ erros de validação

---

## 7. Cronograma — 8 dias (21/05 → 28/05)

| Dia | Data | Bloco | Saída concreta |
|---|---|---|---|
| **D22a** | 21/05 qui | Spike IPE + storage scaffold | Notebook/script: quantas ofertas R160 em distribuição têm match no IPE; SQLite criado com schema |
| **D22b** | 22/05 sex | Document discovery + download pipeline | `connectors/cvm_docs.py` + cache de PDFs por hash |
| **D22c** | 23/05 sab | PDF extraction + LLM scaffold | `core/prospecto_extractor.py` faz extração end-to-end de 1 PDF de teste |
| **D22d** | 24/05 dom | Schemas + validação automática | `prospecto_schemas.py` + checks + 5 PDFs extraídos com `status=OK` |
| **D22e** | 25/05 seg | Repository + integração `cvm_to_oferta` | Screener mostra ≥ 10 ofertas com taxa real (sem mudança de UI ainda) |
| **D22f** | 26/05 ter | UI updates + popover trecho do PDF | Selo "✔ Taxa do prospecto", "ver fonte" mostra trecho + página |
| **D22g** | 27/05 qua | Curadoria batch + testes + buffer | ≥ 15 ofertas reais na demo; suite verde (~290 testes) |
| **D22h** | 28/05 qui | Entrega final | Demo + deck + README atualizado |

**Sábado/domingo (23-24)** entram no plano porque o bloco LLM/Pydantic é o mais arriscado tecnicamente — quanto antes pegar problema de schema, melhor. Se vier bloqueio sério no D22c-d, D22f vira buffer.

---

## 8. Tasks por dia

### D22a (21/05) — Spike + Storage

- [ ] **D22a.1** Spike de cobertura IPE (2-3h)
  - Script `scripts/spike_ipe_coverage.py`: carrega IPE 2026, carrega R160 em distribuição, faz join por CNPJ + janela ±30d data_registro.
  - Saída: % de ofertas R160 que têm pelo menos 1 doc IPE da categoria "Documentos de Oferta de Distribuição Pública/*".
  - **Critério de continuação**: se ≥ 60% → seguir plano IPE; se < 60% → mover D22b para investigar scraping de `sistemas.cvm.gov.br/?ofertasdist`.
- [ ] **D22a.2** Adicionar deps faltantes (15min)
  - `pymupdf>=1.24`, `pdfplumber>=0.11`, `instructor>=1.6` em `backend/requirements.txt`.
  - `pip install -r requirements.txt` no venv local.
- [ ] **D22a.3** Storage scaffold (2h)
  - `backend/data/__init__.py` + `backend/data/database.py` (engine SQLAlchemy + `Session` factory).
  - `backend/data/models_db.py` — modelos ORM `ProspectoPDF` e `ProspectoExtracao`.
  - `backend/data/init_db.py` — CLI que cria as tabelas (`python -m backend.data.init_db`).
  - `.gitignore`: adicionar `backend/data/case.db` e `backend/data/pdfs/`.
- [ ] **D22a.4** Repositório (1h)
  - `backend/data/repos.py` — `RepoProspectoExtracao` com `obter_por_numero_requerimento(num: str)`, `salvar(extracao)`, `quarentenar(id, erros)`.
  - Singleton injetável em `cvm_to_oferta`.
- [ ] **D22a.5** Testes scaffold (30min)
  - `backend/tests/test_storage.py`: cria DB in-memory, insere/lê 1 extração, valida unique de sha256.

### D22b (22/05) — Document discovery

- [ ] **D22b.1** Conector de docs (3h)
  - Novo `backend/ingestion/connectors/cvm_docs.py`.
  - Reusa `_garantir_csv` do `news/ipe.py` (refatora `news/ipe.py` para expor `_garantir_csv` como público se necessário).
  - `CATEGORIAS_DOCS_OFERTA = {"Documentos de Oferta de Distribuição Pública/Anúncio de Início de Distribuição Pública", "Documentos de Oferta de Distribuição Pública/Prospecto/Prospecto Definitivo", ...}` — confirmar nomes exatos no spike D22a.
  - Função `buscar_doc_oferta(cnpj: str, data_referencia: date) -> DocOferta | None`: retorna o Anúncio de Início mais próximo da data, ou fallback Prospecto Definitivo se Anúncio não existir.
- [ ] **D22b.2** Downloader (2h)
  - `backend/ingestion/connectors/pdf_downloader.py`: baixa URL → calcula sha256 → salva em `backend/data/pdfs/<sha>.pdf` → insere row em `prospecto_pdf`.
  - Retry exponencial via tenacity (já em uso no projeto).
  - Skip se sha já existe no DB.
- [ ] **D22b.3** CLI batch (1h)
  - `scripts/baixar_prospectos.py --top 30`: pega top 30 ofertas R160 em distribuição (por valor_total_registrado), tenta achar doc no IPE, baixa.
  - Loga `csv` com `(numero_requerimento, encontrado, baixado, erro)`.

### D22c (23/05) — PDF extraction + LLM scaffold

- [ ] **D22c.1** Extrator de texto (2h)
  - `backend/core/pdf_extractor.py`: `extrair_texto(path: Path) -> list[PaginaPDF]` onde `PaginaPDF = {numero, texto}`.
  - pymupdf primário; pdfplumber só se uma página tiver `len(text) < 100` (heurística de "talvez seja tabela").
  - Test: 1 PDF de exemplo no repo (commit como fixture em `backend/tests/fixtures/prospecto_exemplo.pdf` — pegar de uma oferta real pública).
- [ ] **D22c.2** Seletor de páginas-alvo (1h)
  - `selecionar_paginas_termos(paginas: list[PaginaPDF]) -> list[PaginaPDF]`: retorna páginas que mencionam "remuneração", "taxa de juros", "indexador", "spread", "cupom". Reduz contexto LLM de ~500pg para ~10pg.
  - Fallback: se nenhuma página casou, manda primeiras 30 páginas.
- [ ] **D22c.3** LLM client de extração (2h)
  - `backend/ml/extraction_client.py`: wrapper do `instructor.from_groq(client)`.
  - Modelo configurável via `GROQ_EXTRACTION_MODEL` (default `llama-3.3-70b-versatile`).
  - Função `extrair_termos(texto: str) -> TermosOferta` com retry automático (instructor faz isso nativo).
  - Erro → `ExtractionFailed` (não derruba pipeline; pula para próxima oferta).
- [ ] **D22c.4** End-to-end smoke (1h)
  - Script `scripts/extrair_um.py <numero_requerimento>`: baixa, extrai texto, manda pro LLM, imprime `TermosOferta` JSON.
  - Rodar contra 1 PDF real, validar olhos no resultado.

### D22d (24/05) — Schemas + validação

- [ ] **D22d.1** Schemas finais (1h)
  - `backend/core/prospecto_schemas.py` (ver §5 deste doc).
  - Refinar field descriptions baseado no que o smoke D22c.4 retornou.
- [ ] **D22d.2** Validador (2h)
  - `backend/core/prospecto_validador.py`: `validar(termos: TermosOferta, tipo: TipoOferta) -> ValidationResult`.
  - Checks: taxa range, indexador enum, prazo range, coerência (não pode ter spread_pp E percentual_cdi).
  - Retorna `ValidationResult(status: "OK"|"QUARENTENA", erros: list[str], confidence: "alta"|"media"|"baixa")`.
- [ ] **D22d.3** Pipeline completo (3h)
  - `backend/core/prospecto_pipeline.py`: `processar_oferta(num_req: str) -> ProspectoExtracao | None`.
  - Sequência: lookup doc IPE → download PDF → extrair texto → selecionar páginas → LLM → validar → salvar no DB.
  - Idempotente (skip se já existe `extraction_status=OK` para esse `num_req`).
- [ ] **D22d.4** Batch run (2h)
  - `scripts/extrair_batch.py --top 30`: roda pipeline contra top 30 ofertas, gera relatório CSV `(numero_requerimento, status, indexador, spread_pp, prazo_meses, confidence, erros)`.
  - Meta: ≥ 5 com `status=OK + confidence>=media` ao final do dia.

### D22e (25/05) — Integração `cvm_to_oferta`

- [ ] **D22e.1** Função auxiliar (2h)
  - `_oferta_de_extracao(cvm: OfertaCVM, ext: ProspectoExtracao, snap, hoje) -> Oferta`: monta Oferta com dados reais. Calcula `unidade` a partir de `indexador` e `(spread_pp|percentual_cdi)`. Preenche `prospecto_url` com URL IPE.
- [ ] **D22e.2** Wire no mapear (1h)
  - Modificar `core/cvm_to_oferta.mapear()` para consultar repo primeiro (ver código exemplo §3.6).
  - `taxa_estimada=False` quando vier de extração `OK`.
- [ ] **D22e.3** Testes de integração (2h)
  - `backend/tests/test_cvm_to_oferta_real.py`: mock repo com 1 extração `OK` e 1 sem registro; valida que primeira vem do DB e segunda da estimativa. Garante backward compat.
  - Rodar suite completa: `pytest backend/tests/` → meta 280+ testes verdes.

### D22f (26/05) — UI

- [ ] **D22f.1** Backend expõe trecho (1h)
  - `Oferta` ganha campos opcionais `taxa_trecho: str | None`, `taxa_pagina: int | None`.
  - `cvm_to_oferta` preenche quando vier de extração.
  - `src/data/mockData.ts`: espelha campos novos.
- [ ] **D22f.2** Screener selo (2h)
  - Em `app/screener/page.tsx`: troca `taxa_estimada ? "ⓘ" : null` por lógica de 3 estados (✔ prospecto / ⓘ estimada / —).
  - Hover do ✔ mostra "Página N do prospecto" + link `prospecto_url`.
- [ ] **D22f.3** Raio-X (2h)
  - `confiancaAgregada()`: quando `taxa_estimada=false`, não degrada para baixa.
  - Banner amarelo de "extração estrutural" some quando real.
  - Popover `VerFonte` da taxa: usa `taxa_trecho` quando disponível (citação direta).
- [ ] **D22f.4** Compare (1h)
  - Quando uma das ofertas tem taxa real, marca explicitamente no card (badge "✔ prospecto").

### D22g (27/05) — Curadoria + polish

- [ ] **D22g.1** Aumentar batch (2h)
  - Rodar `extrair_batch.py --top 50`. Inspeção visual dos QUARENTENA — descobrir padrões de falha do LLM.
  - Ajustar prompt se necessário; re-rodar.
  - Meta: ≥ 15 ofertas `status=OK + confidence>=media`.
- [ ] **D22g.2** Limites e logging (1h)
  - Adicionar contadores em `/api/v1/market/screener`: `n_taxa_real`, `n_taxa_estimada` no response.
  - Header `X-Extraction-Coverage` para debug.
- [ ] **D22g.3** README + parecer (1h)
  - README seção "Pipeline de extração de prospecto" com diagrama de fluxo (texto ASCII).
  - Nota datada de 27/05 no parecer_assessor_senior.md: pipeline saiu da v1 para o v0.
- [ ] **D22g.4** Teste manual demo (1h)
  - Rodar end-to-end: limpar cache → start backend → start frontend → navegar Screener → Raio-X de oferta real → Compare.
  - Checklist do que mostrar ao BTG.

### D22h (28/05) — Entrega final
- Demo, deck, entrega. Sem código novo.

---

## 9. Riscos conhecidos

| # | Risco | Probabilidade | Impacto | Mitigação |
|---|---|---|---|---|
| R1 | Cobertura IPE < 60% (SPVs sem cia aberta) | Média | Alto | Spike D22a decide; pior caso = restringir extração a debêntures listadas e declarar limitação. ≥ 10 ofertas reais ainda é viável. |
| R2 | LLM hallucina taxa coerente mas falsa | Média | Alto | Validador §3.5 com range check; sample manual de 30% das extrações em D22g; rejeitar `confidence!=alta` na demo se sentir risco. |
| R3 | PDF muito grande (>500pg) estoura contexto 128k | Baixa | Médio | Seletor de páginas-alvo (D22c.2) reduz para ~10pg. Fallback: chunking com merge JSON. |
| R4 | Groq free tier rate-limit em batch grande | Baixa | Baixo | 14.4k RPD comporta. Se bater limite, dormir 60s e continuar. Pior caso: rodar batch overnight. |
| R5 | Schema do CSV IPE mudar | Muito baixa | Alto | Mesmo padrão dos outros conectores (try/except + log + lista vazia). Já testado em D8. |
| R6 | pymupdf não consegue extrair texto (PDF protegido) | Baixa | Baixo | Skip + log; oferta volta para estimativa. |
| R7 | Quebra de schema do Oferta no front (campos novos) | Baixa | Médio | Campos opcionais em mockData.ts; `taxa_trecho?: string` etc. Backward compat por construção. |
| R8 | Não dar tempo de testar todo o pipeline antes do 28 | Média | Alto | Cronograma D22g como buffer; sábado/domingo no plano por design; corte de emergência: pipeline fica "experimental" e demo usa só os 5 mais firmes. |

---

## 10. Critérios de aceitação (28/05 manhã)

- [ ] ≥ 15 ofertas no Screener com `taxa_estimada=false` e selo "✔ Taxa do prospecto · pg N".
- [ ] Cada uma dessas tem `prospecto_url` clicável que abre o PDF na CVM.
- [ ] Popover "ver fonte" da taxa mostra trecho citado do PDF (até 300 chars).
- [ ] Raio-X dessas ofertas NÃO mostra banner amarelo de "extração estrutural" e o waterfall fecha com confiança ≥ `media`.
- [ ] Pipeline `python -m scripts.extrair_batch --top 30` roda end-to-end em < 10 min e gera relatório CSV.
- [ ] Suite de testes verde, ≥ 290 testes.
- [ ] README documenta o pipeline; nota datada no parecer; cronograma do `tarefas_ate_28_05.md` atualizado (D22a → D22h).
- [ ] Modo `DEMO_MODE=1` continua funcionando (fallback puro mock; pipeline desativado).
- [ ] Política sem-mock preservada: se Groq cai durante extração, oferta volta para estimativa silenciosamente (não derruba o screener).

---

## 11. Pós-entrega (v1.1)

Itens que ficam claramente fora do D22 mas viram próximos passos:
- **Scraping `sistemas.cvm.gov.br/?ofertasdist`** para cobrir SPVs de securitizadora (se R1 acontecer).
- **Lastro Decoder estruturado** para CRI/CRA (decomposição do lastro, concentração por devedor) — exige schema próprio + prompt especializado.
- **Garantias e covenants estruturados** (hoje só texto livre).
- **Extração para emissões FII** — schema próprio (taxa adm contratual, política de distribuição, segmento).
- **Cronjob diário** (`extrair_batch.py` agendado) em vez de execução manual.
- **Re-extração com modelo melhor** quando Groq lançar versão (Llama 4? Claude via Anthropic?). Arquitetura já comporta: `extracted_at` + `llm_model` versionam.
- **UI de admin** para revisar extrações em QUARENTENA e promover manualmente.
- **Tabela curada de ratings** acionada quando rating extraído for `None` — fallback de 15 emissores top.

---

## Apêndice — Decisões técnicas registradas

- **SQLite escolhido sobre Postgres**: zero ops, perfeito pro tamanho. Postgres entra quando virar multi-user.
- **`instructor` escolhido sobre LangChain `with_structured_output`**: menos camada, mais idiomático para Pydantic puro.
- **`llama-3.3-70b-versatile` só para extração**: latência maior tolerável aqui (batch), qualidade compensa. Sentiment/síntese seguem no 8b.
- **Born-digital assumido (sem OCR)**: CVM 2025+ é born-digital. Adicionar OCR seria 1 dia a mais que não cabe no D22.
- **Sem chunking de PDF na v0**: 128k contexto + seletor de páginas resolve. Chunking entra em v1.1 se aparecer prospecto que estoure.
- **Sem Alembic**: 1 dev, schema regenerável a partir de PDFs cacheados. Drop-and-create funciona.
- **Cobertura IPE como gate**: se < 60%, plano pivota no D22a. Mais barato pivotar cedo do que cedo demais.
