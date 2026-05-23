# Manual de Métricas — Ofertas Primárias

> **Versão final:** 14/05/2026 (decisões do D12).
> **Substitui:** rascunho `manual_metricas_rv_fii.md` (nunca formalizado).
> **Implementação:** `backend/core/scoring.py` (D13), `backend/core/anomaly.py` (D13.5), `backend/core/opportunity.py` (D14.5).

---

## 1. Política metodológica

Toda métrica que afeta decisão de investimento neste sistema obedece a três regras inegociáveis:

1. **Sem curadoria silenciosa.** Critérios derivam de distribuições observáveis (percentil, z-score, excess return). Quando inevitável usar curadoria (gestora nova sem histórico), a degradação é explícita — flag visível no payload e no UI.
2. **Auditabilidade por construção.** Cada número retorna `{valor, expressao, fonte_url, data_coleta, amostra, confianca}`. O popover "ver fonte" do D18 mostra a fórmula literal, não a narrativa.
3. **Confiança explícita.** Toda métrica derivada carrega tag `confianca` calculada a partir de `(amostra, recência, cobertura)`. Anomalias em critérios `confianca: baixa` são marcadas "indicativa, não acionável" pelo `opportunity.py`.

### Contrato do payload (parte do D13, não anexo)

```json
{
  "criterio": "excess_return_setor_12m",
  "valor": 0.018,
  "expressao": "median(R_oferta(D+30) - R_setor(D+30))",
  "fonte_url": "https://brapi.dev/api/quote/ibov-materials",
  "data_coleta": "2026-05-14T14:30:00-03:00",
  "amostra": 4,
  "confianca": "baixa"
}
```

### Regras de `confianca`

| Critério | Condição |
|----------|----------|
| `baixa` | N < 5 **ou** janela disponível < 90 dias |
| `media` | 5 ≤ N < 20 |
| `alta` | N ≥ 20 |

### Tabela de benchmark (excess return)

| Benchmark | Granularidade | Confiança máxima |
|-----------|---------------|------------------|
| Índice setorial B3 (IBOV Materials, Financials, …) | alta | `alta` |
| **IBOV total** (fallback) | baixa | `media` |
| Sem benchmark | — | campo omitido |

Fallback explícito, sem benchmark "semi-setorial inventado".

---

## 2. Variante RF × RF (8 critérios — formalização D22-polish.3)

Implementação em `backend/core/comparator.py`. Total dos pesos = 1.0. Critérios `n/a` (ex.: lastro sem CRI/CRA, prêmio sem secundário) são removidos do denominador na agregação — não distorcem o score.

| # | Critério | Peso | Fórmula | Fonte | Vencedor |
|---|----------|------|---------|-------|----------|
| 2.1 | Taxa Efetiva Anual (TEA) | 0.30 | `tea = to_tea(indexador, taxa, cdi, ipca)` — normaliza CDI/IPCA+/Pré para taxa nominal anual comparável | `math_engine.to_tea` + macro BCB | `tea_a > tea_b` (com banda de empate ±5 bps) |
| 2.2 | Score Oportunidade | 0.20 | Score do modelo composto (D14.5: `core/opportunity.py`) em [0,100] | `core/scoring.py` | `score_a > score_b` (empate <3 pontos) |
| 2.3 | Rating | 0.15 | `idx = RATING_ORDER[rating]` (AAA=0 … B=13) — menor índice = melhor | Avaliador R160 (`OfertaCVM.avaliador_risco`) ou prospecto | `idx_a < idx_b` |
| 2.4 | Lastro (CRI/CRA) | 0.10 | `quality_score` do Lastro Decoder (D6); `n/a` se nenhum dos dois é CRI/CRA | Curado em v0; `core/lastro_decoder.py` em v1 | `quality_a > quality_b` |
| 2.5 | Prêmio Primário↔Secundário | 0.10 | `premio_bps = (tea_primario − tea_secundario) × 10000`. `n/a` se ambos sem referência | ANBIMA secundário diário | `premio_a > premio_b` (empate <10 bps) |
| 2.6 | Janela de Reserva (urgência) | 0.05 | `urgency = f(dias_até_fechamento, score_oferta)` em [0,100] — menor = mais tempo de decisão | `math_engine.calcular_urgency_score` | `urgency_a < urgency_b` (empate <10 pontos) |
| 2.7 | Valor Mínimo | 0.05 | Valor em BRL — menor = mais acessível | R160 / prospecto | `valor_a < valor_b` |
| 2.8 | Incentivo Fiscal (IR PF) | 0.05 | Booleano: `tipo ∈ {"Debênture Incentivada", "LCI", "LCA"}` | R160 (`OfertaCVM.titulo_incentivado`) + `TipoOferta` | `a_isenta and not b_isenta` |

