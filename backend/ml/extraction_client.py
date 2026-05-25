"""Cliente LLM para extração estruturada de termos do prospecto (D22g).

Patcheamos o `groq.Groq` com `instructor` para emitir Pydantic
diretamente — o SDK valida a saída, retenta automático se o JSON do
modelo não bate no schema, e devolve o objeto tipado. Sem regex, sem
parsing artesanal.

## Política de modelo

- Default: `GROQ_EXTRACTION_MODEL=llama-3.3-70b-versatile`. 70B vale para
  extração estruturada — janela 128k, melhor aderência ao schema do
  que o 8B (que serve síntese/sentiment).
- Cliente Groq vem do `llm_client._get_client()` (lru_cache) — mesma
  chave `GROQ_API_KEY`, mesmo timeout. `instructor` apenas patcha
  método `.chat.completions.create` para aceitar `response_model=`.

## Política de erro

Erros de rede/timeout/SDK propagam `LLMUnavailable` (mesma classe do
wrapper de síntese). Caller (`prospecto_pipeline`) captura e marca a
oferta como falha — não derruba o screener, mantém o caminho de
estimativa do D19.

## Anti-hallucination

- `temperature=0.0` (determinístico, sem criatividade).
- `instructor.Mode.JSON` força o modelo a devolver JSON estrito.
- Prompt instrui `None` quando o campo não aparece literalmente.
- Validação dura roda no `prospecto_validador` ANTES de virar `OK` no DB.
"""
from __future__ import annotations

import logging
import os
from functools import lru_cache
from typing import Any, TypeVar

from pydantic import BaseModel

from backend.core.prospecto_schemas import (
    TermosEmissaoFII,
    TermosOfertaRF,
    TermosOfertaRV,
)
from backend.ml.llm_client import LLMUnavailable, _get_client

logger = logging.getLogger(__name__)

DEFAULT_EXTRACTION_MODEL = "llama-3.3-70b-versatile"
DEFAULT_GEMINI_EXTRACTION_MODEL = "gemini-2.5-flash"
DEFAULT_MAX_TOKENS = 2048
# 0 retries internos: cada chamada gasta no máximo 1 RPM (limite Groq free
# tier = 30 RPM). Com `temperature=0.0` + JSON mode, schema raramente quebra;
# se quebrar, validador externo descarta. Antes era 2, mas multiplicava o
# consumo de RPM e causava 429 em cadeia no batch grande (D22h.9).
DEFAULT_MAX_RETRIES = 0

T = TypeVar("T", bound=BaseModel)


def _provider() -> str:
    """Provider ativo: 'groq' (default) ou 'gemini'.

    Por que existe: Groq free tier tem TPM 12k (70B) / 6k (8B-instant) — o
    8B não comporta 1 prospecto inteiro (~10.8k tokens/req) e o 70B esgota
    a TPD diária (100k) em ~9 prospectos. Gemini 1.5/2.0 Flash free tem
    TPM 1M, cabe o universo inteiro num batch.
    """
    return os.getenv("EXTRACTION_PROVIDER", "groq").strip().lower()


# ============================================================
# Patch instructor sobre o client ativo (1 por processo, por provider)
# ============================================================

@lru_cache(maxsize=1)
def _get_instructor_client() -> Any:
    """Aplica `instructor.from_groq` (ou `from_genai`) no client cacheado.

    Lazy import: `instructor` é uma dep pesada — se faltar, levantamos
    `LLMUnavailable` em vez de quebrar import do módulo.
    """
    try:
        import instructor  # type: ignore[import-not-found]
    except ImportError as exc:
        raise LLMUnavailable(
            "SDK 'instructor' não instalado — rode "
            "`pip install instructor>=1.6` no backend."
        ) from exc

    if _provider() == "gemini":
        try:
            from google import genai  # type: ignore[import-not-found]
        except ImportError as exc:
            raise LLMUnavailable(
                "SDK 'google-genai' não instalado — rode "
                "`pip install google-genai instructor[google-genai]`."
            ) from exc
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise LLMUnavailable(
                "GEMINI_API_KEY ausente — gere uma chave em "
                "https://aistudio.google.com/apikey e adicione em backend/.env"
            )
        gemini_client = genai.Client(api_key=api_key)
        return instructor.from_genai(
            gemini_client, mode=instructor.Mode.GENAI_STRUCTURED_OUTPUTS
        )

    base = _get_client()  # propaga LLMUnavailable se faltar chave/SDK
    # Mode.JSON é o caminho universal para qualquer provider OpenAI-compatible.
    # Mode.TOOLS seria preferível, mas o Groq nem sempre aceita schemas
    # complexos via function-calling — JSON mode é o porto seguro.
    return instructor.from_groq(base, mode=instructor.Mode.JSON)


