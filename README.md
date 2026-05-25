# Agente Inteligente de Análise e Contextualização de Ofertas Primárias

> Solução analítica para o mercado de capitais brasileiro · [Antônio Augusto Tavares Ribeiro André](https://www.linkedin.com/in/antonio-andr%C3%A9/)

Sistema multi-camada que coleta, normaliza e contextualiza **ofertas primárias** — renda fixa privada (Debêntures, CRI, CRA, FIDC, NC, LF), renda variável (IPO, Follow-on, Re-IPO, BDR) e emissões primárias de FII — combinando fontes oficiais ao vivo (CVM, BCB, IBGE, ANBIMA), pipeline próprio de extração de prospecto via LLM, e um agente conversacional que responde perguntas em linguagem natural citando fonte, data e link.

---

## O que faz

Em uma frase: transforma dados públicos dispersos sobre ofertas primárias em insights acionáveis, sempre com **rastreabilidade do número** (botão "Ver fonte" em tudo que é exibido) e **honestidade institucional** (banner de erro quando uma fonte cai, em vez de fallback silencioso de mock).

### As 9 telas

1. **Dashboard Macro** — SELIC, IPCA, CDI, curva DI e eventos próximos (COPOM, IPCA, leilões Tesouro)
2. **Screener de RF** — ofertas primárias da CVM Resolução 160 com filtros por tipo, distribuidor, indexador, prazo
3. **Renda Variável** — IPOs, Follow-ons, Re-IPOs e BDRs em distribuição
4. **Raio-X RF (XAI)** — decomposição da taxa em camadas explicáveis (curva DI + prêmio crédito + prêmio prazo + sentiment + residual)
5. **Raio-X RV (XAI)** — decomposição da atratividade (faixa de preço, coordenador, setor, sentiment, tamanho)
6. **Emissões FII** — cotas de FII e FIAGRO em distribuição (Anexo C do R160 + Informe Mensal)
7. **Comparador head-to-head** — multi-tipo (RF/RV/FII) com 5-8 critérios cada, score ponderado e vencedor por critério
8. **Co-piloto conversacional** — agente LLM-driven (Groq + LangGraph ReAct) que decide quando chamar quais ferramentas
9. **Relatório PDF analítico** — resumo executivo + panorama macro + top ofertas + síntese textual

---

## Stack

- **Frontend**: Next.js 16 (App Router), React 19, TypeScript, Recharts
- **Backend**: Python 3.11+, FastAPI, Pydantic v2
- **Agente**: LangChain 1.x + LangGraph 1.x + Groq tool calling nativo
- **LLM**: Groq (`llama-3.1-8b-instant` para síntese; `llama-4-scout-17b-16e-instruct` para tool calling; `llama-3.3-70b-versatile` para extração estruturada)
- **Fontes oficiais**: CVM R160, CVM IPE, CVM Informe Mensal FII, BCB SGS, BCB Olinda, IBGE v3, COPOM, Tesouro, ANBIMA secundário, BRAPI, BrasilAPI/CNAE

Detalhes em [`docs/SOLUCAO_TECNICA.md`](docs/SOLUCAO_TECNICA.md).

---

## Pré-requisitos

- Python 3.11+ (validado em 3.14)
- Node.js 20+ e npm
- Groq API key (gratuita em https://console.groq.com/keys)

---

## Setup

```powershell
git clone <url-do-repo> case
cd case
npm run setup    # cria venv, instala Python + Node deps, copia .env templates
```

Edite `backend/.env` (template completo em `backend/.env.example`):

```bash
GROQ_API_KEY=gsk_...                                       # obter em https://console.groq.com/keys
GROQ_MODEL=llama-3.1-8b-instant                            # síntese (rápido)
GROQ_TOOL_MODEL=meta-llama/llama-4-scout-17b-16e-instruct  # tool calling do agente
GROQ_EXTRACTION_MODEL=llama-3.3-70b-versatile              # extração de prospecto (opcional)
BRAPI_TOKEN=                                               # opcional, sobe limite BRAPI (cotações)
DEMO_MODE=0                                                # 1 habilita fallback de mock opt-in
```

E `.env.local` (frontend):

```bash
NEXT_PUBLIC_API_URL=http://localhost:8000
```

Suba o ambiente:

```powershell
npm run dev      # backend (FastAPI :8000) + frontend (Next.js :3000) juntos
```

Abra http://localhost:3000.

---

## Comandos

| Comando | O que faz |
|---|---|
| `npm run setup` | Setup one-shot. Idempotente. |
| `npm run dev` | Sobe backend + frontend em paralelo |
| `npm run dev:frontend` | Só Next.js (:3000) |
| `npm run dev:backend` | Só FastAPI com reload (:8000) |
| `npm run test` | Roda os 433 testes pytest do backend |
| `npm run build` | Build de produção do Next.js |
| `npm run lint` | ESLint no frontend |

### Pipeline de prospecto (opcional)

Para extrair termos econômicos dos PDFs de prospecto da CVM (taxa real, lockup, faixa de preço, destinação):

```powershell
python -m scripts.baixar_prospectos --top 100 --tipo all
python -m scripts.extrair_batch --tipo all --modelo llama-3.3-70b-versatile --throttle 3
```

Outputs CSV vão para `backend/data/cobertura/` (gitignored — efêmeros, regeneráveis). PDFs ficam em `backend/data/pdfs/<sha>.pdf`. SQLite em `backend/data/case.db`.

---

## Documentação

- [`APRESENTACAO.md`](APRESENTACAO.md) — apresentação do projeto (arquitetura, exemplo de retorno, demo, encerramento)
- [`docs/SOLUCAO_TECNICA.md`](docs/SOLUCAO_TECNICA.md) — arquitetura técnica completa, camadas, fontes, modelagem, decisões, agente, limitações
- [`docs/ROADMAP.md`](docs/ROADMAP.md) — itens cortados conscientemente do v0, ordenados por impacto/esforço

API docs interativas em http://localhost:8000/docs (Swagger UI) depois de subir o backend.

---

## Autor

[Antônio Augusto Tavares Ribeiro André](https://www.linkedin.com/in/antonio-andr%C3%A9/)