**Setor do emissor (D22-polish.9)** — `Oferta.setor` é resolvido via BrasilAPI a partir do `cnpj_emissor` do R160: GET `brasilapi.com.br/api/cnpj/v1/{cnpj}` retorna `cnae_fiscal` (CNAE primário, 7 dígitos), e a divisão (2 primeiros dígitos) entra na tabela curada `CNAE_SETOR` do conector (Energia / Imobiliário / Agronegócio / Financeiro / Logística / Saneamento / Telecom / Varejo / Alimentos / Indústria / Locação / Serviços / Saúde / etc.). Cobertura praticamente 100% (todo CNPJ tem CNAE registrado na Receita), cache 30d. Hoje o campo é **expositivo** (pílula no Screener, linha no Compare); na v1 pode entrar como peso no scoring quando tivermos amostra estatística de spread por setor.

Agregação:
```
score_a = Σᵢ (peso_i × indicador_a_venceu_i)        /  Σᵢ peso_i_aplicável
```

Onde `indicador_a_venceu_i ∈ {1, 0.5, 0}` (vence, empate, perde) e `peso_i_aplicável = 0` para critérios `n/a`.

### Confiança RF (efeito da flag `taxa_estimada` — D22h)

A TEA (critério 2.1) entra com confiança diferente conforme a origem da taxa:

| `taxa_estimada` | Origem | Confiança | Render UI |
|---|---|---|---|
| `False` | Extração do prospecto (D22g) com `extraction_status='OK'` e `extraction_confidence ∈ {alta, media}` | `alta`/`media` | ✔ verde + hover do trecho citado + link pro PDF |
| `True` | Estimativa heurística (D19): spread médio por tipo + CDI ao vivo | `baixa` (waterfall do Raio-X degrada por construção) | ⓘ amarelo + banner explicativo |

Quando uma oferta vai pra comparação com TEA estimada, o critério ainda é avaliado, mas a recomendação por perfil (conservador/arrojado) ganha disclaimer textual. Em v1 (pós-batch curado), a flag pode também entrar como pesinho próprio no `score_oportunidade`.

---

## 3. Variante IPO/Follow-on × IPO/Follow-on (6 critérios)

Total de pesos = 1.0. Para **IPO puro**, critério #6 é N/A → pesos renormalizam por fator 1/0.75.

### 3.1 Tamanho normalizado — peso 0.10

| Item | Valor |
|------|-------|
| Fórmula | `score = 1 + 4 × percentile_rank(volume_oferta, distribuição IPO/FO últimos 24m)` |
| Range | [1, 5] |
| Direção | contextual — sigmóide em torno da mediana (canal TAPI mira ofertas "do meio") |
| Fonte | CVM R160 histórico, agregação local |
| Notas | Penaliza ofertas <R$200M (risco de iliquidez no canal varejo) e >R$3B (alocação institucional pode esgotar antes do varejo) |

### 3.2 Score coordenador líder — peso 0.20

| Item | Valor |
|------|-------|
| Fórmula | `score_lider = 1 + 4 × percentile_rank(volume_coordenado_YTD, dist. coordenadores YTD)` |
| Sindicato | `score_total = 0.7 × score_lider + 0.3 × mean(score_demais)` |
| Agregação | Soma por CNPJ do coordenador no R160 dos últimos 12 meses (decisão D12: degradação para janela viva + cache 90d) |
| Range | [1, 5] |
| Confiança | `baixa` se coordenador não aparece no R160 12m (estreante/estrangeiro); aí `score = 3` (neutro) e flag visível |
| Notas | Substitui tabela curada da v1. ANBIMA ranking não consumido — preferimos derivação observável do próprio dado regulatório CVM |

### 3.3 Amplitude da faixa de preço — peso 0.15

