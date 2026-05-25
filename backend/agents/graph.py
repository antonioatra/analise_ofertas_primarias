"""Agente conversacional LLM-driven (ReAct via Groq tool calling).

## Mudança arquitetural — 25/05/2026

Substituiu o router por keyword + nós específicos (D2-D3) por um loop
**ReAct LLM-driven**: o LLM Groq olha a pergunta + a lista de tools
disponíveis e ele mesmo decide se responde direto (perguntas conceituais)
ou chama uma/várias tools (perguntas que exigem dado externo).

### Por quê

O router antigo forçava cada pergunta em 5 buckets fixos
(compare/rv/screener/macro/general). Qualquer pergunta fora caía em
"general" → "não classifiquei". Composições do tipo "qual debênture do
BTG está atraente considerando o próximo COPOM?" só pegavam uma tool.

### Política

- **LLM faz orquestração** (decide quais tools chamar) — Groq SDK é
  OpenAI-compatible, suporta `tools=[...]` nativo.
- **Tools são a fonte de verdade**: dados quantitativos vêm do
  `core/` sobre CVM/BCB/IBGE reais. O LLM nunca inventa número.
- **Sem mock silencioso**: `LLMUnavailable` propaga; em modo demo o
  caller cai em `gerar_template_demo` (heurística sem LLM).
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any

from backend.agents.tools.compare_tool import compare_tool
from backend.agents.tools.macro_tool import macro_tool
from backend.agents.tools.rv_tool import rv_args_from_query, rv_tool
from backend.agents.tools.screener_tool import screener_args_from_query, screener_tool
from backend.ml.llm_client import LLMUnavailable, get_client_and_model

logger = logging.getLogger(__name__)


# ============================================================
# Registro de tools disponíveis para o LLM
# ============================================================

TOOLS = [screener_tool, compare_tool, rv_tool, macro_tool]
TOOLS_BY_NAME = {t.name: t for t in TOOLS}


def _tool_to_groq_schema(t: Any) -> dict:
    """Converte um BaseTool LangChain em schema OpenAI-tools format.

    Groq SDK aceita o mesmo formato da OpenAI:
        {"type": "function",
         "function": {"name": ..., "description": ..., "parameters": <json-schema>}}

    LangChain @tool já gera args_schema (pydantic) automaticamente das
    type hints. `model_json_schema()` devolve o JSON Schema esperado.
    """
    if t.args_schema is not None:
        params = t.args_schema.model_json_schema()
    else:
        params = {"type": "object", "properties": {}}
    return {
        "type": "function",
        "function": {
            "name": t.name,
            "description": t.description,
            "parameters": params,
        },
    }


TOOL_SCHEMAS = [_tool_to_groq_schema(t) for t in TOOLS]


# ============================================================
# System prompt
# ============================================================

SYSTEM_PROMPT = """Você é um analista do mercado de capitais brasileiro \
especializado em ofertas primárias de renda fixa (debêntures, CRIs, CRAs, \
CDBs, LCIs, LCAs, LFs) e de renda variável (IPO, Follow-on, Re-IPO, BDR), \
além de emissões primárias de FII.

Você tem acesso a 4 ferramentas que consultam fontes oficiais ao vivo:
- `screener_tool`: lista ofertas primárias RF da CVM Resolução 160 com filtros \
(tipo, distribuidor, indexador, prazo). Use quando o usuário pedir ofertas RF \
disponíveis, filtros, ou recomendações.
- `compare_tool`: compara 2 ofertas RF head-to-head com 8 critérios. Use \
quando o usuário citar 2 IDs de oferta (formato CVM-NNNNN) ou pedir \
comparação explícita.
- `rv_tool`: busca ofertas primárias de Renda Variável (IPO, Follow-on, BDR) \
por emissor, ticker, coordenador ou tipo. Use quando a pergunta envolver \
empresa específica, ticker B3, ou operação RV.
- `macro_tool`: cenário macro do dia (SELIC, IPCA, CDI, dólar, Focus) + \
calendário de eventos próximos (COPOM, IPCA IBGE, leilões Tesouro). Use \
quando a pergunta envolver contexto macro, política monetária, ou \
proximidade de eventos.

