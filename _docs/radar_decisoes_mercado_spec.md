# 🎯 Agente Inteligente de Ofertas Primárias — Especificação de Interface

> **Parceiro:** Banco BTG Pactual · **Especificação oficial:** [`TAPI - BTG.pdf`](TAPI%20-%20BTG.pdf)
> **Plano técnico:** [`implementation_plan.md.resolved`](implementation_plan.md.resolved) · **Frontend Design:** [`frontend_design.md.resolved`](frontend_design.md.resolved)
> **Princípio Central**: "Agente que analisa, não dashboard que mostra"
> **Stack**: Next.js 16 (App Router) + React 19 + TypeScript + Recharts + CSS Variables (sem Tailwind, sem UI kit)
> **Viewport primário**: Desktop (1280px+) com responsividade nativa para tablet/mobile

### Escopo (alinhado ao TAPI: "ofertas primárias de ativos de renda fixa e renda variável")

| Bloco | Cobertura | Peso na demo |
|---|---|---|
| **Renda Variável (foco principal)** | IPOs, Follow-ons, Re-IPOs, listagem BDR (CVM Res. 160) + análise de **ações listadas** (B3) | 60% |
| **Fundos Imobiliários (FII)** | Ofertas primárias de cotas + secundário B3 (DY, P/VP, vacância, segmento, patrimônio) | 25% |
| **Renda Fixa privada** | Debêntures (incl. incentivadas Lei 12.431), CRI, CRA, CDB, LCI, LCA, LF | 15% (mantida, segregada) |

> **Decisão de produto (08/05/2026):** O parceiro indicou que renda fixa de crédito privado é tecnicamente mais complexa e demanda dados que não estão em fontes públicas (vide `parecer_assessor_senior.md`). Por isso o **foco principal vira renda variável + FIIs**, onde os dados públicos da B3/CVM/ANBIMA cobrem 90% do que o assessor precisa. Renda fixa permanece como módulo segregado (página própria, não misturada com RV).

> **Foco institucional**: BTG vs XP (principal); Itaú, Bradesco, Inter (benchmark).

### Os 7 diferenciais do agente, agora distribuídos por bloco

| # | Diferencial | Aplica em |
|---|---|---|
| 1 | **Lastro Decoder** (CRI/CRA) | Renda Fixa |
| 2 | **Primário ↔ Secundário** | RF (debêntures via ANBIMA) + RV (preço de IPO vs cotação pós-listagem via B3) |
| 3 | **Janela de Reserva Inteligente** | RF + RV + FII (todas as ofertas primárias têm janela) |
| 4 | **XAI Waterfall** | RF (decomposição de taxa) + RV (decomposição de score: P/L, DY, ROE, crescimento, sentiment) + FII (DY vs IFIX, P/VP, vacância, segmento, patrimônio) |
| 5 | **Co-piloto RAG (notícias)** | Todos — citações no Raio-X e no Co-piloto |
| 6 | **Macro Calendar Awareness** | Todos — alertas pré-COPOM, IPCA, leilão Tesouro |
| 7 | **Comparador Head-to-Head** | RF×RF (já existe), **ação×ação** (novo), **FII×FII** (novo) |

### Métricas de Explicabilidade (foco RV/FII)

Em todo Raio-X de RV ou FII, estas métricas aparecem como **âncoras de decisão** (sempre rotuladas com fonte e data de referência):

| Métrica | Definição | Aplicável a | Fonte canônica |
|---|---|---|---|
| **Tamanho** | Market Cap (ação) ou Patrimônio Líquido (FII) | Ação, FII | B3 (cotação × ações) / CVM Informe Mensal (FII) |
| **Rentabilidade** | Retorno total (preço + proventos reinvestidos) — janelas 30d, 12m, 24m, desde início | Ação, FII | B3 (preço D-1) + CVM (proventos) |
| **DY (Dividend Yield)** | Soma dos proventos pagos nos últimos 12m ÷ preço atual da cota/ação | Ação, FII | B3 (proventos) + cotação D-1 |
| **P/PV** (P/VP em FII) | Preço de mercado ÷ Valor Patrimonial por cota/ação | Ação, FII | B3 (preço) + CVM (PL/Nº cotas) |
| **Vacância** (FII apenas) | Área vaga ÷ Área total locável (física e financeira) | FII | CVM Informe Mensal (FII) |
| **Coordenador Líder + Sindicato** | Lead coordinator + demais coordenadores da oferta primária | RF + RV + FII | CVM Res. 160 (campo `Coordenadores`) |

Estas métricas aparecem **literalmente** nas barras do Waterfall XAI — não são decorativas. Cada uma tem tooltip explicando o cálculo e link "ver fonte" (datapoint + URL + data de coleta).

---

## 📐 Design System: "Precision Analytical"

### Paleta de Cores (Dark Mode)

```css
:root {
  /* Surfaces */
  --surface:                 #031427;
  --surface-dim:             #031427;
  --surface-bright:          #2a3a4f;
  --surface-container-lowest:#000f21;
  --surface-container-low:   #0b1c30;
  --surface-container:       #102034;
  --surface-container-high:  #1b2b3f;
  --surface-container-highest:#26364a;

  /* Text */
  --on-surface:              #d3e4fe;
  --on-surface-variant:      #c6c6cd;

  /* Primary */
  --primary:                 #bec6e0;
  --primary-container:       #0f172a;
  --on-primary:              #283044;

  /* Secondary (Electric Blue — cor de ação/interatividade) */
  --secondary:               #adc6ff;
  --secondary-container:     #0566d9;

  /* Tertiary (Emerald Green — métricas positivas) */
  --tertiary:                #4edea3;
  --tertiary-container:      #001c10;

  /* Error (Rose/Red — métricas negativas) */
  --error:                   #ffb4ab;
  --error-container:         #93000a;

  /* Outlines */
  --outline:                 #909097;
  --outline-variant:         #45464d;

  /* Semânticas de Negócio */
  --color-positive:          #10B981; /* Emerald 500 */
  --color-negative:          #EF4444; /* Rose 500 */
  --color-action:            #3B82F6; /* Electric Blue */
  --color-warning:           #F59E0B; /* Amber */
  --color-neutral-text:      #94A3B8; /* Slate 400 */
}
```

