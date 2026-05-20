# Spike D22a.1 — Cobertura IPE para R160 (20/05/2026)

> Saída do `scripts/spike_ipe_coverage.py`. Decisão go/no-go do plano de extração de prospecto (`_docs/extracao_prospecto_cvm.md`).

## TL;DR

**Cobertura IPE = 1%** dos R160 em distribuição. O plano original assumiu ≥ 60%. R1 confirmado.

A boa notícia: explorando o ZIP CVM, encontramos **campos do R160 que o conector atual não lê** — lastro, garantias, rating, devedores — preenchidos em 18–54% das ofertas. Isso é fruta baixa.

A má notícia: **taxa / indexador / prazo / ticket mínimo continuam ausentes** do R160. Esses só no prospecto mesmo.

## Resultados numéricos

```
IPE 2026 carregado: 21.971 linhas
Categorias de oferta encontradas:
   281  Documentos de Oferta de Distribuição Pública
     8  OPA - Edital de Oferta Pública de Ações

Ofertas R160 em distribuição:
   100 RF/crédito  →   2 match no IPE (2.0%)
   100 FII         →   0 match no IPE (0.0%)
   ─────────────
   200 total       →   2 match (1.0%)
```

## Causa raiz

IPE = ato societário de **companhia aberta**. R160 inclui muitos emissores que **não são** cias abertas:

- **SPVs de securitização** (CRI/CRA) — emissoras dedicadas, sem registro de cia aberta tradicional
- **FII / FIAGRO-FII** — fundos, não cias abertas
- **FIDC** — fundos
- **Notas Comerciais** de empresas fechadas

Só debêntures de cias abertas listadas (Petrobras, Vale, Klabin, AmpIa Energia etc.) têm IPE — e mesmo assim a categoria correta no IPE é "Documentos de Oferta de Distribuição Pública" (não Fato Relevante, como o conector atual filtra).

## Achado lateral — Endpoint quebrado

`backend/ingestion/news/ipe.py:35` aponta para `ipe_cia_aberta_<ano>.csv` direto. **A CVM mudou para ZIP** — o endpoint atual é `ipe_cia_aberta_<ano>.zip`. O conector está retornando lista vazia há um tempo (silencioso). Conserto separado, fora do escopo D22.

## Achado positivo — R160 tem mais campos que estamos lendo

`oferta_resolucao_160.csv` tem **71 colunas** (lemos ~20). Em PRIMARIA, preenchimento dos não-lidos:

| Campo | Preenchimento | Exemplo |
|---|---|---|
| `Tipo_lastro` | 54% | `Concentrado` |
| `Avaliador_Risco` | 24% | `Standard & Poor's` |
| `Descricao_lastro` | 18% | `(i) Notas Comerciais (ii) contratos de compra e venda de madeira...` |
| `Identificacao_devedores_coobrigados` | 18% | `KLABIN S.A.` |
| `Endereco_emissor_rede_mundial_computadores` | 17% | `https://ri.neoenergia.com/` |
| `Destinacao_recursos` | 65% | `Os recursos serão destinados...` |
| `Descricao_garantias` | 12% | `Não serão constituídas garantias específicas...` |
| `Grupo_Coordenador` | 89% | `COORDENADOR PLENO` |
| `Agente_fiduciario`, `Avaliador_Risco`, `Custodiante`, `Escriturador` | (não medido — alta certeza) |

**Não tem:** `taxa`, `indexador`, `prazo`, `ticket_minimo`. Essas seguem só no prospecto.

## Achado secundário — `oferta_distribuicao.csv` é schema legado

O ZIP traz 2 CSVs. O segundo (`oferta_distribuicao.csv`, 48.943 linhas) é o **histórico pré-R160** (ICVM 400/476). Tinha campos `Juros` e `Atualizacao_Monetaria` (3% preenchidos no histórico), mas **parou de receber ofertas novas em 2023**. `Numero_Processo` em formatos diferentes nos 2 CSVs — não dá join trivial. Não ajuda.

## Opções de pivot

### Opção A — Enriquecer R160 com os campos não-lidos (½ dia)
- Adicionar leitura de `Tipo_lastro`, `Descricao_lastro`, `Descricao_garantias`, `Avaliador_Risco`, `Identificacao_devedores_coobrigados`, `Endereco_emissor_rede_mundial_computadores`, `Destinacao_recursos`, `Agente_fiduciario`, `Escriturador`, `Custodiante` em `OfertaCVM`.
- Estender `Oferta` com `lastro_descricao: str | None`, `garantias: str | None`, `rating_agencia: str | None`, `devedores: str | None`, `prospecto_url: str | None` (via endereço do emissor + página da oferta na CVM).
- Mapper `cvm_to_oferta` propaga.
- Raio-X mostra esses campos quando presentes — selo `Fonte: CVM R160`, confiança alta.
- **Não resolve taxa estimada** (segue como está hoje).
- **Custo:** baixo. **Valor:** médio-alto (lastro/rating é hoje o que o assessor mais pediria no caso de CRI/CRA).

### Opção B — Pipeline de prospecto via scraping `sistemas.cvm.gov.br/?ofertasdist` (3-5 dias)
- Para cada `Numero_Requerimento`, scrape a página da oferta na CVM (deve existir URL canônica), baixar prospecto, rodar LLM.
- Risco anti-bot, SPA, sessão.
- Mantém a promessa "taxa do prospecto" do plano original.
- **Custo:** alto. **Valor:** alto. **Risco:** alto.

### Opção C — A + B (1 dia + 3 dias)
- Primeiro garantir Opção A (entrega segura de lastro/rating/garantias).
- Depois tentar pipeline de prospecto (B). Se falhar, ainda temos A entregue.
- **Custo:** alto. **Valor:** muito alto. **Risco:** controlado (A já entrega valor).

### Opção D — Só estimativa, declarar fronteira na demo (0 dia)
- Manter pipeline atual; mover D22 para outras melhorias (testes pendentes, conserto do `news/ipe.py`, tools do co-piloto).
- **Custo:** zero. **Valor:** zero novo. **Risco:** zero.

## Recomendação

**Opção C (A primeiro, B depois)**, com checkpoint:

1. **D22a/b refeitos** = enriquecimento R160 + conserto IPE (3 dias úteis: 21–23/05).
2. **D22c–g** = pipeline prospecto via scraping CVM (4 dias úteis: 24–27/05).
3. **D22h** = entrega final 28/05.

Justificativa: Opção A sozinha já cumpre o espírito da recomendação do parecer ("entregue dados auditáveis até onde for possível"). Opção B é o ideal mas tem risco de não fechar em prazo — fazer A antes preserva a entrega.

## Decisão

**Pendente decisão do usuário.** Esse documento mostra os fatos; a escolha entre A / B / C / D é estratégica e depende do apetite a risco.
