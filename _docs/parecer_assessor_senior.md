# Parecer Técnico — Avaliação de Solução para Distribuição de Ofertas Primárias

**De:** Mesa de Renda Fixa / Assessoria Sênior
**Para:** Equipe de Produto — Agente Inteligente de Ofertas Primárias
**Data:** 06/05/2026
**Assunto:** Avaliação crítica das fontes de dados, conectores e adequação ao padrão de mesa institucional. Recomendações de substituição e melhoria, priorizadas para entrega em 28/05/2026.

---

## Sumário Executivo

A solução apresentada possui **fundação de engenharia sólida** (cache, retry, fallback, tipagem) e **escolha conservadora de fontes oficiais** (BCB, CVM, ANBIMA, Tesouro Transparente). Como **prova de conceito** para o BTG é defensável.

Como **ferramenta para assessor operar com cliente**, não é. Faltam os três insumos sem os quais não existe advisory de renda fixa de crédito privado:

1. **Termos econômicos da oferta** (taxa, indexador, prazo, ticket, garantias)
2. **Rating da emissão**
3. **Comunicados regulatórios** do emissor (Fato Relevante, IPE)

Este parecer detalha cada lacuna, indica a fonte canônica que deveria substituir o que está em uso, e ordena as correções por impacto e custo de implementação.

---

## 1. Avaliação por fonte de dados

### 1.1 Banco Central — `backend/ingestion/macro/bcb.py`

**Avaliação:** ⭐⭐⭐⭐⭐ Aprovado com uma correção pontual.

A escolha do SGS (Sistema Gerador de Séries Temporais) é a correta — é a fonte primária canônica do BACEN, sem auth, com SLA institucional.

**Ponto de atenção — série 4188 (Focus IPCA 12m):**
O comentário no próprio código (`bcb.py:140-158`) admite que a série retorna às vezes projeção mensal, e a heurística aplicada é `if valor >= 2.0`. Isso é frágil: em ciclo de queda do IPCA (cenário plausível em 2026-2027), o número correto pode ser legitimamente abaixo de 2% e será suprimido. Em mesa, suprimir um número sem aviso é pior do que mostrar errado.

**Recomendação:**
- Substituir série 4188 (SGS) pela **API Olinda do BCB** — endpoint oficial dedicado às expectativas Focus:
  `https://olinda.bcb.gov.br/olinda/servico/Expectativas/versao/v1/odata/ExpectativasMercadoTop5Anuais`
- Para IPCA acumulado 12m, usar séries SGS **4427/4428** (já consolidadas como acumulado 12m) em vez da composição manual de 12 observações mensais (433).

**Custo:** 2-3 horas. **Impacto:** elimina ambiguidade semântica em campo exibido ao usuário.

---

### 1.2 Tesouro Transparente — `backend/ingestion/connectors/tesouro.py`

**Avaliação:** ⭐⭐⭐⭐⭐ Tecnicamente correto. **Fora do escopo central.**

Tesouro Direto é dívida pública. O escopo declarado do produto (`project_btg_case.md`) é **renda fixa primária privada**: debêntures, CRI, CRA, CDB, LCI, LCA, LF.

A inclusão do Tesouro só faz sentido como:
- **Curva benchmark** para apreçamento (NTN-B 2030 como referência para uma debênture incentivada IPCA+ 2030)
- **Ativo livre de risco** para cálculo de prêmio de crédito

**Recomendação:**
- Manter o conector, mas **reposicionar o uso na UI**: Tesouro não aparece como "oferta" — aparece como **"benchmark de curva"** ao lado de cada debênture incentivada com vencimento próximo. Isso é o que assessor faz mentalmente: "essa NTN-B 2030 está pagando 6,2%; essa debênture incentivada de 2030 está pagando IPCA+7,4% — o spread de crédito é 120 bps, faz sentido para o rating?".
- Posicionamento sugerido na UI: campo `benchmark_tesouro` em cada oferta IPCA+ ou prefixada, com cálculo automático de spread.

