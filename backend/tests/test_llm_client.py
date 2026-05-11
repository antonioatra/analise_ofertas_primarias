"""Testes do wrapper Ollama (`backend.ml.llm_client`).

Estratégia: monkeypatch do singleton `_get_chat` por um fake que devolve
respostas controladas ou levanta. Não bate em rede real.
"""
from __future__ import annotations

import pytest

from backend.ml import llm_client


class _FakeResponse:
    def __init__(self, content: str):
        self.content = content


class _FakeChat:
    """Implementa só o que `generate()` usa: `.invoke(prompt)` retornando obj com `.content`."""

    def __init__(self, *, content: str | None = None, raise_on_invoke: Exception | None = None):
        self._content = content
        self._raise = raise_on_invoke
        self.last_prompt: str | None = None

    def invoke(self, prompt: str, **kwargs):  # noqa: ANN003
        self.last_prompt = prompt
        if self._raise is not None:
            raise self._raise
        return _FakeResponse(self._content or "")


@pytest.fixture(autouse=True)
def _reset_singleton():
    """Garante isolamento entre testes."""
    llm_client.reset_cache()
    yield
    llm_client.reset_cache()


def _install_fake(monkeypatch, fake):
    monkeypatch.setattr(llm_client, "_get_chat", lambda: fake)


# ============================================================
# generate()
# ============================================================

def test_generate_devolve_texto_quando_ollama_responde(monkeypatch):
    fake = _FakeChat(content="  resposta do modelo  ")
    _install_fake(monkeypatch, fake)

    out = llm_client.generate("qual a SELIC?")

    assert out == "resposta do modelo"
    assert fake.last_prompt == "qual a SELIC?"


def test_generate_propaga_OllamaUnavailable_em_erro_de_invoke(monkeypatch):
    fake = _FakeChat(raise_on_invoke=ConnectionError("connection refused"))
    _install_fake(monkeypatch, fake)

    with pytest.raises(llm_client.OllamaUnavailable) as exc_info:
        llm_client.generate("hello")

    assert "connection refused" in str(exc_info.value)


def test_generate_propaga_OllamaUnavailable_quando_resposta_vazia(monkeypatch):
    fake = _FakeChat(content="   ")
    _install_fake(monkeypatch, fake)

    with pytest.raises(llm_client.OllamaUnavailable):
        llm_client.generate("hello")


def test_generate_propaga_quando_singleton_falha(monkeypatch):
    def raiser():
        raise llm_client.OllamaUnavailable("langchain-ollama ausente")

    monkeypatch.setattr(llm_client, "_get_chat", raiser)

    with pytest.raises(llm_client.OllamaUnavailable):
        llm_client.generate("hello")


# ============================================================
# score_sentiment()
# ============================================================

@pytest.mark.parametrize(
    "raw, esperado",
    [
        ("0.8", 0.8),
        ("Sentimento: 0,75", 0.75),
        ("-0.5", -0.5),
        ("0", 0.0),
        ("2.5", 1.0),    # clamp
        ("-3.0", -1.0),  # clamp
        ("o sentimento é +0.4 (positivo)", 0.4),
    ],
)
def test_score_sentiment_parse_e_clamp(monkeypatch, raw, esperado):
    _install_fake(monkeypatch, _FakeChat(content=raw))
    assert llm_client.score_sentiment("notícia qualquer") == pytest.approx(esperado)


def test_score_sentiment_falha_sem_numero_parseavel(monkeypatch):
    _install_fake(monkeypatch, _FakeChat(content="não sei dizer"))

    with pytest.raises(llm_client.OllamaUnavailable):
        llm_client.score_sentiment("notícia ambígua")


def test_score_sentiment_propaga_se_llm_offline(monkeypatch):
    _install_fake(monkeypatch, _FakeChat(raise_on_invoke=TimeoutError("timeout")))

    with pytest.raises(llm_client.OllamaUnavailable):
        llm_client.score_sentiment("notícia")