### Tipografia

| Token         | Família         | Tamanho | Peso | Line Height | Letter Spacing | Uso                                           |
|---------------|-----------------|---------|------|-------------|----------------|-----------------------------------------------|
| `h1`          | Inter           | 32px    | 700  | 1.2         | -0.02em        | Títulos de página                             |
| `h2`          | Inter           | 24px    | 600  | 1.3         | -0.01em        | Títulos de seção                              |
| `data-lg`     | Space Grotesk   | 20px    | 500  | 1.2         | 0.02em         | Valores numéricos destacados (taxas, scores)  |
| `body-main`   | Inter           | 16px    | 400  | 1.5         | 0em            | Texto corrido                                 |
| `body-sm`     | Inter           | 14px    | 400  | 1.4         | 0em            | Texto secundário                              |
| `label-caps`  | Space Grotesk   | 12px    | 600  | 1.0         | 0.05em         | Headers de tabela, metadata, categorias       |

### Elevação & Profundidade

- **Nível 0 (Background):** `#0F172A` — fundo infinito
- **Nível 1 (Cards):** `#1E293B` — áreas de conteúdo acionável
- **Nível 2 (Modals/Popovers):** `#334155` — elementos flutuantes
- **Bordas**: 1px com 10% white opacity em cards, sem drop-shadow
- **Tooltips**: Sombra ambient blue-tinted para elementos flutuantes

### Forma & Raio

- **Cards & Inputs**: 4px (`rounded-sm`)
- **Buttons & Chips**: 8px (`rounded-lg`)
- **Gráficos**: Interpolação linear/step (sem curvas suaves)

### Espaçamento (Base 4px)

```css
--spacing-unit:        4px;
--container-margin:    1rem;   /* 16px */
--gutter:              0.75rem; /* 12px */
--card-padding:        1rem;   /* 16px */
--stack-sm:            0.5rem;  /* 8px */
--stack-md:            1rem;   /* 16px */
```

---

## 📱 Navegação Global

### Bottom Navigation Bar (Mobile)

Uma barra fixa no rodapé com ícones de alto contraste e **sem labels de texto**:

| Ícone           | Destino                    | Descrição                   |
|-----------------|----------------------------|-----------------------------|
| 📊 Dashboard    | Dashboard Macro (Cockpit)  | Visão geral do mercado      |
| 🔍 Screener     | Screener de Mercado        | Comparador de ofertas       |
| 🧪 Raio-X       | Raio-X da Oferta (XAI)     | Análise profunda individual |
| 💬 Co-Piloto    | Chat Co-Piloto AI          | Assistente analítico        |

**Specs**:
- Background: `--surface-container-highest` com backdrop-blur
- Ícone ativo: `--secondary` (Electric Blue)
- Ícone inativo: `--on-surface-variant`
- Altura: 56px
- Safe area bottom em dispositivos com notch

---

## 📄 TELA 1: Dashboard Macro (Cockpit)

**Viewport**: 390 × 2924px (scrollável)  
**Propósito**: Fornecer visão panorâmica do cenário macroeconômico para tomada de decisão rápida

### Seção 1.1 — Header

```
[Logo/Nome do App]                    [Ícone Notificações] [Avatar]
```

- Background: `--surface`
- Sticky no topo durante scroll
- Ícone de notificações com badge numérico (quando aplicável)

### Seção 1.2 — Termômetro de Mercado (Insights IA)

**Descrição do LLM**: Bloco de texto com análise gerada por IA sobre o cenário atual.

```
┌──────────────────────────────────────┐
│ 🧠 TERMÔMETRO DE MERCADO • INSIGHTS IA │
│                                        │
│ "Semana de alta volatilidade, SELIC    │
│  retrai no curto mas expectativas de   │
│  médio prazo são expansionistas."      │
└──────────────────────────────────────┘
```

**Implementação**:
- Container: `--surface-container` com border-left de 3px `--secondary`
- Título: `label-caps` em uppercase
- Texto: `body-main` com `--on-surface`
- Ícone de IA animado (pulse sutil)

### Seção 1.3 — Trend Highlights (Categorias de Ativos)

Cards de tendência cobrindo os 3 blocos do produto. Layout: 3 cards de RV/FII em destaque + 3 de RF abaixo (segregados visualmente por divider).

#### RV — Card A: IPOs em Distribuição
```
┌─────────────────────┐
│ IPO / FOLLOW-ON     │
│ (em distribuição)   │
│                     │
│ [Sparkline ↗]       │
│ 7 ofertas    +3 7d  │
└─────────────────────┘
```

#### RV — Card B: FIIs (IFIX vs DY médio)
```
┌─────────────────────┐
│ FIIs (IFIX)         │
│                     │
│ [Sparkline ↗]       │
│ DY méd 9.4%  -12bps │
└─────────────────────┘
```

#### RV — Card C: Coordenadores Mais Ativos
```
┌─────────────────────┐
│ COORD. LÍDER (30d)  │
│                     │
│ 1. BTG Pactual (12) │
│ 2. XP Inv. (8)      │
│ 3. Itaú BBA (5)     │
└─────────────────────┘
```

> Divider horizontal segrega RV/FII (acima) de RF (abaixo).

#### RF — Card 1: Debêntures Incentivadas
```
┌─────────────────────┐
│ DEBÊNTURES INCENT.  │
│ (Lei 12.431)        │
│                     │
│ [Sparkline ↗]       │
│ IPCA+ 6.4%  +12 bps │
└─────────────────────┘
```

#### RF — Card 2: CRI / CRA
```
┌─────────────────────┐
│ CRI / CRA           │
│                     │
│ [Sparkline ↘]       │
│ IPCA+ 6.8%   -8 bps │
└─────────────────────┘
```