**Custo:** 4-6 horas (UI + cálculo). **Impacto:** transforma um dado "decorativo" em informação acionável.

---

### 1.3 CVM Resolução 160 — `backend/ingestion/connectors/cvm.py`

**Avaliação:** ⭐⭐⭐⭐ Fonte certa, **uso parcial**.

Esta é a maior lacuna do produto. A CVM, via dataset `oferta_distribuicao.zip`, entrega exatamente o conjunto de campos administrativos:

| Campo | Disponível? |
|---|---|
| Emissor, CNPJ | Sim |
| Coordenador líder | Sim |
| Datas (requerimento, registro, encerramento) | Sim |
| Quantidade e valor total registrado | Sim |
| Flag de incentivada (Lei 12.431) | Sim |
| Flag de sustentável | Sim |
| Público-alvo | Sim |
| **Taxa de remuneração** | **Não** |
| **Indexador (CDI+, IPCA+, prefixado)** | **Não** |
| **Rating da emissão** | **Não** |
| **Composição do lastro (CRI/CRA)** | **Não** |
| **Garantias e covenants** | **Não** |
| **Cronograma de cupons** | **Não** |
| **Ticket mínimo** | **Não** |

Isso significa que, com apenas a CVM, o agente sabe **quais ofertas existem** mas **não sabe os termos das ofertas**. Para uma mesa, isso é o equivalente a um cardápio sem preços.

**Consequência direta nos diferenciais declarados:**

| Diferencial | Depende de | Status com CVM apenas |
|---|---|---|
| 1 — Lastro Decoder (CRI/CRA) | Composição do lastro | ❌ Inviável |
| 2 — Primário↔Secundário | Taxa primária + taxa secundária | ❌ Inviável (taxa primária ausente) |
| 3 — Janela de Reserva Inteligente | Prazo + qualidade | ⚠️ Parcial (prazo sim, qualidade não) |
| 4 — Macro-XAI Waterfall | Decomposição da taxa | ❌ Inviável (não há taxa) |
| 5 — RAG sobre notícias | Notícias + emissor | ✅ Viável |
| 6 — Macro Calendar Awareness | Calendário macro | ⚠️ Parcial |
| 7 — Comparador Head-to-Head | Todos os campos econômicos | ❌ Inviável |

**5 dos 7 diferenciais não funcionam com dado real** sem complementação.

**Recomendação — pipeline de prospecto:**

1. **Fonte canônica:** o **prospecto** (anúncio de início + escritura) é onde os termos vivem. Está disponível em PDF na página da oferta no site da CVM e nos sites dos coordenadores (BTG Investimentos, XP Investimentos, Itaú BBA, Bradesco BBI).
2. **Pipeline sugerido:**
   - Para cada oferta CVM em distribuição, buscar o link do anúncio de início no campo `URL_Documento` do dataset CVM IPE.
   - Baixar PDF, extrair texto (PyPDF2 / pdfplumber).
   - Aplicar LLM (já está na stack) com prompt estruturado que devolve `Pydantic` schema com: `taxa`, `indexador`, `prazo_anos`, `ticket_minimo`, `rating_inicial`, `coordenadores`, `garantias`, `lastro_descricao`.
   - Persistir em banco com `source_pdf_url` e `extraction_confidence`.
3. **Para o demo:** curar manualmente 5-10 ofertas reais ativas em maio/2026 (ex: debênture incentivada Eletrobras, CRA Raízen, etc) com termos extraídos validados. **Isso destrava os Diferenciais 1, 2, 4 e 7 com dado real para a apresentação.**

**Custo:** 3-5 dias para o pipeline + 1 dia para curadoria das 10 ofertas demo. **Impacto:** **é a diferença entre POC e produto.**

