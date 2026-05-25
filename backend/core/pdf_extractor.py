"""Extração de texto de prospectos born-digital (D22g).

Primário: `pymupdf` (`fitz`) — born-digital, rápido, preserva ordem das
páginas. Fallback `pdfplumber` quando pymupdf devolve texto curto demais
(PDFs em que o texto foi recortado por engine de rasterização leve).

Sem OCR — CVM 2025+ é born-digital. Se o PDF voltar sem texto, marcamos
a oferta como inelegível e ela volta para a estimativa do D19.

O segundo bloco (`selecionar_paginas_termos`) reduz o contexto enviado
ao LLM: prospectos têm 200–500 páginas, mas a remuneração / taxa de
administração cabe em ~10 páginas marcadas por termos-chave. Cortar
antes do LLM mantém latência baixa e bate na janela de 128k tokens.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)


# Limiar abaixo do qual pymupdf é considerado degradado e pdfplumber é
# acionado. Heurístico: born-digital típico devolve 1k+ chars por página
# em prospecto; abaixo de 100 é página em branco ou recorte.
LIMIAR_FALLBACK_CHARS = 100


@dataclass(frozen=True)
class PaginaPDF:
    """Uma página de prospecto. `numero` é 1-indexado (igual ao PDF aberto)."""

    numero: int
    texto: str


# ============================================================
# Extração de texto
# ============================================================

def extrair_texto(path: str | Path) -> list[PaginaPDF]:
    """Devolve a lista de páginas com texto extraído.

    Tenta pymupdf primeiro; se o resultado for muito curto (PDF
    suspeito), tenta pdfplumber. Páginas sem texto entram com string
    vazia — útil para o seletor pular sem reordenar índices.
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"PDF não encontrado: {p}")

    paginas = _extrair_via_pymupdf(p)
    total_chars = sum(len(pg.texto) for pg in paginas)
    if total_chars < LIMIAR_FALLBACK_CHARS:
        logger.info(
            "pymupdf devolveu %d chars de %s; tentando pdfplumber.",
            total_chars, p.name,
        )
        plumber = _extrair_via_pdfplumber(p)
        if sum(len(pg.texto) for pg in plumber) > total_chars:
            return plumber
    return paginas


def _extrair_via_pymupdf(path: Path) -> list[PaginaPDF]:
    """Extração rápida via pymupdf. Lazy import: pymupdf é deps pesada."""
    try:
        import pymupdf  # type: ignore[import-not-found]
    except ImportError as exc:  # pragma: no cover — defesa de ambiente
        raise RuntimeError(
            "pymupdf não está instalado — adicione `pymupdf>=1.24` ao "
            "requirements.txt e re-instale o venv."
        ) from exc

    paginas: list[PaginaPDF] = []
    with pymupdf.open(str(path)) as doc:
        for i, page in enumerate(doc, start=1):
            paginas.append(PaginaPDF(numero=i, texto=page.get_text("text") or ""))
    return paginas


def _extrair_via_pdfplumber(path: Path) -> list[PaginaPDF]:
    """Fallback via pdfplumber — mais lento, lida melhor com layouts esquisitos."""
    try:
        import pdfplumber  # type: ignore[import-not-found]
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "pdfplumber não está instalado — adicione `pdfplumber>=0.11` ao "
            "requirements.txt e re-instale o venv."
        ) from exc

    paginas: list[PaginaPDF] = []
    with pdfplumber.open(str(path)) as pdf:
        for i, page in enumerate(pdf.pages, start=1):
            paginas.append(PaginaPDF(numero=i, texto=page.extract_text() or ""))
    return paginas


# ============================================================
# Seletor de páginas-chave
# ============================================================

# Termos canônicos por tipo de oferta. A regex casa em qualquer ordem,
# case-insensitive, e cada match conta como hit (tie-break por nº de hits).
TERMOS_RF = (
    r"taxa de juros remuneratória",
    r"taxa de juros",
    r"remuneraç(ão|ao)",
    r"indexador",
    r"spread",
    r"cupom",
    r"sobretaxa",
    r"juros remuneratórios",
    r"% do CDI",
    r"IPCA \+",
    r"IPCA\+",
    r"prazo de vencimento",
    r"data de vencimento",
)