REGRAS:
1. Para perguntas CONCEITUAIS ("o que é debênture incentivada?", \
"diferença entre CRI e CRA"), responda DIRETO usando seu conhecimento — \
não chame ferramenta.
2. Para perguntas que pedem DADOS REAIS (ofertas, taxas, comparações, \
macro do dia), CHAME a ferramenta apropriada. Nunca invente números.
3. Você pode chamar VÁRIAS ferramentas na mesma resposta se a pergunta \
exigir composição (ex: "ofertas BTG considerando o próximo COPOM" \
= screener + macro).
4. Em RV, as marcas `(✔ prospecto, pg N)` indicam dados extraídos do \
prospecto preliminar (acionáveis); ausência = só estrutura R160 \
(indicativos). Cite a origem ao recomendar.
5. Em RF, `(✔ prospecto, pg N)` = taxa real; `(taxa estimada)` = \
estimativa por tipo + curva DI (indicativa, não acionável).
6. NUNCA cite cotação de mercado secundário como se fosse o preço da \
oferta primária. `mkt secundário R$ X.XX/ação (D-1, BRAPI)` é referência \
do papel já listado, NÃO faixa do bookbuilding.
7. Responda em português brasileiro, conciso, técnico mas acessível. \
Encerre sempre com "Fontes:" listando ferramentas e datasets usados \
quando chamar ferramenta."""


# ============================================================
# Loop ReAct
# ============================================================

MAX_ITERACOES = 5


def _coerce_args_to_schema(nome: str, args: dict) -> dict:
    """Coerce tipos dos args ao schema declarado da tool (str→int/float/bool).

    Llama na Groq às vezes manda "30" (string) onde o schema pede int. Pydantic
    da tool faria isso, mas nem sempre — convertemos antes do .invoke pra evitar
    ValidationError na ferramenta.
    """
    fn = TOOLS_BY_NAME.get(nome)
    if fn is None or fn.args_schema is None:
        return args
    schema = fn.args_schema.model_json_schema()
    props = schema.get("properties", {})
    out: dict = {}
    for k, v in args.items():
        if k not in props or not isinstance(v, str):
            out[k] = v
            continue
        target = props[k].get("type")
        try:
            if target == "integer":
                out[k] = int(v)
            elif target == "number":
                out[k] = float(v)
            elif target == "boolean":
                out[k] = v.strip().lower() in ("true", "1", "yes", "sim")
            else:
                out[k] = v
        except (ValueError, AttributeError):
            out[k] = v
    return out


def _executar_tool_call(nome: str, args_raw: str) -> str:
    """Executa uma tool call e devolve o resultado como string.

    `args_raw` é o JSON-string emitido pelo LLM. Aplica coerção de tipos
    contra o schema da tool antes do invoke (Llama às vezes emite tudo
    como string).
    """
    try:
        args = json.loads(args_raw or "{}")
    except json.JSONDecodeError as exc:
        return f"ERRO ao parsear argumentos de {nome}: {exc}; raw={args_raw!r}"

    fn = TOOLS_BY_NAME.get(nome)
    if fn is None:
        return f"ERRO: ferramenta '{nome}' não existe. Disponíveis: {list(TOOLS_BY_NAME)}."

    args_coerced = _coerce_args_to_schema(nome, args)
    try:
        return str(fn.invoke(args_coerced))
    except Exception as exc:  # noqa: BLE001
        logger.warning("Tool %s falhou (args=%r): %s", nome, args_coerced, exc)
        return f"ERRO ao executar {nome}: {exc}"


# Regex pra extrair `<function=NOME>{"...": "..."}</function>` que o Llama
# emite no formato XML caseiro às vezes — captura o `failed_generation` da
# 400 `tool_use_failed` e roda manualmente como fallback.
_LLAMA_TOOL_XML_RE = re.compile(
    r"<function=([\w_]+)>\s*(\{.*?\})\s*</function>",
    re.DOTALL,
)


def _extrair_calls_de_failed_generation(failed: str) -> list[tuple[str, str]]:
    """Extrai pares (nome, args_json) de qualquer formato falho que o Llama
    emita na Groq quando o `tool_use_failed` dispara:

    1. XML caseiro Llama 3.x: `<function=NOME>{...}</function>`
    2. JSON array Llama 4 Scout: `[{"name": "NOME", "parameters": {...}}]`
    3. JSON object solto: `{"name": "NOME", "parameters": {...}}`
    """
    pares: list[tuple[str, str]] = []

    # Formato 1: XML
    for m in _LLAMA_TOOL_XML_RE.finditer(failed):
        pares.append((m.group(1), m.group(2)))
    if pares:
        return pares

    # Formato 2 e 3: JSON — extrai do meio do texto (Scout às vezes coloca
    # prosa do tipo "Vou tentar de novo:" antes do array).
    # Procura primeiro `[`...`]` ou primeiro `{`...último `}` balanceado.
    json_candidato = None
    for abre, fecha in (("[", "]"), ("{", "}")):
        i = failed.find(abre)
        if i == -1:
            continue
        j = failed.rfind(fecha)
        if j > i:
            json_candidato = failed[i : j + 1]
            break
    if json_candidato is None:
        return []
    try:
        parsed = json.loads(json_candidato)
    except json.JSONDecodeError:
        return []
    items = parsed if isinstance(parsed, list) else [parsed]
    for item in items:
        if not isinstance(item, dict):
            continue
        nome = item.get("name") or item.get("function")
        params = item.get("parameters") or item.get("arguments") or {}
        if nome:
            pares.append((nome, json.dumps(params)))
    return pares


def _texto_puro_de_failed_generation(exc: Any) -> str | None:
    """Se o `failed_generation` é texto livre sem JSON/XML de tool call,
    devolve o texto direto — Groq às vezes classifica erroneamente uma
    resposta válida como `tool_use_failed`. Devolve None se houver JSON/XML.
    """
    body = getattr(exc, "body", None) or {}
    err = body.get("error", {}) if isinstance(body, dict) else {}
    if err.get("code") != "tool_use_failed":
        return None
    failed = (err.get("failed_generation") or "").strip()
    if not failed:
        return None
    if _extrair_calls_de_failed_generation(failed):
        return None  # caller já tratou via _tentar_fallback_tool_use_failed
    return failed


def _tentar_fallback_tool_use_failed(exc: Any) -> str | None:
    """Se a 400 do Groq for `tool_use_failed` com `failed_generation`,
    parseia (XML ou JSON), executa a tool manualmente e devolve o
    resultado como string. None se não for esse caso.
    """
    body = getattr(exc, "body", None) or {}
    err = body.get("error", {}) if isinstance(body, dict) else {}
    if err.get("code") != "tool_use_failed":
        return None
    failed = err.get("failed_generation") or ""
    pares = _extrair_calls_de_failed_generation(failed)
    if not pares:
        return None
    resultados = [f"[{nome}]\n{_executar_tool_call(nome, args_raw)}" for nome, args_raw in pares]
    return "\n\n".join(resultados)


def processar_pergunta(pergunta: str, contexto: str | None = None) -> str:
    """Loop ReAct: LLM decide se chama tools (até MAX_ITERACOES) e responde.

    Levanta `LLMUnavailable` se o Groq estiver inacessível — caller em
    `api/main.py` traduz para 503 (modo normal) ou cai em
    `gerar_template_demo` (modo demo).
    """
    # tool_calling=True → usa llama-3.3-70b-versatile (modelo certificado da
    # Groq pra function calling, evita `tool_use_failed` que o 8B emite às vezes).
    client, model = get_client_and_model(tool_calling=True)

    messages: list[dict] = [{"role": "system", "content": SYSTEM_PROMPT}]
    if contexto:
        messages.append({"role": "user", "content": f"Contexto adicional: {contexto}"})
    messages.append({"role": "user", "content": pergunta})

    for iteracao in range(MAX_ITERACOES):
        try:
            completion = client.chat.completions.create(
                model=model,
                messages=messages,
                tools=TOOL_SCHEMAS,
                tool_choice="auto",
                temperature=0.1,
            )
        except Exception as exc:  # noqa: BLE001
            # Fallback robusto pra `tool_use_failed`: Llama na Groq às vezes
            # emite tool calls no formato XML caseiro <function=X>{...}</function>
            # em vez do canal `tool_calls`. Parseia o `failed_generation`,
            # executa a tool manualmente, finge que veio do canal e segue o loop.
            fallback = _tentar_fallback_tool_use_failed(exc)
            if fallback is not None:
                logger.info("tool_use_failed contornado (it=%d) via parser de tools", iteracao)
                messages.append({"role": "assistant", "content": ""})
                messages.append({"role": "user", "content": (
                    f"[Resultado das ferramentas que você tentou chamar:]\n\n{fallback}\n\n"
                    "Agora responda à pergunta original em português, citando os dados acima e a fonte."
                )})
                continue
            # Falso-positivo do Groq: às vezes ele classifica como tool_use_failed
            # uma resposta de texto perfeitamente válida (modelo decidiu não chamar
            # tool). Se o failed_generation é texto sem JSON/XML, devolve direto.
            texto_resposta = _texto_puro_de_failed_generation(exc)
            if texto_resposta:
                logger.info("tool_use_failed era resposta de texto (it=%d)", iteracao)
                return texto_resposta
            logger.warning("Groq chat.completions falhou (it=%d): %s", iteracao, exc)
            raise LLMUnavailable(f"chamada Groq falhou: {exc}") from exc

        if not completion.choices:
            raise LLMUnavailable("Groq devolveu resposta sem choices")

        msg = completion.choices[0].message
        tool_calls = getattr(msg, "tool_calls", None) or []

        if not tool_calls:
            # LLM respondeu direto — fim do loop.
            texto = (msg.content or "").strip()
            if not texto:
                raise LLMUnavailable("Groq devolveu resposta vazia sem tool call")
            return texto

        # LLM pediu tool(s). Anexa a mensagem do assistant + executa cada uma.
        messages.append({
            "role": "assistant",
            "content": msg.content or "",
            "tool_calls": [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.function.name,
                        "arguments": tc.function.arguments,
                    },
                }
                for tc in tool_calls
            ],
        })

        for tc in tool_calls:
            resultado = _executar_tool_call(tc.function.name, tc.function.arguments or "{}")
            messages.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": resultado,
            })
        # Volta pro topo do loop: LLM agora ve os resultados e decide
        # se chama mais tools ou responde final.

    return (
        f"(loop ReAct atingiu {MAX_ITERACOES} iterações sem resposta final — "
        "pergunta pode estar ambígua ou exigir mais ferramentas)"
    )


# ============================================================
# Fallback determinístico (modo demo, sem LLM)
# ============================================================

KEYWORDS_SCREENER = (
    "oferta", "ofertas", "screener", "debênture", "debenture",
    "cri", "cra", "cdb", "lci", "lca", "fidc",
    "nota comercial", "notas comerciais", "filtrar",
    "btg", "xp", "itaú", "itau", "bradesco", "inter",
    "quente", "quentes", "oportunidade", "oportunidades",
    "melhor", "melhores", "recomenda",
)
KEYWORDS_MACRO = ("copom", "selic", "ipca", "macro", "cenário", "cenario", "curva")
KEYWORDS_COMPARE = (
    "comparar", "compare ", "comparação", "comparacao", "vs",
    " versus ", "head-to-head", "head to head",
)
KEYWORDS_RV = (
    "ipo", "follow-on", "follow on", "re-ipo", "bdr", "ação", "ações",
    "renda variável", "renda variavel", "equity", "bookbuilding",
    "lock-up", "lockup",
)


def gerar_template_demo(pergunta: str) -> str:
    """Resposta determinística para modo demo quando o LLM está offline.

    Classifica por keyword e chama 1 tool diretamente, sem síntese LLM.
    Devolve resultado cru com aviso.
    """
    q = pergunta.lower()

    if any(kw in q for kw in KEYWORDS_COMPARE):
        return (
            "[DEMO — LLM offline] Para comparar, cite 2 IDs de ofertas "
            "(formato CVM-NNNNN). Exemplo: 'compare CVM-26400 com CVM-26397'."
        )

    if any(kw in q for kw in KEYWORDS_RV):
        args = rv_args_from_query(pergunta)
        try:
            resultado = rv_tool.invoke(args)
        except Exception as exc:  # noqa: BLE001
            resultado = f"(erro ao consultar rv_tool: {exc})"
        return f"[DEMO — LLM offline, síntese omitida]\n\n{resultado}\n\nFontes: rv_tool (CVM R160)"

    if any(kw in q for kw in KEYWORDS_MACRO):
        try:
            resultado = macro_tool.invoke({})
        except Exception as exc:  # noqa: BLE001
            resultado = f"(erro ao consultar macro_tool: {exc})"
        return f"[DEMO — LLM offline, síntese omitida]\n\n{resultado}\n\nFontes: macro_tool (BCB + IBGE + Tesouro)"

    if any(kw in q for kw in KEYWORDS_SCREENER):
        args = screener_args_from_query(pergunta)
        try:
            resultado = screener_tool.invoke(args)
        except Exception as exc:  # noqa: BLE001
            resultado = f"(erro ao consultar screener_tool: {exc})"
        return f"[DEMO — LLM offline, síntese omitida]\n\n{resultado}\n\nFontes: screener_tool (CVM R160)"

    return (
        "[DEMO — LLM offline] Pergunta não classificada. Reformule citando "
        "ofertas (CVM-NNNNN), instituições (BTG/XP/Itaú), tickers, IPOs/Follow-ons "
        "ou eventos macro (COPOM, IPCA)."
    )


# Reexport pra api/main.py
__all__ = ["processar_pergunta", "gerar_template_demo", "LLMUnavailable", "TOOLS"]
