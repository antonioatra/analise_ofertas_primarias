"""Wrapper único do LLM remoto (Groq) — política v4 + migração 15/05/2026.

Antes (D2-D3): Ollama local com qwen2.5-coder:7b. Ollama foi removido em
15/05 por dor operacional (modelo de 4GB precisa carregar na VRAM,
cold-start de ~20-30s deixava o /xai pendurado e a UX da Raio-X travada).

Agora: **Groq API hospedada** (LPU, ~150ms por inferência, free tier
generoso, OpenAI-compatible). Configuração via:

- `GROQ_API_KEY` (obrigatório): pegue em https://console.groq.com/keys
- `GROQ_MODEL` (default `llama-3.1-8b-instant`): para síntese textual.
  Outras opções: `llama-3.3-70b-versatile` (mais qualidade, mais lento),
  `mixtral-8x7b-32768` (mixture-of-experts).

## Política de erro

- **Modo normal**: se a chave estiver ausente, o SDK não importável, ou
  a chamada falhar, `generate()` levanta `LLMUnavailable`. Caller traduz
  para HTTP 503 (sem fallback determinístico silencioso — política v4).
- **Modo demo**: o wrapper não decide nada — quem detecta é o caller
  (via `backend.api.demo_mode.is_demo_mode`). Em demo, o caller captura
  `LLMUnavailable` e cai num template marcado (`fonte: "mock_demo"`).

## Compatibilidade

`OllamaUnavailable` é mantido como alias de `LLMUnavailable` para não
quebrar imports antigos. Pode ser removido depois que todos os call
sites usarem o nome novo.

## O que pode passar pelo LLM

- Síntese executiva, copiloto, texto explicativo do XAI
- Sentiment qualitativo (-1..+1) — único output numérico permitido,
  qualitativo e não-financeiro

## O que NUNCA pode passar pelo LLM

Preços, taxas, curvas, spreads, prêmios, volumes, market caps,
múltiplos. Tudo isso vem de `core.math_engine` sobre fontes reais.
"""
from __future__ import annotations

import logging
import os
import re
from functools import lru_cache
from typing import Any

logger = logging.getLogger(__name__)

# Default escolhido em 15/05/2026: 8B é o sweet-spot para síntese curta + sentiment
# (latência ~150ms, free tier muito generoso). Para qualidade superior em síntese
# longa, troque GROQ_MODEL=llama-3.3-70b-versatile.
DEFAULT_MODEL = "llama-3.1-8b-instant"
# Llama 3.x (8B e 70B) na Groq tem instabilidade conhecida em tool calling: às
# vezes emite o tool call em formato XML caseiro (`<function=...>{"arg":"30"}`)
# em vez do canal `tool_calls` nativo, e o Groq rejeita com 400
# `tool_use_failed` (ou aceita mas com tipos como string em vez de int).
# Llama 4 Scout (jan/2025) é focado em agentic e respeita o canal nativo.
# Sobrescrevível via env `GROQ_TOOL_MODEL`.
DEFAULT_TOOL_MODEL = "meta-llama/llama-4-scout-17b-16e-instruct"
DEFAULT_TIMEOUT_S = 15.0


class LLMUnavailable(RuntimeError):
    """LLM remoto não respondeu (sem chave, SDK ausente, rede, rate limit, erro 5xx).

    Caller deve traduzir para HTTP 503 em modo normal ou cair num
    template explicitamente marcado em modo demo.
    """


# Alias retrocompat — call sites antigos continuam funcionando até serem migrados.
OllamaUnavailable = LLMUnavailable


# ============================================================
# Singleton do client Groq (1 por processo)
# ============================================================

@lru_cache(maxsize=1)
def _get_client() -> Any:
    """Retorna instância `groq.Groq` ou levanta `LLMUnavailable`.

    Cacheado: a primeira chamada paga o custo de import + leitura de env;
    chamadas seguintes reaproveitam o cliente HTTP do SDK.

    Falha cedo se:
    - `groq` não estiver instalado
    - `GROQ_API_KEY` não estiver no ambiente
    """
    try:
        from groq import Groq
    except ImportError as exc:
        raise LLMUnavailable(
            f"SDK 'groq' não instalado — rode `pip install groq`: {exc}"
        ) from exc

    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key:
        raise LLMUnavailable(
            "GROQ_API_KEY ausente — gere uma chave em "
            "https://console.groq.com/keys e adicione ao backend/.env."
        )

    return Groq(api_key=api_key, timeout=DEFAULT_TIMEOUT_S)