#### RF — Card 3: CDB Pós-Fixado
```
┌─────────────────────┐
│ CDB PÓS-FIXADO      │
│ (BTG · XP)          │
│ [Sparkline →]       │
│ 110% CDI   estável  │
└─────────────────────┘
```

#### RF — Card 4: LCI / LCA
```
┌─────────────────────┐
│ LCI / LCA           │
│                     │
│ [Sparkline ↗]       │
│ 95% CDI   +5 bps    │
└─────────────────────┘
```

**Implementação de cada card**:
- Background: `--surface-container-high`
- Header: `label-caps` em uppercase
- Sparkline: SVG minimalista, sem eixos visíveis, ~40px de altura
- Sparkline cor: `--tertiary` (verde) se positivo, `--error` (vermelho) se negativo
- Texto de status: `body-sm` com `--on-surface-variant`
- Layout: scroll horizontal em mobile, grid 4 colunas em desktop

### Seção 1.4 — Radar de Anomalias (Top 3 Fora da Curva)

Lista de 3 ofertas que **desviam significativamente** da média de mercado.

```
┌──────────────────────────────────────────┐
│ 🔴 RADAR DE ANOMALIAS • TOP 3 FORA DA CURVA │
├──────────────────────────────────────────┤
│ Eletrobras (BTG · XP)                    │
│ Debênture Incentivada IPCA+ · 7y         │
│ IPCA+ 6.20%                   data-lg    │
│ -45 bps abaixo do par          (🔴 pill) │
├──────────────────────────────────────────┤
│ Suzano (BTG)                             │
│ CRA · 5y                                 │
│ CDI + 1.8%                    data-lg    │
│ Anomalia de Liquidez           (🟡 pill)  │
├──────────────────────────────────────────┤
│ Multiplan (XP)                           │
│ CRI · 8y                                 │
│ IPCA+ 7.30%                   data-lg    │
│ Spread elevado vs setor        (🔴 pill)  │
└──────────────────────────────────────────┘
```

**Implementação**:
- Container: `--surface-container` com borda esquerda colorida pelo nível de risco
  - Verde: oportunidade
  - Amarelo: atenção
  - Vermelho: risco elevado
- Nome da instituição: `body-main` bold
- Produto: `body-sm` com `--on-surface-variant`
- Taxa/Valor: `data-lg` (Space Grotesk)
- Status Pill: Fundo com 10% opacidade da cor, texto 100% opacidade
  - Formato: `pill` com border-radius full (9999px)
  - Cores: verde/amarelo/vermelho sem backgrounds pesados

### Seção 1.5 — Curva de Juros Futuros (DI)

**Gráfico interativo** mostrando a curva de juros futuros do DI.

```
┌──────────────────────────────────────┐
│ CURVA DE JUROS FUTUROS (DI)          │
│ Análise Visual de Spread Dinâmico    │
│                                      │
│          ┌────────────────────┐      │
│          │    [Gráfico de     │      │
│          │    Linha/Step com  │      │
│          │    área preenchida]│      │
│          └────────────────────┘      │
│                                      │
│ ● Hoje  ● 30d atrás  ● 90d atrás   │
└──────────────────────────────────────┘
```

**Implementação**:
- Gráfico: Recharts ou Chart.js com interpolação `step` ou `linear`
- Eixo X: Prazos (DI1F, DI1G, DI1H, etc.)
- Eixo Y: Taxa (% a.a.)
- Múltiplas séries: Hoje, 30d, 90d com cores distintas
- Background: `--surface-container`
- Cor da linha principal: `--secondary`
- Linhas históricas: `--on-surface-variant` com opacidade
- Grid lines: `--outline-variant` com 15% opacidade
- Legenda: pills coloridos na parte inferior

---

## 📄 TELA 2: Screener de Mercado (Comparador de Ofertas)

**Viewport**: 390 × 3304px (scrollável)  
**Propósito**: Comparar ofertas de múltiplas instituições com filtros inteligentes e scoring

### Seção 2.1 — Header + Filtros

```
┌──────────────────────────────────────┐
│ SCREENER DE MERCADO           [🔍]   │
│                                      │
│ [Prazo Estimado ▼] [Produto ▼]       │
│ [Perfil de Risco ▼]                  │
└──────────────────────────────────────┘
```

**Implementação dos Filtros**:
- Chips/Dropdowns em linha horizontal com scroll
- Background dos filtros: mais escuro que o card (`--surface-container-low`)
- Borda: 1px `--outline-variant`
- Focus state: 1px glow `--secondary`
- Label: `label-caps`
- Filtros disponíveis:
  - **Prazo Estimado**: Curto / Médio / Longo prazo
  - **Produto**: CDB, LCI, LCA, CRI, CRA, etc.
  - **Perfil de Risco**: Conservador / Moderado / Arrojado

### Seção 2.2 — Tabela Principal de Ofertas

Tabela com dados relativos mostrando spread vs média do mercado.

```
┌─────────────────────────────────────────────────┐
│ Instituição    │ Produto        │ Taxa    │ Δ   │
├─────────────────────────────────────────────────┤
│ Banco Safra    │ CDB Pós-Fixado │ 14.2%   │ ↑   │
│ BTG Pactual    │ LCI IPCA+      │  6.45%  │ ↔   │
│ Banco Master   │ CDB Pré 2029   │ 15.8%   │ ↑↑  │
│ Itaú Unibanco  │ LCA Isenta     │ 11.1%   │ ↔   │
├─────────────────────────────────────────────────┤
│ Mostrando 4 de 128 ofertas ativas               │
└─────────────────────────────────────────────────┘
```

**Implementação**:
- Container: card `--surface-container-high`
- Header da tabela: `label-caps` uppercase
- Linhas: alternando `--surface-container` e `--surface-container-high`
- Taxas: `data-lg` (Space Grotesk) para destaque numérico
- Delta indicator: Seta com cor semântica (verde=oportunidade, vermelho=risco)
- Paginação: "Mostrando X de Y ofertas ativas" com botão "Carregar mais"
- Cada linha é clicável → navega para **Raio-X da Oferta**
- Score de Oportunidade por oferta (indicador visual)

