"""Wrapper único do Ollama local — política v4 (10/05/2026).

Camada única que os consumidores (copiloto LangGraph, síntese executiva
do relatório, raio-X, sentiment qualitativo) usam para falar com o LLM.

## Política de erro

- **Modo normal (default)**: se o Ollama estiver offline, o import falhar
  ou a chamada estourar timeout, `generate()` levanta `OllamaUnavailable`.
  Caller deve traduzir para HTTP 503 (não há fallback determinístico
  silencioso — alinhado com "sem mock silencioso" do v4).
- **Modo demo**: o wrapper não decide nada — quem detecta demo é o
  caller (via `backend.api.demo_mode.is_demo_mode`). Em demo, o caller
  captura `OllamaUnavailable` e cai num template explicitamente
  sinalizado (`fonte: "mock_demo"`).

## O que pode passar pelo LLM

- Síntese executiva (parágrafos)
- Resposta do copiloto (texto sobre tool outputs)
- Texto explicativo dos drivers XAI (valores vêm do math_engine)
- Sentiment qualitativo de notícia (-1..+1) — único output numérico
  permitido ao LLM, e é qualitativo (não financeiro)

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


class OllamaUnavailable(RuntimeError):
    """Ollama não respondeu (import falhou, offline, timeout, erro de modelo).

    Caller deve traduzir para HTTP 503 em modo normal ou cair num
    template explicitamente marcado em modo demo.
    """


# ============================================================
# Singleton ChatOllama (1 por processo)
# ============================================================

@lru_cache(maxsize=1)
def _get_chat() -> Any:
    """Retorna instância `ChatOllama` ou levanta `OllamaUnavailable`.

    Cacheado: a primeira chamada paga o custo de import + handshake;
    chamadas seguintes reaproveitam o cliente HTTP.

    Não testa conectividade aqui — só falha cedo se `langchain_ollama`
    não puder ser importado. Erros de rede/timeout aparecem quando
    `generate()` invoca o modelo.
    """
    try:
        from langchain_ollama import ChatOllama
    except ImportError as exc:
        raise OllamaUnavailable(
            f"langchain-ollama não instalado: {exc}"
        ) from exc

    host = os.getenv("OLLAMA_HOST", "http://localhost:11434")
    model = os.getenv("OLLAMA_MODEL", "qwen2.5-coder:7b")
    return ChatOllama(model=model, base_url=host, temperature=0.1)


def reset_cache() -> None:
    """Limpa o singleton — usado em testes que monkeypatch env vars."""
    _get_chat.cache_clear()


# ============================================================
# API pública
# ============================================================

def generate(prompt: str, *, temperature: float | None = None) -> str:
    """Roda um prompt no Ollama local e devolve a resposta como string.

    Levanta `OllamaUnavailable` se o LLM estiver inacessível por qualquer
    razão. O caller decide se isso vira 503 (modo normal) ou template
    determinístico marcado (modo demo).

    `temperature=None` usa a default do client (0.1).
    """
    try:
        chat = _get_chat()
    except OllamaUnavailable:
        raise

    try:
        if temperature is not None:
            response = chat.invoke(prompt, temperature=temperature)
        else:
            response = chat.invoke(prompt)
    except Exception as exc:
        logger.warning("Ollama invoke falhou (%s)", exc)
        raise OllamaUnavailable(f"chamada Ollama falhou: {exc}") from exc

    text = response.content if hasattr(response, "content") else str(response)
    text = (text or "").strip()
    if not text:
        raise OllamaUnavailable("Ollama devolveu resposta vazia")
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
    """Score qualitativo de sentiment em [-1.0, +1.0] via Ollama.

    Único output **numérico** permitido ao LLM pela política v4
    (qualitativo, não financeiro). Levanta `OllamaUnavailable` se o LLM
    falhar ou se a resposta não tiver número parseável.

    Faz parsing defensivo: pega o primeiro número decimal da resposta,
    aceita vírgula como separador, clampa em [-1, +1].
    """
    raw = generate(PROMPT_SENTIMENT.format(texto=texto.strip()), temperature=0.0)
    match = _NUMBER_RE.search(raw)
    if not match:
        raise OllamaUnavailable(
            f"Sentiment: resposta sem número parseável: {raw!r}"
        )
    valor = float(match.group(0).replace(",", "."))
    return max(-1.0, min(1.0, valor))