def _model() -> str:
    return os.getenv("GROQ_MODEL", DEFAULT_MODEL)


def reset_cache() -> None:
    """Limpa o singleton — usado em testes que monkeypatch env vars."""
    _get_client.cache_clear()


def get_client_and_model(*, tool_calling: bool = False) -> tuple[Any, str]:
    """Expõe client Groq + nome do modelo pra callers que precisam de
    features além do `generate()` — em particular tool calling, que
    requer passar `tools=[...]` no `chat.completions.create`.

    Args:
        tool_calling: se True, usa `GROQ_TOOL_MODEL`
            (default `llama-3.3-70b-versatile`) — modelo certificado da
            Groq pra function calling, evita `tool_use_failed` do 8B.
            Se False, usa `GROQ_MODEL` (default 8B, rápido pra síntese).

    Levanta `LLMUnavailable` se chave/SDK indisponíveis (mesma política
    do `generate`). Usado pelo agente LLM-driven em `agents/graph.py`.
    """
    if tool_calling:
        model = os.getenv("GROQ_TOOL_MODEL", DEFAULT_TOOL_MODEL)
    else:
        model = _model()
    return _get_client(), model


# ============================================================
# API pública (assinatura preservada de v4 D2-D3)
# ============================================================

def generate(prompt: str, *, temperature: float | None = None) -> str:
    """Roda um prompt no Groq e devolve a resposta como string.

    Levanta `LLMUnavailable` se o LLM estiver inacessível por qualquer
    razão (sem chave, SDK ausente, rate limit, timeout, 5xx). Caller
    decide se isso vira 503 (modo normal) ou template determinístico
    marcado (modo demo).

    `temperature=None` usa 0.1 (síntese factual, não criativa).
    """
    client = _get_client()  # propaga LLMUnavailable se falhar
    temp = 0.1 if temperature is None else temperature

    try:
        completion = client.chat.completions.create(
            model=_model(),
            messages=[{"role": "user", "content": prompt}],
            temperature=temp,
        )
    except Exception as exc:
        logger.warning("Groq invoke falhou (%s)", exc)
        raise LLMUnavailable(f"chamada Groq falhou: {exc}") from exc

    if not completion.choices:
        raise LLMUnavailable("Groq devolveu resposta sem choices")
    text = (completion.choices[0].message.content or "").strip()
    if not text:
        raise LLMUnavailable("Groq devolveu resposta vazia")
    return text


# ============================================================
# Sentiment qualitativo (-1..+1)
# ============================================================

PROMPT_SENTIMENT = """Você é um analista de sentimento de notícias financeiras.

Leia a notícia abaixo e responda APENAS com um número entre -1.0 e +1.0,
representando o sentimento para investidores em mercado de capitais brasileiro:
  -1.0 = muito negativo (crise, calote, fraude, recessão profunda)
   0.0 = neutro / informativo sem direção clara
  +1.0 = muito positivo (resultado forte, evento construtivo, redução de risco)

Não justifique. Não explique. Devolva só o número decimal.

Notícia:
\"\"\"{texto}\"\"\"

Sentimento:"""

_NUMBER_RE = re.compile(r"-?\d+(?:[.,]\d+)?")


def score_sentiment(texto: str) -> float:
    """Score qualitativo de sentiment em [-1.0, +1.0] via Groq.

    Único output **numérico** permitido ao LLM pela política v4
    (qualitativo, não financeiro). Levanta `LLMUnavailable` se o LLM
    falhar ou se a resposta não tiver número parseável.

    Faz parsing defensivo: pega o primeiro número decimal da resposta,
    aceita vírgula como separador, clampa em [-1, +1].
    """
    raw = generate(PROMPT_SENTIMENT.format(texto=texto.strip()), temperature=0.0)
    match = _NUMBER_RE.search(raw)
    if not match:
        raise LLMUnavailable(
            f"Sentiment: resposta sem número parseável: {raw!r}"
        )
    valor = float(match.group(0).replace(",", "."))
    return max(-1.0, min(1.0, valor))