| Item | Valor |
|------|-------|
| Fórmula | `amplitude = (preco_max − preco_min) / preco_midpoint` |
| Bandas | `<10% → score 5; 10-20% → score 3; >20% → score 1` |
| Direção | menor = melhor (incerteza precificada baixa) |
| Fonte | Prospecto preliminar, campo padrão da capa |
| Confiança | `alta` (dado bruto, não inferido) |

### 3.4 Lock-up controladores (meses) — peso 0.10

| Item | Valor |
|------|-------|
| Fórmula | valor direto em meses |
| Bandas | `<3m → score 1; 3-6m → score 3; ≥6m → score 5` |
| Direção | maior = melhor (sinal de comprometimento) |
| Fonte | Prospecto preliminar, seção "restrições à venda" |
| Confiança | `alta` |

### 3.5 Excess return histórico do setor — peso 0.20

| Item | Valor |
|------|-------|
| Fórmula | `er = median(R_oferta(D+30) − R_setor(D+30))` para os últimos 5 IPO/FO do mesmo setor B3 |
| Fallback | Se setorial indisponível, usa IBOV total. Marca `confianca: media`. |
| Range | em pp (pontos percentuais), normalizado para score 1-5 via sigmoide em torno de 0 |
| Direção | maior = melhor (setor com histórico positivo) |
| Fonte | CVM R160 (lista de IPOs anteriores) + BRAPI (preço D+30 e benchmark) |
| Confiança | `baixa` (N=5 sempre, mas é a janela mais profunda disponível) |
| Notas | **Decisão D12:** excess return relativo, não retorno absoluto — separa qualidade da oferta do regime de mercado (bull vs bear) |

### 3.6 Desconto vs tela / Diluição (só Follow-on) — peso 0.25

Critério dual: para Follow-on, divide-se em dois subcritérios de 0.125 cada. Para IPO puro, N/A → renormaliza.

**3.6a — Desconto vs tela D-1:**

| Item | Valor |
|------|-------|
| Fórmula | `desconto = (preco_tela_D-1 − preco_midpoint) / preco_tela_D-1` |
| Bandas | `<0% (prêmio) → score 1; 0-3% → score 3; 3-8% → score 5; >8% → score 3 (sinal de socorro)` |
| Fonte | BRAPI (D-1) + prospecto (midpoint) |
| Confiança | `alta` |

**3.6b — Diluição:**

| Item | Valor |
|------|-------|
| Fórmula | `diluicao = qtd_ofertada / qtd_existente` |
| Bandas | `<15% → score 5; 15-30% → score 3; >30% → score 1` |
| Direção | menor = melhor |
| Fonte | Prospecto |
| Confiança | `alta` |

---

## 4. Variante Emissão FII × Emissão FII (5 critérios)

IFIX segmentado **cortado em D12** (sem fonte sem voltar à curadoria). FII fica com 5 critérios coerentes, todos derivados. Total de pesos = 1.0.

### 4.1 Tamanho normalizado — peso 0.15

| Item | Valor |
|------|-------|
| Fórmula | `score = 1 + 4 × percentile_rank(volume_emissao, dist. FII 24m)` |
| Direção | contextual — sigmoide em torno da mediana (~R$300M em 2024-2025) |
| Fonte | CVM R160 histórico |

### 4.2 Score gestora — peso 0.25

| Item | Valor |
|------|-------|
| Fórmula | `score = 0.5 × percentile_rank(vol_36m) + 0.3 × percentile_rank(n_emissoes_36m) + 0.2 × taxa_conclusao` |
| Subscore `taxa_conclusao` | nº emissões da gestora completadas com sucesso / total iniciado |
| Range | [0, 1] → mapeado para [1, 5] |
| Agregação | Por CNPJ da gestora no R160 dos últimos 36 meses (decisão D12: janela viva + cache 90d) |
| Confiança | `baixa` se gestora não aparece (estreante); aí `score = 3` e flag visível |
| Notas | Substitui tabela curada de "top gestoras". Métrica observável, audita-se rodando o agregador |

### 4.3 Taxa de administração — peso 0.25

| Item | Valor |
|------|-------|
| Fórmula | `score = 1 + 4 × (1 − percentile_rank(taxa_adm, dist. FII ativos))` |
| Direção | menor = melhor (taxa baixa = retorno líquido maior) |
| Bandas indicativas | `<0.8%a.a. → score 5; 0.8-1.2% → score 3; >1.2% → score 1` |
| Fonte | Prospecto + informe mensal (cache) |
| Confiança | `alta` |