### Seção 2.3 — Card de Destaque: Melhor Risco-Retorno

```
┌──────────────────────────────────────┐
│ ⭐ MELHOR RISCO-RETORNO              │
│                                      │
│ Banco ABC Brasil                     │
│ CDB IPCA + 6.2% | Rating AA         │
│                                      │
│ [Ver Raio-X →]                       │
└──────────────────────────────────────┘
```

**Implementação**:
- Border-left: 3px `--tertiary` (verde)
- Background: `--surface-container`
- CTA button: ghost com `--secondary` text

### Seção 2.4 — KPI Flutuante: Média CDI Semana

```
┌───────────────────┐
│ MÉDIA CDI SEMANA  │
│ 11.15%    ↑ 0.05% │
│ vs. anterior       │
└───────────────────┘
```

**Implementação**:
- Card compacto com `data-lg` para o valor
- Delta com cor condicional
- Sparkline opcional ao lado

### Seção 2.5 — Alerta de Taxa

```
┌──────────────────────────────────────┐
│ ⚡ ALERTA DE TAXA                     │
│ Novos CDBs acima de 15% a.a.        │
│ detectados hoje.                      │
│                              [Ver →] │
└──────────────────────────────────────┘
```

**Implementação**:
- Background: `--error-container` com 10% opacidade
- Ícone: raio/alerta animado
- Texto: `body-sm`
- CTA: text-button `--secondary`

---

## 📄 TELA 3: Raio-X da Oferta (Análise XAI)

**Viewport**: 390 × 2200px (scrollável)  
**Propósito**: Análise profunda de uma oferta específica com Explainable AI (XAI), mostrando os drivers da taxa

### Seção 3.1 — Header da Oferta

```
┌──────────────────────────────────────┐
│ ← Voltar                            │
│                                      │
│ [Logo Instituição]                   │
│ Nome da Instituição                  │
│ Produto • Prazo                      │
│                                      │
│ 13% a.a.                   data-lg  │
│ 🟢 QUENTE                   pill     │
└──────────────────────────────────────┘
```

**Implementação**:
- Botão Voltar: ícone `←` sem fundo
- Logo: 48px circular
- Taxa principal: `data-lg` (Space Grotesk, grande)
- Veredito Pill:
  - **QUENTE** (oportunidade): Fundo `--tertiary` 10%, texto `--tertiary`
  - **MORNA**: Fundo `--color-warning` 10%, texto `--color-warning`
  - **FRIA** (risco): Fundo `--error` 10%, texto `--error`

### Seção 3.2 — Sintética do LLM

Bloco de texto analítico gerado por IA:

```
┌──────────────────────────────────────┐
│ 🧠 SINTÉTICA XAI                     │
│                                      │
│ "Análise XAI detectou que a proposta │
│  atual de 13% a.a. reflete uma      │
│  precificação defensiva. O principal │
│  driver de elevação é o Risco Prazo, │
│  compensado parcialmente por         │
│  subsídios institucionais vigentes.  │
│  A recomendação é de alta            │
│  probabilidade de fechamento         │
│  imediato antes da recalibragem de   │
│  mercado prevista para a próxima     │
│  semana."                            │
└──────────────────────────────────────┘
```

**Implementação**:
- Container: `--surface-container` com border-left `--secondary` 3px
- Header: `label-caps` com ícone de IA
- Texto: `body-main` com `--on-surface`
- Highlight de termos-chave: Bold com `--secondary`
- Animação de "digitação" opcional no primeiro carregamento

### Seção 3.3 — Composição da Taxa (Gráfico Waterfall XAI)

Gráfico de cascata (waterfall) mostrando a **decomposição** dos fatores que compõem a taxa.

```
┌──────────────────────────────────────┐
│ COMPOSIÇÃO DA TAXA (XAI)             │
│                                      │
│  Taxa Base SELIC ████████ 10.5%      │
│  + Risco Prazo   ████     +1.5%      │
│  + Spread Inst.  ███      +1.2%      │
│  - Subsídio      ██       -0.2%      │
│  ─────────────────────────           │
│  = Taxa Final    █████████ 13.0%     │
│                                      │
│  Cada barra é colorida:             │
│  • Adição: vermelho/laranja          │
│  • Subtração: verde                  │
│  • Total: azul elétrico              │
└──────────────────────────────────────┘
```

**Implementação**:
- Gráfico Waterfall horizontal ou vertical
- Cada segmento aparece como barra empilhada
- Cores:
  - Componentes positivos (que elevam a taxa): Gradiente de `--error` / laranja
  - Componentes negativos (que reduzem): `--tertiary` (verde)
  - Total final: `--secondary` (azul)
- Labels: `data-lg` para valores, `body-sm` para nomes dos fatores
- Tooltip ao tocar: "Risco Prazo: +1.5% — Devido ao prazo acima de 3 anos"
- Animação de entrada: barras crescem da esquerda em sequência

### Seção 3.4 — Histórico de 12 Meses

Gráfico de linha temporal da taxa do produto ao longo dos últimos 12 meses.

```
┌──────────────────────────────────────┐
│ HISTÓRICO 12M                        │
│                                      │
│     ╭─╮                              │
│    ╭╯ ╰──╮    ╭─╮                    │
│ ───╯      ╰──╯  ╰───                │
│                                      │
│ Mai Jun Jul Ago Set Out Nov Dez ...   │
│                                      │
│ Validade da proposta: 24h conforme   │
│ análise de risco institucional.      │
└──────────────────────────────────────┘
```