def _extraction_model() -> str:
    if _provider() == "gemini":
        return os.getenv("GEMINI_EXTRACTION_MODEL", DEFAULT_GEMINI_EXTRACTION_MODEL)
    return os.getenv("GROQ_EXTRACTION_MODEL", DEFAULT_EXTRACTION_MODEL)


def reset_cache() -> None:
    """Limpa o singleton — usado em testes que monkeypatch env vars/imports."""
    _get_instructor_client.cache_clear()


# ============================================================
# Prompts (instrução curta + texto do PDF)
# ============================================================

SYSTEM_PROMPT_RF = """Você é um extrator de termos de prospectos brasileiros de oferta pública
de renda fixa (CRA, CRI, Debênture) registradas na CVM Resolução 160.

Regras OBRIGATÓRIAS:
1. Se o campo NÃO aparecer literalmente no texto, devolva null (None).
2. NUNCA infira ou estime. Só extraia o que está escrito.
3. Spreads negativos NÃO existem em RF privada — se achar, devolva null.
4. Para "X% do CDI" (ex: 108% do CDI) preencha `percentual_cdi`, deixe `spread_pp` em null.
5. Para "CDI + Y%" (ex: CDI + 1,80%) preencha `spread_pp`, deixe `percentual_cdi` em null.
6. Cite o trecho EXATO do PDF em `trecho_da_taxa` — não parafraseie.
7. `pagina_da_taxa` é o número 1-indexado da página onde a taxa aparece.
8. Indexador: use apenas "CDI", "IPCA+" ou "Prefixado".
"""

SYSTEM_PROMPT_FII = """Você é um extrator de termos de prospectos brasileiros de emissão primária
de Fundos de Investimento Imobiliário (FII) registradas na CVM.

Regras OBRIGATÓRIAS:
1. Se o campo NÃO aparecer literalmente no texto, devolva null (None).
2. NUNCA infira ou estime. Só extraia o que está escrito.
3. `taxa_administracao_anual_pct` é a TAXA DE ADMINISTRAÇÃO contratual em % ao ano.
   NÃO confundir com taxa de gestão, performance ou consultoria.
4. `segmento_prospecto` é o segmento declarado pelo administrador (ex: "Tijolo - Logística").
5. Cite o trecho EXATO em `trecho_da_taxa_adm` — não parafraseie.
6. `pagina_da_taxa_adm` é o número 1-indexado da página onde a taxa aparece.
"""

SYSTEM_PROMPT_RV = """Você é um extrator de termos de prospectos brasileiros de oferta pública
de renda variável (IPO, Follow-on, Re-IPO) registradas na CVM Resolução 160.

Regras OBRIGATÓRIAS:
1. Se o campo NÃO aparecer literalmente no texto, devolva null (None).
2. NUNCA infira ou estime. Só extraia o que está escrito.
3. `preco_minimo` e `preco_maximo` são os limites da faixa indicativa do bookbuilding,
   em reais. Se houver apenas "preço por ação fixado", preencha `preco_definido`.
4. `lockup_meses` é o prazo de lock-up do CONTROLADOR em meses (180 dias = 6).
   Ignore lock-ups menores de funcionários/administradores.
5. `qtd_acoes_existentes` é o capital social PRÉ-oferta (não pós).
6. `free_float_pos_pct` é o free float APÓS a oferta, em % (não em fração).
7. `lote_suplementar_pct` (greenshoe) e `lote_adicional_pct` (hot issue) são DISTINTOS —
   não confundir. Devolva em % (15.0, não 0.15).
8. Cite o trecho EXATO em `trecho_dos_termos` — não parafraseie.
9. `pagina_dos_termos` é o número 1-indexado da página com a faixa indicativa.
"""


# ============================================================
# API pública
# ============================================================