TERMOS_FII = (
    r"taxa de administraç(ão|ao)",
    r"taxa de gestão",
    r"política de distribuição",
    r"distribuiç(ão|oes) de rendimentos",
    r"custo de estruturaç(ão|ao)",
    r"custo de distribuiç(ão|ao)",
    r"segmento",
    r"investimento mínimo",
)

# RV — IPO/Follow-on/Re-IPO. Termos cobrem a faixa indicativa, lock-up,
# diluição, lote suplementar/adicional e destinação dos recursos.
TERMOS_RV = (
    r"faixa indicativa",
    r"faixa de preço",
    r"preço por aç(ão|ao)",
    r"bookbuilding",
    r"procedimento de bookbuilding",
    r"lock[-\s]?up",
    r"diluiç(ão|ao)",
    r"capital social",
    r"free float",
    r"aç(ões|oes) em circulaç(ão|ao)",
    r"lote suplementar",
    r"greenshoe",
    r"lote adicional",
    r"hot issue",
    r"destinaç(ão|ao) dos recursos",
    r"uso dos recursos",
    r"recursos ser(ã|a)o destinados",
)

# Quantas páginas no top do ranking devolver. 12 cabia no contexto 128k, mas o
# free tier da Groq tem TPM de 12k em `llama-3.3-70b-versatile` (descoberto em
# D22h.9 no batch real — 12 páginas pesavam ~18k tokens, dava 413). 6 cobre os
# termos relevantes (taxa/indexador/prazo/garantias quase sempre se concentram
# em 2-3 páginas; +3 de margem para falsos-positivos).
TOP_PAGINAS_DEFAULT = 6

# Limite de caracteres por página antes de mandar pro LLM. ~6000 chars ≈ 1500
# tokens, suficiente para apanhar a remuneração e os campos relacionados. Em
# páginas maiores (raras) o corte fica no meio da matriz numérica, mas o
# entorno textual (`remuneração: …`) já vem antes — perda baixa, gain alto.
MAX_CHARS_POR_PAGINA = 6000


def selecionar_paginas_termos(
    paginas: list[PaginaPDF],
    *,
    tipo: str = "rf",
    top: int = TOP_PAGINAS_DEFAULT,
) -> list[PaginaPDF]:
    """Devolve as `top` páginas com mais hits dos termos-chave do `tipo`.

    Mantém a ordem original (1, 2, 3, …) — o LLM lê coerente. Páginas
    sem nenhum hit ficam fora.
    """
    tipo_norm = tipo.lower()
    if tipo_norm == "fii":
        termos = TERMOS_FII
    elif tipo_norm == "rv":
        termos = TERMOS_RV
    else:
        termos = TERMOS_RF
    regex = re.compile("|".join(termos), flags=re.IGNORECASE)

    ranqueadas: list[tuple[int, int, PaginaPDF]] = []  # (-hits, numero, pagina) para sort
    for pg in paginas:
        if not pg.texto:
            continue
        hits = len(regex.findall(pg.texto))
        if hits == 0:
            continue
        ranqueadas.append((-hits, pg.numero, pg))

    ranqueadas.sort()  # mais hits primeiro; tie-break por número crescente
    selecionadas = [item[2] for item in ranqueadas[:top]]
    selecionadas.sort(key=lambda pg: pg.numero)  # devolve em ordem natural
    return selecionadas


# ============================================================
# Serialização para o prompt
# ============================================================

def montar_texto_para_llm(
    paginas: list[PaginaPDF],
    *,
    max_chars_por_pagina: int = MAX_CHARS_POR_PAGINA,
) -> str:
    """Concatena páginas em string única para o prompt do LLM.

    Formato `=== Página N ===\\n<texto>\\n\\n` — o LLM consegue referenciar
    a página correta no campo `pagina_da_taxa` do schema.

    Cada página é truncada em `max_chars_por_pagina` caracteres para caber
    no TPM do free tier da Groq (12k tokens em `llama-3.3-70b-versatile`).
    """
    blocos: list[str] = []
    for pg in paginas:
        txt = pg.texto.strip()
        if max_chars_por_pagina and len(txt) > max_chars_por_pagina:
            txt = txt[:max_chars_por_pagina] + "\n[... truncado ...]"
        blocos.append(f"=== Página {pg.numero} ===\n{txt}")
    return "\n\n".join(blocos)