**Implementação**:
- Gráfico de área ou linha com interpolação `step`/`linear`
- Linha principal: `--secondary`
- Área: gradiente de `--secondary` → transparente
- Pontos marcadores opcionais nos nós
- Eixo X: Meses (3-letter abbr)
- Eixo Y: Taxa (%)
- Highlight do ponto atual (timestamp com pulse)
- Aviso de validade: `body-sm` em `--on-surface-variant`
- Anotação de "ponto ótimo" se aplicável

### Seção 3.5 — Ações

```
┌──────────────────────────────────────┐
│ [████ FECHAR PROPOSTA ████]  primary │
│ [    Comparar no Screener   ] ghost  │
│ [    Perguntar ao Co-Piloto ] ghost  │
└──────────────────────────────────────┘
```

**Implementação**:
- Botão primário: `--secondary` sólido, branco texto, full-width
- Botões ghost: borda `--outline-variant`, texto `--secondary`
- Espaçamento: `--stack-md` entre botões

---

## 📄 TELA 4: Chat Co-Piloto AI

**Viewport**: 390 × 1930px  
**Propósito**: Assistente analítico contextual que responde com dados, tabelas e gráficos inline

### Seção 4.1 — Header do Chat

```
┌──────────────────────────────────────┐
│ ← Voltar    CO-PILOTO AI    [⚙️]     │
│                                      │
│ Contexto: Screener de Mercado        │
└──────────────────────────────────────┘
```

**Implementação**:
- Background: `--surface-container`
- Indicador de contexto: pill com `--secondary-container` bg
- Sticky header

### Seção 4.2 — Área de Mensagens

#### Mensagem do Usuário

```
┌──────────────────────────────────────┐
│                     ┌──────────────┐ │
│                     │ Como as taxas│ │
│                     │ do Itaú se   │ │
│                     │ comparam com │ │
│                     │ Bradesco e   │ │
│                     │ Santander    │ │
│                     │ hoje?        │ │
│                     └──────────────┘ │
└──────────────────────────────────────┘
```

**Implementação**:
- Alinhado à direita
- Background: `--secondary-container`
- Texto: `body-main` com `--on-secondary-container`
- Border-radius: 12px com corner inferior-direito 4px
- Max-width: 80%

#### Resposta do Co-Piloto

```
┌──────────────────────────────────────┐
│ 🤖                                   │
│ ┌──────────────────────────────────┐ │
│ │ Com base nos dados de mercado em │ │
│ │ tempo real, as taxas do Itaú     │ │
│ │ (ITUB4) apresentaram uma         │ │
│ │ volatilidade superior nas        │ │
│ │ últimas 24h em comparação aos    │ │
│ │ pares do setor privado.          │ │
│ │                                  │ │
│ │ ┌──────────────────────────────┐ │ │
│ │ │ [TABELA COMPARATIVA INLINE] │ │ │
│ │ │ Instituição │ Taxa │ Δ 24h  │ │ │
│ │ │ Itaú        │ 12.8 │ +0.3%  │ │ │
│ │ │ Bradesco    │ 12.1 │ -0.1%  │ │ │
│ │ │ Santander   │ 12.4 │ +0.1%  │ │ │
│ │ └──────────────────────────────┘ │ │
│ │                                  │ │
│ │ O aumento no Itaú é impulsio-   │ │
│ │ nado pela nova política de       │ │
│ │ liquidez anunciada esta manhã.   │ │
│ └──────────────────────────────────┘ │
└──────────────────────────────────────┘
```

**Implementação**:
- Alinhado à esquerda
- Background: `--surface-container-high`
- Texto: `body-main` com `--on-surface`
- Avatar da IA: 32px circular com gradiente `--secondary` → `--tertiary`
- Border-radius: 12px com corner inferior-esquerdo 4px
- **Tabelas inline**: renderizadas dentro da bolha como mini-tabelas
  - Header: `label-caps`
  - Dados: `body-sm` com `data-lg` para valores numéricos
  - Background da tabela: `--surface-container`
- **Gráficos inline**: mini-charts SVG renderizados dentro da bolha
- Animação de "typing indicator" (3 dots pulsantes) antes da resposta

### Seção 4.3 — Sugestões de Perguntas

```
┌──────────────────────────────────────┐
│ [Qual o melhor CDB hoje?]            │
│ [Comparar LCI vs LCA]               │
│ [Explicar anomalia Banco Alpha]      │
└──────────────────────────────────────┘
```

**Implementação**:
- Chips horizontais com scroll
- Background: `--surface-container`
- Borda: 1px `--outline-variant`
- Texto: `body-sm` com `--secondary`
- Ao tocar: envia como mensagem automaticamente

### Seção 4.4 — Input de Mensagem

```
┌──────────────────────────────────────┐
│ [Pergunte algo sobre o mercado...   ]│
│                              [Send ▶]│
└──────────────────────────────────────┘
```

**Implementação**:
- Background do input: `--surface-container-low`
- Borda: 1px `--outline-variant`, glow `--secondary` no focus
- Botão enviar: `--secondary` circular
- Sticky no bottom (acima da nav bar)
- Suporte a texto multiline com auto-resize

---

## 📄 TELA 5: Renda Variável (`/renda-variavel`)

**Propósito**: vitrine de **ofertas primárias de ações** (IPO, Follow-on, Re-IPO, BDR) em distribuição/análise + análise de **ações já listadas** com as métricas-âncora (P/L, DY, ROE, P/VP, Market Cap).

### Seção 5.1 — Header
- Título "Renda Variável"
- Subtítulo: "IPOs, Follow-ons, BDRs · Estrutura: CVM Res. 160 · Cotação: B3 boletim D-1"
- Pill de fonte (CVM REAL / MOCK)

### Seção 5.2 — KPIs (3 cards)
- **Ofertas Listadas** (qtd filtrada)
- **Em Distribuição** (subset com `status='Em distribuição'`)
- **Volume Ofertado** (R$ somado)

### Seção 5.3 — Filtros (3 colunas)
- **Tipo**: IPO, Follow-on, Re-IPO, Listagem BDR
- **Status**: Em análise (Bookbuilding), Em distribuição, Encerrada
- **Busca por emissor / ticker**

