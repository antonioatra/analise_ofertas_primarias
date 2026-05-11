"""Modo demo (opt-in) — política decidida em 10/05/2026.

Default = produção. Quando uma fonte real falha (BCB, CVM, B3, ANBIMA,
Ollama), o endpoint deve retornar **503** em vez de cair silenciosamente
para `mock_data.py`. Isso evita que o usuário ache que está vendo dado
real quando na verdade é mock.

Modo demo (opt-in via env `DEMO_MODE=1` ou header `X-Demo-Mode: 1`)
permite que apresentações offline funcionem: nesse caso, fallback para
mock é OK, mas sempre marcar `fonte: "mock_demo"` na resposta para a UI
exibir o selo "DEMO MODE — dados sintéticos".
"""
from __future__ import annotations

import os

from fastapi import Request

ENV_VAR = "DEMO_MODE"
HEADER = "X-Demo-Mode"


def is_demo_mode(request: Request | None = None) -> bool:
    """True se modo demo está ativo (env var OU header da request).

    Header tem precedência sobre env — permite ligar/desligar por chamada
    sem reiniciar o serviço.
    """
    if request is not None:
        header_val = request.headers.get(HEADER, "").strip()
        if header_val in ("1", "true", "yes"):
            return True
        if header_val in ("0", "false", "no"):
            return False
    return os.getenv(ENV_VAR, "0").strip() in ("1", "true", "yes")


def fonte_mock_demo() -> str:
    """String marker padronizada para o campo `fonte` em respostas de modo demo."""
    return "mock_demo"