### 4.4 Prêmio/desconto sobre VP atual — peso 0.20

| Item | Valor |
|------|-------|
| Fórmula | `delta = (preco_emissao − VP_cota) / VP_cota` |
| Direção | desconto (delta < 0) = melhor para investidor |
| Bandas | `< −5% → score 5; ±5% → score 3; > +5% → score 1` |
| Fonte | BRAPI (preço atual) + IPE/Informe trimestral (VP cota) |
| Aplicação | Só para FII já listado emitindo nova série. Primeira emissão (FII novo): N/A → peso redistribui |
| Confiança | `alta` quando ambas as fontes presentes |

### 4.5 Custos totais de distribuição — peso 0.15

| Item | Valor |
|------|-------|
| Fórmula | `custos = (taxa_estruturacao + taxa_distribuicao) / volume_total` |
| Bandas | `<3% → score 5; 3-5% → score 3; >5% → score 1` |
| Direção | menor = melhor |
| Fonte | Prospecto, seção "demonstrativo de aplicação dos recursos" |
| Confiança | `alta` |

---

## 5. Camada de Detecção (`anomaly.py` — D13.5)

**Implementação inicial baseada em regras estatísticas simples e thresholds auditáveis.** Sem ML supervisionado, sem promessa de sofisticação que o prazo TAPI não comporta.

### 5.1 Detector 1 — Residual XAI anômalo

```
z = (residual_emissor_oferta − mean(residuais_mesmo_rating))
    / std(residuais_mesmo_rating)

flag se |z| ≥ 2
```

Input: `residual_emissor` da decomposição em `ml/xai_explainer.explain_oferta_rf`. A distribuição de comparação é montada offline a partir do backlog de ofertas R160 do mesmo rating.

**Interpretação:** uma oferta cujo residual emissor é 2σ acima da média do rating tem TEA que não é explicada por (curva DI + prêmio prazo + prêmio crédito + sentiment) — ou o emissor está pagando mais do que deveria (oportunidade), ou tem informação privada negativa (bomba). A camada `opportunity.py` decide.

### 5.2 Detector 2 — Spread vs média por tipo

```
z = (spread_oferta − mean(spreads_mesmo_tipo))
    / std(spreads_mesmo_tipo)

flag se |z| ≥ 2
```

Tipos: CRI, CRA, Debênture, NC, LF, IPO, Follow-on, Emissão FII. Distribuição derivada do mesmo conector que alimenta o screener — sem ingestão nova.

### 5.3 Detector 3 — Prêmio sobre secundário no top decil (P2)

Só se sobrar tempo no D13.5. Distribuição já vem do conector ANBIMA secundário.

### Output

`AnomalyFlag(criterio, valor, z_score, magnitude, confianca)`. Magnitude é qualitativa (`moderada`/`forte`/`extrema`) derivada de `|z|`.

---

## 6. Camada de Composição (`opportunity.py` — D14.5)

Arquivo fino, ~50 linhas. Regra de composição:

```python
def é_oportunidade(scoring_result, anomaly_flags) -> bool:
    if not anomaly_flags:
        return False
    score_mediana_tipo = scoring_result.mediana_do_tipo
    score_oferta = scoring_result.score_total

    # Caminho 1: anomalia confirma qualidade
    if score_oferta >= score_mediana_tipo:
        return any(f.confianca != "baixa" for f in anomaly_flags)

    # Caminho 2: residual anômalo com explicação rastreável
    residual_flag = next((f for f in anomaly_flags if "residual" in f.criterio), None)
    if residual_flag and residual_flag.confianca != "baixa":
        # Oportunidade contrária: score baixo MAS residual sinaliza mispricing
        return True

    return False
```

Output: lista `Oportunidade(oferta_id, motivo, anomalias, confianca_agregada)`. Alimenta a seção "Anomalias detectadas" do `/relatorio`.

---

## 7. Notas e limitações