### Seção 5.4 — Tabela de Ofertas
Colunas: Emissor (+ setor) · Ticker · Tipo · Faixa de Preço (+ definido em bookbuilding) · Cotação Atual (com Δ24h, da B3) · Volume D-1 · **Coordenador Líder** · Status.

> **Coordenador líder** ganha coluna própria — campo crítico para o assessor.

### Seção 5.5 — Click na linha
Navega para `/raio-x/[id]?tipo=acao` com painel especializado em ação (ver `frontend_design.md.resolved`).

---

## 📄 TELA 6: FIIs (`/fiis`)

**Propósito**: módulo dedicado a Fundos de Investimento Imobiliário — universo de DY, P/VP, vacância e segmentação que mesa de RV imobiliária usa.

### Seção 6.1 — Header
- Título "Fundos Imobiliários"
- Subtítulo: "Cotações: B3 D-1 · Indicadores fundamentais: CVM Informe Mensal/Trimestral · Índice de referência: IFIX (ANBIMA/B3)"

### Seção 6.2 — KPIs (4 cards)
- **FIIs Listados** (qtd na lista filtrada)
- **DY médio (12m)** com Δ vs IFIX
- **P/VP médio** (alerta visual se > 1.05 ou < 0.85)
- **Vacância média** (apenas para "Tijolo")

### Seção 6.3 — Filtros (4 colunas)
- **Segmento**: Lajes Corporativas / Logística / Shoppings / Recebíveis (Papel) / Híbrido / Fundo de Fundos
- **DY mín. (12m)**: slider
- **P/VP**: faixa (ex: 0.80 – 1.10)
- **Busca por ticker / nome**

### Seção 6.4 — Tabela de FIIs
| Coluna | Descrição |
|---|---|
| Ticker | Código de negociação (XPLG11, HGLG11...) |
| Nome | Razão social do fundo |
| Segmento | Pill colorida por categoria |
| **Tamanho (PL)** | Patrimônio líquido em R$ bi/mi |
| Cotação D-1 | Preço de fechamento + Δ24h |
| **DY 12m** | % com mini-sparkline + Δ vs IFIX |
| **P/VP** | Decimal com cor semântica (verde < 1, vermelho > 1.10) |
| Vacância | % (vazio para "Papel" e "FoF") |
| Rentabilidade 12m | % com cor semântica vs IFIX |

### Seção 6.5 — Click na linha
Navega para `/raio-x/[id]?tipo=fii` com Waterfall específico de FII (DY vs IFIX, P/VP, vacância, segmento, patrimônio).

---

## 📄 TELA 7: Comparador Head-to-Head (`/compare`)

**Propósito**: comparação 2-a-2 com 8 critérios ponderados, vencedor por critério, score 0-100 e recomendações por perfil. Ver detalhamento em `frontend_design.md.resolved`.

**Pré-condição**: query `?a=ID&b=ID&tipo=rf|acao|fii`. Sem isso, mostra erro orientativo + botão pro Screener apropriado.

**Variantes do comparador (cada uma com seu peso de critérios):**

| Variante | Critérios e pesos resumidos |
|---|---|
| **RF×RF** | TEA 30% · Score 20% · Rating 15% · Lastro 10% · Prêmio Prim/Sec 10% · Janela 5% · Ticket 5% · Incentivo Fiscal 5% |
| **Ação×Ação** | DY 12m 20% · P/L vs setor 20% · ROE 15% · Crescimento receita 3y 15% · Sentiment notícias 10% · Market Cap (liquidez) 10% · P/VP 5% · Volatilidade 12m 5% |
| **FII×FII** | DY 12m vs IFIX 30% · P/VP 20% · Vacância (tijolo) 15% · Tamanho PL 15% · Rentabilidade 12m 10% · Segmento (defensivo×cíclico) 5% · Liquidez D-1 5% |

Empates dividem peso 50/50. Score normalizado 0-100. Vencedor geral: diff ≥ 5 pts; senão empate.

---

## 🧩 Componentes Reutilizáveis

### 1. Decision Card (Card Orientado à Decisão)

```
┌────────────────────────────────────┐
│ ▏ CATEGORIA (label-caps)           │
│ ▏                                  │
│ ▏ Valor Principal          data-lg │
│ ▏ [Sparkline mini] ── contexto     │
└────────────────────────────────────┘
```

- Border-left de 3px: cor semântica (verde=oportunidade, vermelho=risco)
- Header: `label-caps`
- Valor: `data-lg` (Space Grotesk)
- Sparkline: SVG ~24px de altura, sem eixos
- Background: `--surface-container-high`

### 2. Status Pill

```
[Texto Status]
```

- Border-radius: `full` (9999px)
- Background: 10% opacidade da cor semântica
- Texto: 100% opacidade, `label-caps`
- Variantes:
  - **Positivo**: texto verde em fundo verde-10%
  - **Negativo**: texto vermelho em fundo vermelho-10%
  - **Alerta**: texto amarelo em fundo amarelo-10%
  - **Neutro**: texto cinza em fundo cinza-10%

### 3. Sparkline

Mini-gráfico SVG inline:
- Sem eixos, sem labels
- Serve como "assinatura de tendência"
- Stroke: 2px com cor semântica
- Altura: 24-40px
- Responsivo à largura do container

### 4. Data Table Row

```
│ [Ícone/Logo] Título │ Subtítulo │ Valor │ [Pill] │
```

- Alternância de background entre linhas
- Valor numérico em `data-lg`
- Pill de status à direita
- Toda a linha é clicável (hover state com `--surface-bright`)

### 5. AI Insight Block

```
┌─────────────────────────────────────┐
│ 🧠 [HEADER]                         │
│ ▏ [Texto analítico gerado por IA]   │
│ ▏ com key terms em destaque bold.    │
└─────────────────────────────────────┘
```

- Border-left: 3px `--secondary`
- Ícone de IA: pulsante
- Key terms: bold com `--secondary`

