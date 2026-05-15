"""Testes do wrapper LLM (`backend.ml.llm_client`).

Estratégia: monkeypatch do singleton `_get_client` por um fake que
expõe `.chat.completions.create(...)` no formato da SDK do Groq. Não
bate em rede real.
"""
from __future__ import annotations

import pytest

from backend.ml import llm_client


class _FakeMessage:
    def __init__(self, content: str):
        self.content = content


class _FakeChoice:
    def __init__(self, content: str):
        self.message = _FakeMessage(content)


class _FakeCompletion:
    def __init__(self, content: str):
        self.choices = [_FakeChoice(content)]


class _FakeCompletions:
    def __init__(self, *, content: str | None = None, raise_on_create: Exception | None = None):
        self._content = content
        self._raise = raise_on_create
        self.last_kwargs: dict | None = None

    def create(self, **kwargs):  # noqa: ANN003
        self.last_kwargs = kwargs
        if self._raise is not None:
            raise self._raise
        return _FakeCompletion(self._content or "")


class _FakeChat:
    def __init__(self, completions):
        self.completions = completions


class _FakeGroq:
    """Imita o cliente do SDK do Groq: `.chat.completions.create(...)`."""

    def __init__(self, *, content: str | None = None, raise_on_create: Exception | None = None):
        self.completions = _FakeCompletions(content=content, raise_on_create=raise_on_create)
        self.chat = _FakeChat(self.completions)

    @property
    def last_kwargs(self) -> dict | None:
        return self.completions.last_kwargs


@pytest.fixture(autouse=True)
def _reset_singleton():
    """Garante isolamento entre testes."""
    llm_client.reset_cache()
    yield
    llm_client.reset_cache()


def _install_fake(monkeypatch, fake):
    monkeypatch.setattr(llm_client, "_get_client", lambda: fake)


# ============================================================
# generate()
# ============================================================

def test_generate_devolve_texto_quando_llm_responde(monkeypatch):
    fake = _FakeGroq(content="  resposta do modelo  ")
    _install_fake(monkeypatch, fake)

    out = llm_client.generate("qual a SELIC?")

    assert out == "resposta do modelo"
    assert fake.last_kwargs is not None
    assert fake.last_kwargs["messages"][0]["content"] == "qual a SELIC?"


def test_generate_propaga_LLMUnavailable_em_erro_de_create(monkeypatch):
    fake = _FakeGroq(raise_on_create=ConnectionError("connection refused"))
    _install_fake(monkeypatch, fake)

    with pytest.raises(llm_client.LLMUnavailable) as exc_info:
        llm_client.generate("hello")

    assert "connection refused" in str(exc_info.value)


def test_generate_propaga_LLMUnavailable_quando_resposta_vazia(monkeypatch):
    fake = _FakeGroq(content="   ")
    _install_fake(monkeypatch, fake)

    with pytest.raises(llm_client.LLMUnavailable):
        llm_client.generate("hello")


def test_generate_propaga_quando_singleton_falha(monkeypatch):
    def raiser():
        raise llm_client.LLMUnavailable("GROQ_API_KEY ausente")

    monkeypatch.setattr(llm_client, "_get_client", raiser)

    with pytest.raises(llm_client.LLMUnavailable):
        llm_client.generate("hello")


def test_alias_OllamaUnavailable_aponta_para_LLMUnavailable():
    # Tests/call-sites antigos importam `OllamaUnavailable` — mantemos o alias
    # até a migração estar 100% propagada. Confirma que `except` ainda casa.
    assert llm_client.OllamaUnavailable is llm_client.LLMUnavailable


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
    _install_fake(monkeypatch, _FakeGroq(content=raw))
    assert llm_client.score_sentiment("notícia qualquer") == pytest.approx(esperado)


def test_score_sentiment_falha_sem_numero_parseavel(monkeypatch):
    _install_fake(monkeypatch, _FakeGroq(content="não sei dizer"))

    with pytest.raises(llm_client.LLMUnavailable):
        llm_client.score_sentiment("notícia ambígua")


def test_score_sentiment_propaga_se_llm_offline(monkeypatch):
    _install_fake(monkeypatch, _FakeGroq(raise_on_create=TimeoutError("timeout")))

    with pytest.raises(llm_client.LLMUnavailable):
        llm_client.score_sentiment("notícia")
