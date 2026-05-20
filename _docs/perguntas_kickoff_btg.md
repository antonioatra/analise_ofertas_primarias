# Perguntas para o Kickoff com o BTG — 08/05/2026

> **Objetivo desta sessão:** alinhar premissas que travam decisões de design antes da entrega final em 28/05.
> **Não pretendemos:** demo finalizada (essa é dia 28). Hoje é tira-dúvidas.
> **Documentos de referência:** [`TAPI - BTG.pdf`](TAPI%20-%20BTG.pdf) · [`implementation_plan.md.resolved`](implementation_plan.md.resolved)

---

## Status — atualizado 20/05/2026 (D21)

Sem reunião formal de kickoff confirmada com o BTG, as premissas abaixo foram resolvidas internamente (ver `_docs/tarefas_ate_28_05.md` §0 "Decisões — RESOLVIDAS em 10/05") ou por insumo do parceiro Carol (15/05).

| § | Tema | Status | Resolução |
|---|---|---|---|
| 1 | Audiência alvo | ✅ resolvido | Assessor / RM da rede BTG Digital (aderência ao TAPI) |
| 2 | Fontes de dados oficiais | ✅ resolvido | CVM R160 + IPE + BCB + ANBIMA + BRAPI; B3 e ANBIMA Data fora do v0 |
| 3 | Notícias para RAG | ✅ resolvido | RSS público (G1/InfoMoney/Brazil Journal) + CVM IPE; sem Bloomberg/Refinitiv |
| 4 | Informação privada × pública | ✅ resolvido | Apenas dados públicos; pré-marketing ignorado |
| 5 | Lastro Decoder | 🟡 reduzido | Cortado v0 (depende de prospecto); R160 estrutural + flags incentivada/sustentável |
| 6 | Macro Calendar Awareness | ✅ resolvido | COPOM + IPCA + Tesouro (D9-D10); badge informativo, não alerta proativo |
| 7 | Primário ↔ Secundário | 🟡 escopo declarado | Debêntures via ANBIMA; CRI/CRA/CDB ficam fora por liquidez secundário; limitação documentada |
| 8 | Métricas de sucesso | ⏸ aberto | Sem KPI formal além do TAPI; usamos aderência ao TAPI + parecer sênior |
| 9 | Apresentação final | ⏸ aberto | Assume-se: deck + demo navegável + README + código git |
| 10 | Pós-projeto e evolução | ⏸ aberto | Roadmap v1 documentado em `tarefas_ate_28_05.md` §"Itens para v1" |
| 11 | Riscos (Next.js, prazo, scraping) | ✅ resolvido | Next.js+FastAPI mantido (validado pelo parceiro 15/05); scraping vitrines → v1; mock só em `DEMO_MODE` |
| 12 | Logística | ⏸ aberto | Comunicação assíncrona; sem mentor técnico designado |
| 13.1 | Framing classificação × detecção | ✅ resolvido | Detecção com explicação rastreável é o spotlight (arquitetura `scoring → anomaly → opportunity → xai`) |
| 13.2 | Tolerância a amostra pequena | ✅ resolvido | Selo `confianca: baixa/media/alta` no payload; anomalias `confianca:baixa` marcadas "indicativa, não acionável" |
| 13.3 | Detecção × prazo TAPI | ✅ resolvido | Regras estatísticas auditáveis (z-score do residual XAI, z-score de spread); sem ML supervisionado no v0 |

Perguntas abaixo mantidas integralmente como **histórico do raciocínio** que levou às decisões. Itens ⏸ ficam para o ponto de contato pós-entrega ou no próprio dia 28/05.

---

## 1. Audiência e caso de uso prioritário

A solução pode atender 3 perfis distintos com priorizações conflitantes. Qual é o foco?

1. **Assessor / RM da rede BTG Digital** — objetivo: agilizar leitura de ofertas para conversar com cliente. Prioriza tabela densa + síntese rápida.
2. **Cliente final autosserviço (varejo)** — objetivo: decisão de alocação informada. Prioriza explicações didáticas (XAI, lastro decoder).
3. **Mesa de wealth / private** — objetivo: análise comparativa entre BTG e XP. Prioriza primário↔secundário e detecção de anomalias.

→ **Pergunta:** qual perfil é o cliente alvo da demo final? Vamos otimizar narrativa, copy e densidade de informação para esse perfil.

---

## 2. Fontes de dados oficiais

O TAPI menciona "APIs públicas, integrações ou web scraping". Já mapeamos:

| Fonte | Cobertura | Status |
|-------|-----------|--------|
| **CVM `dados.cvm.gov.br`** | Cadastro de ofertas registradas (CVM 160) | A integrar |
| **ANBIMA Data** | Debêntures incentivadas, secundário | A integrar (com auth?) |
| **BCB SGS** | SELIC, IPCA, CDI | ✅ integrado (v0) |
| **B3 / CETIP** | Negócios secundário, vértices DI | A integrar |
| **Scraping BTG / XP** | Vitrine de ofertas em distribuição | Plano B |

→ **Perguntas:**
1. O BTG pode disponibilizar **acesso pago** à ANBIMA Data ou outras fontes proprietárias?
2. Existe **API interna** do BTG com inventário de ofertas em distribuição que poderíamos consumir (mesmo em ambiente de teste)?
3. **Scraping da vitrine BTG** é aceitável para o demo, ou prefere que evitemos?
4. O BTG tem feed de **dados de mercado secundário** (CETIP/B3) que podemos usar para o Diferencial 2 (Primário ↔ Secundário)?

---

## 3. Notícias para RAG (Diferencial 5)

Co-piloto contextualiza ofertas com notícias do emissor. Pensamos em Valor Econômico, InfoMoney, Brazil Journal.

→ **Perguntas:**
1. O BTG tem **acesso institucional** a algum desses (Bloomberg, Refinitiv, Valor PRO)?
2. Existe **research interno** (relatórios do BTG sobre emissores) que devemos indexar como fonte preferencial?
3. O agente pode **citar análises do próprio BTG** publicamente, ou há restrições?

---

## 4. Tratamento de informação privada vs pública

→ **Perguntas:**
1. A demo deve operar **somente com informação pública**, ou vamos incluir dados internos?
2. Se internos, qual o **nível de classificação** aceitável (apenas pública, confidencial restrita, etc.)?
3. **Como tratar ofertas em pré-marketing** (que ainda não estão na CVM)? O agente deve ignorá-las?

---

## 5. Lastro Decoder (Diferencial 1)

Para CRI/CRA, queremos decompor o lastro: devedor real, concentração, setor, qualidade.

→ **Perguntas:**
1. Qual a **profundidade esperada** dessa análise? Apenas extração estruturada do prospecto, ou cruzamento com bureaus de crédito?
2. O BTG tem **base de ratings de lastro** ou usaremos rating do emissor como proxy?
3. Quão importante é **detectar concentração escondida** (ex: securitização que parece pulverizada mas tem 1 devedor predominante)?

---

## 6. Macro Calendar Awareness (Diferencial 6)

Alertar quando uma oferta fecha em janela próxima a evento macro relevante (COPOM, IPCA, leilão Tesouro).

→ **Perguntas:**
1. O BTG quer alertas **proativos** ("essa oferta fecha 1 dia antes do COPOM — risco assimétrico"), ou só badge informativo?
2. Quais eventos são **prioritários** além de COPOM? Decisões Fed, Payroll, divulgação fiscal interna?
3. O agente deve **inferir intenção de timing** (BTG está deliberadamente lançando antes do COPOM?) ou apenas reportar?

---

## 7. Comparação Primário ↔ Secundário (Diferencial 2)

→ **Perguntas:**
1. Qual a **fonte preferida** de dados de secundário? CETIP, B3, ANBIMA Data, ou interno do BTG?
2. Para títulos **iliquidos no secundário**, como tratar? Considerar pares aproximados ou ocultar a comparação?
3. Há **tolerância de bps** abaixo da qual o BTG considera "alinhado" e não vale a pena destacar?

---

## 8. Métricas de sucesso

→ **Perguntas:**
1. Como o BTG vai **medir** o sucesso desta entrega? (correção das análises, UX da demo, completude de fontes, etc.)
2. Algum **KPI específico** do projeto além do TAPI?
3. Existe **benchmark interno** (ferramenta atual do BTG) contra a qual seremos comparados?

---

## 9. Apresentação final (28/05)

→ **Perguntas:**
1. **Formato esperado**: deck + demo navegável + README, ou algo mais?
2. **Duração** da apresentação?
3. **Audiência**: tech / produto / negócio?
4. Vão querer o **código-fonte** entregue? Em qual formato (zip, git, repositório próprio)?
5. **Demo offline** ou pode depender de internet (Ollama local vs OpenAI cloud)?

---

## 10. Pós-projeto e evolução

→ **Perguntas:**
1. Esse é um **case fechado** (entrega 28/05 e fim) ou pode evoluir como produto?
2. Em caso de evolução, o BTG tem interesse em **incorporar a equipe / contratar**?
3. **Direitos sobre o código** ficam com o BTG, comigo, ou compartilhados?

---

## 11. Riscos que identificamos e queremos validar