---

## 🔄 Fluxos de Navegação

**Sidebar (páginas planas, sem hierarquia):**
- `/` Dashboard Macro
- `/renda-variavel` Renda Variável (foco principal)
- `/fiis` Fundos Imobiliários
- `/screener` Screener Renda Fixa (segregado)
- `/raio-x/[id]` Raio-X (XAI) — adapta ao tipo da oferta (rf/acao/fii)
- `/compare` Comparador Head-to-Head
- `/copiloto` Chat Co-Piloto
- `/relatorio` Relatório analítico exportável

```mermaid
graph TD
    A[Dashboard Macro] --> RV[/renda-variavel]
    A --> FII[/fiis]
    A --> RF[/screener RF]
    A --> CP[Co-Piloto]
    RV --> RX[Raio-X]
    FII --> RX
    RF --> RX
    RX --> CMP[Comparador]
    RV --> CMP
    FII --> CMP
    RF --> CMP
    CMP --> RX
    RX --> CP
    CP --> RV
    CP --> FII
    CP --> RF
    A --> REL[Relatório]
    RX --> REL
```

### Fluxos Principais:
1. **Discover RV → Decide**: Dashboard → Renda Variável → Raio-X (Ação) → Comparar com par → Relatório
2. **Discover FII → Decide**: Dashboard → FIIs → Raio-X (FII) → Comparar com par → Relatório
3. **Investigar RF**: Dashboard → Screener RF → Raio-X (RF) → Comparador
4. **Ask → Act**: Co-Piloto → resposta com tabela inline → click → Raio-X correspondente
5. **Compare paralelo**: Screener (multi-select) → Comparador → Recomendação por perfil

---

## 📊 Dados Mock / Estrutura de Dados

### Oferta Primária (schema canônico)

```json
{
  "id": "offer_001",
  "emissor": "Eletrobras S.A.",
  "logo_url": "/assets/logos/eletrobras.svg",
  "tipo": "Debênture Incentivada",
  "indexador": "IPCA+",
  "taxa": 6.20,
  "prazo_meses": 84,
  "rating": "AA-",
  "distribuidor": ["BTG", "XP"],
  "valor_minimo": 1000,

  "janela_inicio": "2026-05-02",
  "janela_fim": "2026-05-09",
  "urgency_score": 87,
  "score_oportunidade": 92,
  "veredito": "Quente",

  "delta_24h_bps": +12,
  "delta_7d_bps": +18,

  "lastro": null,

  "xai_drivers": [
    { "fator": "Curva DI Base (vértice 7y)", "impacto": 5.20, "tipo": "base" },
    { "fator": "Spread de Crédito", "impacto": 0.80, "tipo": "adicao" },
    { "fator": "Prêmio de Prazo", "impacto": 1.00, "tipo": "adicao" },
    { "fator": "Setor (Energia)", "impacto": 0.20, "tipo": "adicao" },
    { "fator": "Subsídio Lei 12.431 (isenção IR)", "impacto": -1.00, "tipo": "subtracao" }
  ],

  "taxa_secundario": 5.80,
  "premio_bps": +40,

  "historico_12m": [
    { "mes": "Jun/25", "taxa": 5.95 },
    { "mes": "Jul/25", "taxa": 6.05 },
    { "mes": "Ago/25", "taxa": 6.10 }
  ],

  "anomalia": true,
  "anomalia_tipo": "abaixo_par"
}
```

> **Notas sobre o schema:**
> - `lastro` é `null` para Debênture/CDB/LCI/LCA/LF; preenchido apenas para CRI e CRA (Diferencial 1).
> - `urgency_score` (0–100) combina dias até `janela_fim` + `score_oportunidade` (Diferencial 3).
> - `taxa_secundario` e `premio_bps` vêm da comparação com B3/CETIP (Diferencial 2).
> - `xai_drivers` é a saída do SHAP sobre `opportunity_scorer` (Diferencial 4).

### Lastro (apenas CRI/CRA — Diferencial 1)

```json
{
  "devedor_principal": "Suzano S.A.",
  "concentracao_pct": 100,
  "setor": "Papel & Celulose",
  "rating_lastro": "BB+",
  "quality_score": 82,
  "explicacao": "Devedor único investment grade, setor exportador defensivo."
}
```

### Cenário Macro

```json
{
  "termometro": {
    "resumo_ia": "Semana de alta volatilidade...",
    "sentimento": "cautela_otimista",
    "selic_atual": 10.5,
    "selic_projecao_12m": 11.0
  },
  "trends": [
    {
      "categoria": "Debêntures Incentivadas",
      "variacao_7d_bps": +12,
      "direcao": "alta",
      "sparkline_data": [6.30, 6.32, 6.35, 6.38, 6.42]
    },
    {
      "categoria": "CRI / CRA",
      "variacao_7d_bps": -8,
      "direcao": "baixa",
      "sparkline_data": [6.90, 6.85, 6.82, 6.80, 6.82]
    }
  ],
  "anomalias": [
    {
      "instituicao": "Eletrobras",
      "distribuidor": ["BTG", "XP"],
      "produto": "Debênture Incentivada · 7y",
      "taxa": "IPCA+ 6.20%",
      "desvio_bps": -45,
      "tipo_anomalia": "abaixo_par"
    }
  ],
  "curva_di": {
    "hoje": [
      { "prazo": "DI1F26", "taxa": 10.2 },
      { "prazo": "DI1G26", "taxa": 10.5 }
    ],
    "30d_atras": [...],
    "90d_atras": [...]
  }
}
```

---

## ⚡ Especificações de Interação & Animação

### Micro-Animações