- **Colinearidade entre critérios.** Provável: tamanho ↔ score coordenador; gestora ↔ custos distribuição. Não rodamos PCA na v0 (variância amostral derrota qualquer decomposição com N<50). Pesos foram escolhidos manualmente reconhecendo isso — pares colineares somam menos do que se fossem ortogonais. **Plano v1:** correlação ex-post + ajuste por variância única.
- **Amostra pequena.** IPO/FO brasileiro tem poucas dezenas/ano. Z-scores e percentis carregam ruído. Mitigação: tag `confianca` no payload + anomalias `confianca: baixa` rotuladas "indicativa, não acionável".
- **Janela viva no R160.** Decisão D12 — não esticamos o conector para histórico amplo. Confiança ajustada por N preserva honestidade metodológica.
- **Sem ML supervisionado.** Anomaly detection é estatística clássica (z-score + thresholds), não modelo aprendido. Decisão consciente para preservar auditabilidade no prazo TAPI.
- **Taxa estimada não entra em z-score de spread.** O detector §5.2 só roda sobre ofertas com `taxa_estimada=False` (extração real do prospecto). Senão, o ruído da heurística por tipo contaminaria a distribuição e qualquer flag teria magnitude inflada. Em v0 o detector trabalha sobre subconjunto pequeno (~15-20 ofertas com prospecto extraído); quando atinge N≥20, sobe para `confianca: alta`.

---

## 9. Flag `taxa_estimada` no pipeline (D19 → D22h)

A flag binária no `Oferta` indica a origem da TEA — não é métrica em si, é metadado de proveniência. Ela rege duas decisões mecânicas:

### 9.1 No Raio-X (`app/raio-x/page.tsx`)

A confiança final do waterfall é calculada por `confiancaAgregada(drivers, taxa_estimada)`:

```
confiança_final = "baixa"                                    se taxa_estimada
confiança_final = min(confianca(driver_i))                   caso contrário
```

Quando `taxa_estimada=true`, o banner amarelo "Decomposição sobre taxa estimada" aparece declarando a degradação. Quando `false`, `VerFonte` ao lado da taxa cita o trecho exato do PDF (campo `taxa_trecho`) e linka pro `prospecto_url`.

### 9.2 No `opportunity.py` (camada 3)

Anomalias detectadas em ofertas com `taxa_estimada=true` são **automaticamente** marcadas `acionavel=False`:

```python
acionavel = (flag.confianca != "baixa") and (not oferta.taxa_estimada)
```

Isso evita falso-positivo do detector §5.1 (residual XAI anômalo): se a TEA de entrada já é estimada, qualquer "residual" é só ruído do estimador. O detector ainda registra o flag para visibilidade, mas a UI das oportunidades só promove os `acionavel=True`.

### 9.3 No `screener_tool` (copiloto)

Cada oferta listada para o LLM agora carrega `(✔ prospecto · pg N)` ou `(taxa estimada)` no render compacto. O prompt do tool instrui o copiloto a tratar "taxa estimada" como indicativa, não acionável, ao recomendar.

### 9.4 Migração esperada

Hoje (22/05): 0 ofertas com taxa do prospecto no DB local (batch precisa rodar — runbook em `tarefas_ate_28_05.md §2.5`). 100% das ofertas RF do CVM saem com `taxa_estimada=True`.

Após batch (com cota Groq disponível): ≥15 ofertas com `taxa_estimada=False` no Screener (critério §10 do plano D22-extracao). À medida que o pipeline diário roda, a fração cresce em direção a 100% (limitado pela cobertura SRE — hoje ~40% das ofertas em distribuição publicam prospecto formalmente; aviso ao mercado é só capa).

---

## 8. Conexão com a arquitetura

| Camada | Arquivo | Responsabilidade |
|--------|---------|------------------|
| 1. Scoring | `core/scoring.py` (D13) | Qualidade comparável — produz `score_total` + breakdown |
| 2. Detection | `core/anomaly.py` (D13.5) | Outliers estatísticos — produz `AnomalyFlag[]` |
| 3. Composição | `core/opportunity.py` (D14.5) | Combina 1+2 com regra explícita — produz `Oportunidade[]` |
| 4. Contexto IA | `ml/xai_explainer.py` (existente) | Decomposição do "por quê" — alimenta detector 1 da camada 2 |

Separação semântica é o que sustenta a narrativa do produto: **não é comparador, é motor auditável de detecção contextual de desvios de precificação**.
