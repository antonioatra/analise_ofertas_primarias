"""Pacote `backend.ml` — wrapper LLM + XAI numérico + sentiment.

Política (v4, 10/05): LLM (Ollama) só é usado para texto interpretativo.
Valores quantitativos vêm sempre de `core.math_engine` sobre dados reais
(CVM, BACEN, ANBIMA, BRAPI como benchmark).
"""