**Fontes complementares à CVM (importantes):**
- **CVM IPE** (`dados.cvm.gov.br/dataset/cia_aberta-doc-ipe`): Comunicados ao Mercado e Fato Relevante. **Crítico** — é o que assessor lê de manhã para saber se uma oferta foi adiada, se um rating foi rebaixado, se houve M&A no emissor.
- **CVM RAD** (`www.rad.cvm.gov.br`): consulta de documentos por emissor.
- **Dispensa de prospecto (Resolução 160 simplificada):** nem toda oferta passa por R160 plena. Existem regimes simplificados (público-alvo profissional, esforços restritos). Verificar se o filtro `Tipo_Oferta == 'PRIMARIA'` cobre todos esses regimes — provavelmente cobre, mas vale auditar.

---

### 1.4 ANBIMA Secundário — `backend/ingestion/connectors/secundario.py`

**Avaliação:** ⭐⭐⭐⭐ Fonte legítima. **Cobertura limitada — declare a limitação.**

O TXT diário ANBIMA é referência de mercado para debêntures. **Não cobre:**
- CRI / CRA (mercado secundário ilíquido por natureza)
- CDB / LCI / LCA (não negociados em ambiente público)
- FIDC

**Recomendação:**
- **Não tentar consertar** — o secundário desses produtos é estruturalmente raro. Documente como **limitação consciente** no deck e na UI: "Comparativo primário↔secundário disponível para debêntures (cobertura ANBIMA). Para CRI/CRA/CDB, comparação é vs benchmark de produto similar."
- Para CRI/CRA, o substituto é **comparar com a curva NTN-B + spread setorial mediano** (por exemplo, "CRI imobiliário high-grade negocia em IPCA+1,2% sobre NTN-B" — esse é o benchmark mental do mercado).
- Considerar adicionar **B3 — boletim diário de debêntures** (`www.b3.com.br/pt_br/market-data-e-indices/servicos-de-dados/market-data/historico/renda-fixa/`) como fonte complementar; cobre operações efetivas, não apenas indicativas.

**Custo:** 0h (declarar limitação) ou 1 dia (B3 boletim). **Impacto:** transparência institucional > tentar esconder lacuna.

---

### 1.5 Yahoo Finance — `backend/ingestion/macro/yahoo.py`

**Avaliação:** ⭐⭐ **Substituir.**

`query1.finance.yahoo.com/v8/finance/chart/^BVSP` é endpoint **não-suportado oficialmente** pela Yahoo. Está atrás de Cloudflare, retorna 401/403/429 sem User-Agent realista (o código tem que spoofar Chrome). Em apresentação ao BTG, ter o Ibov caindo "Yahoo offline" no topo da tela é caro.

Adicionalmente: Ibovespa em uma tela de **renda fixa primária** é decorativo. O cliente comprando uma debênture não decide pelo Ibov.

**Recomendações, em ordem de preferência:**

| Substituto | URL | Auth | Notas |
|---|---|---|---|
| **B3 oficial** | `arquivos.b3.com.br/api/download/...` | Não | Cotações de fechamento. Latência D-1. |
| **BRAPI** | `brapi.dev/api/quote/^BVSP` | Token grátis | Mantida pela comunidade brasileira; estável. |
| **Yahoo** | (atual) | "User-Agent spoof" | **Não usar em produto institucional.** |

**Recomendação adicional:** mover Ibov para um cantinho discreto da UI (footer ou sidebar) como contexto, não como destaque. **O destaque do produto é a oferta, não o índice de bolsa.**

**Custo:** 2-3 horas. **Impacto:** elimina ponto de falha visível em demo + alinhamento de hierarquia visual.

---

### 1.6 Notícias RSS — `backend/ingestion/news/collector.py`

**Avaliação:** ⭐⭐⭐ Início razoável. **Faltam as fontes que importam para advisory.**

Os 3 feeds escolhidos (G1 Economia, InfoMoney, Brazil Journal) cobrem **macro/mercado**. Não cobrem o que assessor de RF lê para decidir sobre uma oferta primária:

**Lacunas críticas:**

1. **CVM IPE — Fato Relevante**: comunicado oficial do emissor sobre eventos relevantes. Toda decisão de "manter / sair / não entrar" em uma oferta passa por aqui.
   - Endpoint: `dados.cvm.gov.br/dados/CIA_ABERTA/DOC/IPE/DADOS/ipe_cia_aberta_2026.csv`