| Elemento              | Animação                        | Duração   | Easing           |
|-----------------------|---------------------------------|-----------|------------------|
| Cards ao entrar       | fadeInUp                        | 300ms     | ease-out         |
| Sparklines            | draw-line (stroke-dashoffset)   | 800ms     | ease-in-out      |
| Waterfall bars        | grow-width sequencial           | 200ms/bar | ease-out         |
| Status pills          | fadeIn + scale                  | 200ms     | ease-out         |
| Chat typing indicator | 3 dots pulse                    | loop      | ease-in-out      |
| Números (data-lg)     | countUp animation               | 600ms     | ease-out         |
| Tab switching         | crossfade                       | 200ms     | ease-in-out      |
| Pull to refresh       | bounce + spinner                | —         | spring           |

### Gestos (Mobile)

- **Swipe horizontal**: Navegar entre Trend Highlight cards
- **Tap na tabela**: Navegar para Raio-X da Oferta
- **Pull-to-refresh**: Atualizar dados no Dashboard
- **Long-press em valor**: Copiar taxa para clipboard

---

## 🌐 Fontes de Dados (decisão 08/05/2026)

### Trio principal (núcleo da demo)

| Fonte | Cobertura | Endpoint |
|---|---|---|
| **CVM** | Estrutura de toda oferta primária (RF + RV + FII): emissor, coordenador líder + sindicato, datas, valor, flags (incentivada/sustentável). Fato Relevante (IPE) para RAG. Informe Mensal/Trimestral de FII (PL, vacância, DY base). | `dados.cvm.gov.br` |
| **ANBIMA** | Debêntures incentivadas, secundário RF (TXT diário), índices de FII (IFIX), curvas. | `data.anbima.com.br` (público) |
| **B3** | Cotações D-1 (boletim diário oficial — ações + FIIs + BDRs), proventos, eventos corporativos. | `arquivos.b3.com.br/api/download/...` |

### Apoio

| Fonte | Uso |
|---|---|
| **BCB SGS** (oficial) | Macro: SELIC, IPCA acumulado 12m (séries 4427/4428), CDI. Para Termômetro, curva DI e Macro Calendar. |
| **Tesouro Transparente** (oficial) | **Não como "oferta"** — só como **benchmark de curva** (NTN-B 2030 ao lado de debênture incentivada IPCA+ 2030 para cálculo de spread de crédito). |
| **CVM IPE + RSS curado** (G1, InfoMoney, Brazil Journal) | Notícias para RAG do Co-piloto. IPE é fonte primária; RSS é jornalístico. |

### Removidas

- ~~**BRAPI**~~ — comunidade, não-institucional. Substituído por B3 boletim D-1 (oficial).
- ~~**Yahoo Finance**~~ — endpoint não-suportado, instabilidade em demo. Já marcado para sair pelo `parecer_assessor_senior.md`.

> **Padrão de mesa:** todo número exibido tem botão "ver fonte" mostrando URL primária + data de coleta + data de referência do dado.

---

## 🏗️ Checklist de Implementação

### Fase 1 — Fundação
- [x] Setup projeto (Next.js 16 / React 19)
- [x] Configurar CSS Design Tokens (variáveis)
- [x] Importar fontes: Inter + Space Grotesk
- [x] Sidebar com páginas planas (sem hierarquia RF/RV)
- [x] Layout base desktop + responsividade tablet/mobile

### Fase 2 — Componentes Base
- [x] `<DecisionCard />` — Card com border-left, sparkline, valor
- [x] `<StatusPill />` — Pill de status com variantes de cor
- [x] `<Sparkline />` — SVG mini-chart
- [x] `<DataTable />` — Tabela com rows alternados e sort
- [x] `<AIInsightBlock />` — Bloco de insight com IA
- [x] `<WaterfallChart />` — Gráfico de cascata XAI
- [x] `<LineChart />` — Gráfico de área/linha temporal

### Fase 3 — Telas RV/FII (foco principal)
- [ ] `/renda-variavel` (em construção: tabela + filtros prontos; falta integrar B3 D-1)
  - [x] KPIs (ofertas, em distribuição, volume)
  - [x] Filtros (tipo, status, busca)
  - [x] Tabela com coordenador líder
  - [ ] Integração B3 D-1 (substituir BRAPI)
- [ ] `/fiis` (a criar)
  - [ ] KPIs (qtd, DY médio vs IFIX, P/VP médio, vacância)
  - [ ] Filtros (segmento, DY mín, P/VP, busca)
  - [ ] Tabela com Tamanho/PL, DY 12m, P/VP, vacância
- [ ] Raio-X `?tipo=acao` (a criar)
  - [ ] Header com Market Cap + ticker
  - [ ] Waterfall: P/L vs setor, DY, ROE, crescimento, sentiment
  - [ ] Histórico 12m de preço
  - [ ] Notícias do emissor (RAG)
- [ ] Raio-X `?tipo=fii` (a criar)
  - [ ] Header com PL + segmento
  - [ ] Waterfall: DY vs IFIX, P/VP, vacância, segmento, patrimônio
  - [ ] Histórico 12m de cota + DY
  - [ ] Notícias + Fato Relevante (IPE)

### Fase 4 — Telas RF (mantida segregada)
- [x] Dashboard Macro (Termômetro, Trends, Anomalias, Curva DI, Macro Calendar)
- [x] Screener RF (filtros, tabela relativa, urgency badge)
- [x] Raio-X RF (header, sintética, waterfall, lastro, primário↔secundário, janela, notícias, histórico, veredito)

### Fase 5 — Comparador & Co-piloto
- [x] Comparador RF×RF (8 critérios, recomendações por perfil)
- [ ] Comparador Ação×Ação (estender com critérios de RV)
- [ ] Comparador FII×FII (estender com critérios de FII)
- [x] Co-piloto com SSE
- [ ] Co-piloto com tools de RV/FII (equity_analyzer, fii_analyzer)

### Fase 6 — Polish & Compliance
- [ ] Disclaimer regulatório fixo (CVM Res. 19/20)
- [ ] Botão "ver fonte" em todo número exibido
- [ ] Micro-animações (fadeIn, countUp, draw-line)
- [ ] Loading / empty / error states
- [ ] Acessibilidade (contraste, focus states, aria-labels)