1. **Recomendação Streamlit do TAPI vs entrega Next.js**: optamos por SPA polida em Next.js + FastAPI (LangChain/LangGraph atendem o requisito Python). A divergência é **bem-vinda como "ir além do escopo"**?
2. **24 dias até a entrega final** com 6 diferenciais ambiciosos. Se precisarmos cortar, qual é o **diferencial menos crítico** na visão do BTG?
3. **Prazo curto inviabiliza scraping resiliente** de múltiplas fontes. Aceita demo com 1–2 conectores reais + mock realista para o resto, contanto que o pipeline esteja pronto?

---

## 12. Logística

→ **Perguntas práticas:**
1. **Próximos pontos de contato** entre 08/05 e 28/05? Daily? Weekly? Email assíncrono?
2. **Canal de comunicação** preferido (Slack, Teams, email)?
3. Existe **mentor técnico** designado pelo BTG para tirar dúvidas durante o desenvolvimento?
4. O BTG quer **reviews intermediários** (semana de 12/05 e 19/05) ou apenas a entrega final?

---

## 13. Questões emergentes pós-kickoff (atualizado 14/05/2026)

Estas perguntas surgiram após o kickoff de 08/05, durante o refinamento dos critérios das variantes de comparator (D12). Levar em qualquer próximo ponto de contato (review intermediário, async).

### 13.1 Framing do produto — classificação vs detecção

Durante o D12 ficou claro que o produto pode ser posicionado em dois eixos:

- **Eixo A — classificação estrutural**: scoring multi-critério de ofertas comparáveis. Pergunta respondida: *"qual oferta é a melhor desta safra?"*. Valor: ordenação, comparabilidade. Risco: vira commodity (XP Pro, Selic+, comitê interno já fazem alguma versão disso).
- **Eixo B — detecção de oportunidades anômalas**: emissões cuja precificação **diverge do comportamento esperado condicionado às features observáveis** (rating, prazo, setor, sentiment). Pergunta respondida: *"esta oferta está mal precificada e por quê?"*. Valor: relative value. Risco: amostra pequena pode gerar falsos positivos.

A arquitetura proposta (`scoring` → `anomaly` → `opportunity` → `xai`) atende ambos, com peso de produto ajustável. Mas a narrativa da apresentação final precisa escolher onde colocar o spotlight.

→ **Pergunta:** *"Na prática, vocês enxergam mais valor em um sistema que classifica estruturalmente ofertas comparáveis ou em um sistema que detecta emissões potencialmente mal precificadas com explicação rastreável?"*

Nossa hipótese de trabalho (não confirmada) é que **detecção com explicação rastreável** é mais diferenciada para o BTG porque assessor já tem ranking estrutural — o que não tem é "este CRA específico está com spread 1.8σ acima do esperado dado rating+prazo, e o motivo está na linha X do prospecto".

### 13.2 Tolerância a "amostra pequena" em métricas derivadas

O mercado brasileiro de IPO/FO tem volume baixo (poucas dezenas/ano). Métricas derivadas (excess return setor, z-score de spread, percentil de coordenador) usam N pequeno por construção. Resolvemos com tag `confianca: baixa/media/alta` no payload e marcando anomalias `confianca:baixa` como "indicativa, não acionável".

→ **Pergunta:** *"Em produto para assessor/cliente, vocês prefeririam que oportunidades de confiança baixa fossem (a) ocultadas, (b) exibidas com selo de risco metodológico, ou (c) exibidas igualmente — assessor tem maturidade para o disclaimer?"*

### 13.3 Detecção × prazo TAPI

Implementação inicial de `anomaly.py` é baseada em regras estatísticas simples + thresholds auditáveis (z-score do residual XAI, z-score de spread). Não há ML supervisionado nesta versão — é decisão consciente para preservar auditabilidade e caber no prazo.

→ **Pergunta:** *"Para o nível dessa demo, regras estatísticas auditáveis são suficientes, ou já existe expectativa de modelo aprendido (mesmo que simples)?"*

---

## Apêndice — O que vou apresentar dia 08

Para a sessão ser produtiva, levarei:

- ✅ Plano técnico ([`implementation_plan.md.resolved`](implementation_plan.md.resolved)) e arquitetura ([`architecture_workflow.md.resolved`](architecture_workflow.md.resolved))
- ✅ Wireframes das 4 telas ([`radar_decisoes_mercado_spec.md`](radar_decisoes_mercado_spec.md))
- ✅ Frontend Next.js navegável (mock + integração BCB real)
- ✅ Backend FastAPI rodando localmente com 8 endpoints
- ✅ Schema Pydantic dos 5 tipos de ativo + os 6 diferenciais mapeados
- ✅ LangGraph hello-world (router → screener_tool → synthesizer)
- ✅ 1 conector real (BCB SGS) ponta-a-ponta
- 🟡 Lista priorizada de tarefas v1 (até 20/05) condicionada às respostas acima