def extrair_termos_rf(texto_paginas: str) -> TermosOfertaRF:
    """Extrai `TermosOfertaRF` do texto concatenado das páginas-chave.

    Espera `texto_paginas` no formato produzido por
    `pdf_extractor.montar_texto_para_llm` (cabeçalhos `=== Página N ===`).
    """
    return _extrair(
        texto_paginas=texto_paginas,
        system_prompt=SYSTEM_PROMPT_RF,
        response_model=TermosOfertaRF,
    )


def extrair_termos_fii(texto_paginas: str) -> TermosEmissaoFII:
    """Extrai `TermosEmissaoFII` do texto das páginas-chave."""
    return _extrair(
        texto_paginas=texto_paginas,
        system_prompt=SYSTEM_PROMPT_FII,
        response_model=TermosEmissaoFII,
    )


def extrair_termos_rv(texto_paginas: str) -> TermosOfertaRV:
    """Extrai `TermosOfertaRV` do texto concatenado das páginas-chave RV.

    Mesmo padrão de `extrair_termos_rf` — system prompt RV-específico
    (faixa indicativa / lock-up / diluição / lote suplementar / destinação).
    """
    return _extrair(
        texto_paginas=texto_paginas,
        system_prompt=SYSTEM_PROMPT_RV,
        response_model=TermosOfertaRV,
    )


def _extrair(
    *,
    texto_paginas: str,
    system_prompt: str,
    response_model: type[T],
) -> T:
    """Chamada genérica ao instructor + Groq.

    Propaga `LLMUnavailable` em qualquer falha (sem chave, SDK ausente,
    timeout, rate-limit final, JSON inválido depois dos retries). Caller
    captura e marca a oferta como FALHA na auditoria.

    Resiliência a rate-limit do Groq free tier (D22h.9): se a resposta vier
    429 (RPM) ou 413 (TPM), espera ~30s e tenta de novo (até 2x). Erros não
    relacionados a rate-limit caem direto em `LLMUnavailable`.
    """
    import time

    client = _get_instructor_client()
    user_msg = (
        "Extraia os campos do schema a partir do texto do prospecto abaixo. "
        "Devolva JSON estrito — null para qualquer campo que não esteja literalmente "
        "no texto.\n\n"
        f"{texto_paginas}"
    )

    # Gemini SDK rejeita `temperature`/`max_tokens` como kwargs soltos — exige
    # `config=GenerateContentConfig(...)`. Groq aceita os kwargs OpenAI-style.
    is_gemini = _provider() == "gemini"
    if is_gemini:
        from google.genai import types as _genai_types  # type: ignore
        kwargs_extras: dict[str, Any] = {
            "config": _genai_types.GenerateContentConfig(
                temperature=0.0,
                max_output_tokens=DEFAULT_MAX_TOKENS,
            ),
        }
    else:
        kwargs_extras = {
            "temperature": 0.0,
            "max_tokens": DEFAULT_MAX_TOKENS,
        }

    backoff_s = (30.0, 60.0)  # 2 retries com sleeps progressivos
    ultimo_exc: Exception | None = None
    for tentativa in range(len(backoff_s) + 1):
        try:
            return client.chat.completions.create(
                model=_extraction_model(),
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_msg},
                ],
                response_model=response_model,
                max_retries=DEFAULT_MAX_RETRIES,
                **kwargs_extras,
            )
        except Exception as exc:
            msg = str(exc)
            ultimo_exc = exc
            # Gemini usa "RESOURCE_EXHAUSTED" / "429" para rate-limit; Groq usa
            # "429"/"413". Pegamos ambos genericamente por substring.
            eh_rate_limit = (
                "429" in msg
                or "413" in msg
                or "rate_limit" in msg.lower()
                or "resource_exhausted" in msg.lower()
            )
            if not eh_rate_limit or tentativa >= len(backoff_s):
                break
            espera = backoff_s[tentativa]
            logger.warning(
                "LLM rate-limit (tentativa %d) — aguardando %.0fs antes do retry.",
                tentativa + 1, espera,
            )
            time.sleep(espera)

    logger.warning("Extração estruturada via instructor falhou (%s)", ultimo_exc)
    raise LLMUnavailable(
        f"chamada de extração via instructor+groq falhou: {ultimo_exc}"
    ) from ultimo_exc