2. **B3 — Comunicados ao Mercado**: emissões, eventos corporativos.
   - Endpoint: B3 RIDX feeds.
3. **Agências de rating** (Fitch / Moody's / S&P): publicações de rating action. APIs pagas — para POC, basta o site público com scraping pontual.
4. **ANBIMA — comunicados**: alterações em metodologia, revisões de curva.

**Pontos técnicos no código atual:**

- `collector.py:62-73` — matching por word-boundary regex ainda gera falso positivo. Exemplo: "Vale" é nome do emissor mas também palavra comum; "Inter" pode pegar "interino", "interrupção". Word boundary mitiga, não resolve.
- **Sem dedupe entre fontes:** mesma notícia em InfoMoney + G1 entra duas vezes na timeline.
- Brazil Journal RSS frequentemente entrega só excerto — o link pode levar a paywall, frustrando o usuário.

**Recomendações:**

1. **Adicionar IPE CVM como feed prioritário** (1 dia). É a fonte de verdade.
2. **Score de confiança no matching** — em vez de boolean, usar score 0-1 baseado em proximidade do nome com termos âncora ("emissão", "debênture", "rating", "captação"). Notícia "Vale anuncia captação de R$ 2 bi" tem score 0.95; "vale a pena investir" tem 0.0.
3. **Dedupe por similaridade de título** (Levenshtein > 0.85 = mesma notícia). Manter a fonte com mais texto.
4. **Avisar paywall na UI** quando a fonte é Brazil Journal e o resumo é < 200 chars.

**Custo:** 2-3 dias para o pacote completo. **Impacto:** transforma o feed de "decorativo" em "operacional".

---

## 2. Lacunas estruturais não cobertas por nenhum conector atual

### 2.1 Rating

Sem rating, não existe assessoria de RF de crédito privado. Mesmo um campo `rating: str | None` populado **manualmente** para 10-15 emissores demo dá mais credibilidade do que 100 ofertas sem rating.

**Plano mínimo viável:**
- Tabela CSV curada (`backend/data/ratings_curated.csv`) com colunas `emissor`, `agencia`, `rating`, `data_acao`, `outlook`, `fonte_url`.
- Atualizar manualmente 1x para o demo.
- Em v1+: pipeline de scraping nas páginas públicas de Fitch BR / Moody's BR / S&P Global.

**Custo:** 4 horas (curadoria + integração). **Impacto:** alto — campo presente em toda tela de oferta.

### 2.2 Calendário Macro completo

`bcb.py` traz Focus, mas o calendário macro do mercado tem mais peças:

| Evento | Fonte canônica | Endpoint |
|---|---|---|
| Reuniões COPOM (decisão) | BCB | `bcb.gov.br/api/conteudo/app/copom/calendariocopom` |
| Divulgação IPCA | IBGE | `servicodados.ibge.gov.br/api/v3/agregados/...` |
| Leilões Tesouro | Tesouro Nacional | `tesouronacional.gov.br/...` (cronograma anual) |
| Payroll / Fed (EUA) | Investing.com calendar (não-oficial) ou Trading Economics | Pago em geral |

**Recomendação:** começar pelos 3 primeiros (todos brasileiros, oficiais, gratuitos). Diferencial 6 declarado vira viável.

**Custo:** 1-2 dias. **Impacto:** Diferencial 6 deixa de ser vaporware.

### 2.3 Disclaimer regulatório

O produto, **mesmo em POC**, deve carregar disclaimer:

> "Material de caráter exclusivamente informativo, elaborado para fins ilustrativos. Não constitui recomendação de investimento, análise de valor mobiliário (CVM Res. 20) ou consultoria (CVM Res. 19). Investimentos em ofertas primárias envolvem riscos de crédito, liquidez e prazo. Consulte sempre o prospecto da oferta e seu assessor de investimentos."

Em produto institucional sério, isso é não-negociável — vai em rodapé fixo, em modal ao primeiro acesso, e em qualquer export PDF.

**Custo:** 2 horas. **Impacto:** posicionamento profissional.

### 2.4 Rastreabilidade de cada número

Padrão de mesa: cada número exibido na tela tem que ter um **botão "ver fonte"** que mostra:
- URL da fonte primária
- Data de coleta
- Data de referência do dado
- Hash/versão do dataset (para CVM e Tesouro, o ZIP/CSV tem timestamp)

Isso vira diferencial competitivo direto. "De onde vem esse 7,4%?" tem que ser respondido em 1 clique.

**Custo:** 1 dia (já que os conectores guardam metadados, é só expor). **Impacto:** alto em credibilidade.

---

## 3. Avaliação dos diferenciais — viabilidade real

| # | Diferencial | Viabilidade hoje | Viabilidade após melhorias |
|---|---|---|---|
| 1 | Lastro Decoder | 0% (sem dado) | 70% (com pipeline prospecto) |
| 2 | Primário↔Secundário | 30% (só debêntures) | 80% (com extração de taxa) |
| 3 | Janela de Reserva | 60% (data sim, qualidade não) | 90% |
| 4 | Macro-XAI Waterfall | 0% (sem taxa) | 75% |
| 5 | RAG notícias | 70% (RSS ok, falta IPE) | 90% |
| 6 | Macro Calendar | 30% (só Focus) | 85% |
| 7 | Head-to-Head | 0% (sem termos) | 85% |

**Cálculo:** sem as melhorias, **2 dos 7 diferenciais estão acima de 50% de viabilidade**. Com as melhorias propostas, **6 dos 7 ficam acima de 75%.**

---

## 4. Plano priorizado — 22 dias úteis até 28/05

| Prio | Item | Dias | Bloqueia |
|---|---|---|---|
| **P0** | Pipeline de extração de prospecto (10 ofertas curadas) | 4 | Diff 1, 2, 4, 7 |
| **P0** | Tabela curada de ratings (15 emissores) | 0,5 | Toda UI de oferta |
| **P0** | Substituir Yahoo por B3/BRAPI | 0,5 | Estabilidade da demo |
| **P0** | Disclaimer regulatório + "ver fonte" em cada número | 1,5 | Posicionamento |
| **P1** | Adicionar IPE CVM ao news collector | 1 | Diff 5 |
| **P1** | Calendário macro: COPOM + IPCA + Tesouro | 2 | Diff 6 |
| **P1** | Corrigir série Focus IPCA (Olinda) | 0,5 | Veracidade do número |
| **P1** | Dedupe + score no news matching | 1,5 | Qualidade Diff 5 |
| **P2** | Reposicionar Tesouro como benchmark de curva | 1 | Diff 4 |
| **P2** | B3 boletim diário de debêntures | 1 | Cobertura Diff 2 |
| **P3** | Pipeline contínuo (não curadoria manual) de prospectos | 3-5 | v1 pós-entrega |

**Total P0+P1:** ~12 dias úteis. **Sobra:** ~10 dias para integração, polish, deck e ensaios.

---

## 5. Veredito

**Como POC entregue ao BTG em 28/05/2026:**
A solução pode ser apresentada com **alta confiança** se o plano P0 for executado. Os pontos fortes (engenharia, fontes oficiais, separação clara mock vs real) são reais e raros em POCs. Os pontos fracos (lacuna de termos econômicos, rating, comunicados regulatórios) são corrigíveis no prazo.

**Como produto institucional para uso de assessor com cliente:**
Não está pronto e não estará pronto em 28/05. **Isso não é um problema** — POC bem definida deixa claro o caminho de produção. O deck final deve declarar:
- O que está pronto (POC funcional, demo navegável, 6/7 diferenciais com dado real)
- O que não está pronto e por quê (ratings via parceria com agência, IPE em tempo real, B3 secundário ampliado)
- Quanto custa fazer (engenharia + dados + compliance)

Esse é o tipo de honestidade que **vende** uma POC para um banco. O contrário — esconder lacunas — é o que **mata** uma POC.

---

**Ass.**
Mesa de Renda Fixa — Distribuição Primária
06/05/2026
