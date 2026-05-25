"""Testes do `pdf_extractor` (D22g).

Foco no seletor de páginas-chave — extração via pymupdf é coberta por
smoke E2E manual (PDF real opcional). Aqui usamos `PaginaPDF` sintético
para garantir que a heurística de regex e ordenação funciona.
"""
from __future__ import annotations

from backend.core.pdf_extractor import (
    PaginaPDF,
    montar_texto_para_llm,
    selecionar_paginas_termos,
)


# ============================================================
# Fixtures sintéticas
# ============================================================

PAGINAS_RF = [
    PaginaPDF(1, "Capa do Prospecto Definitivo"),
    PaginaPDF(2, "Sumário executivo da emissão"),
    PaginaPDF(3, ""),  # branco — não deve entrar
    PaginaPDF(
        4,
        "A remuneração das Debêntures será equivalente à variação do CDI "
        "acrescida de spread de 1,80% a.a. taxa de juros remuneratória. cupom.",
    ),
    PaginaPDF(5, "Apenas texto institucional sobre a companhia."),
    PaginaPDF(
        6,
        "Indexador: CDI. Prazo de vencimento: 7 anos. Data de vencimento: 2033.",
    ),
    PaginaPDF(7, "Fatores de risco genéricos."),
]

PAGINAS_FII = [
    PaginaPDF(1, "Prospecto preliminar de FII"),
    PaginaPDF(
        2,
        "A taxa de administração anual será de 1,15% sobre o patrimônio. "
        "Política de distribuição mensal. Custo de estruturação detalhado.",
    ),
    PaginaPDF(3, "Segmento: tijolo - logística. Investimento mínimo R$ 100."),
    PaginaPDF(4, "Páginas institucionais sem termos relevantes."),
]


# ============================================================
# Seletor RF
# ============================================================

def test_seletor_rf_pega_paginas_com_termos():
    selecionadas = selecionar_paginas_termos(PAGINAS_RF, tipo="rf", top=10)
    numeros = [pg.numero for pg in selecionadas]
    # Páginas 4 e 6 têm muitos hits; 5 e 7 zero
    assert 4 in numeros
    assert 6 in numeros
    assert 5 not in numeros
    assert 7 not in numeros


def test_seletor_rf_ignora_paginas_em_branco():
    selecionadas = selecionar_paginas_termos(PAGINAS_RF, tipo="rf")
    assert all(pg.numero != 3 for pg in selecionadas)


def test_seletor_rf_devolve_em_ordem_natural():
    selecionadas = selecionar_paginas_termos(PAGINAS_RF, tipo="rf", top=10)
    numeros = [pg.numero for pg in selecionadas]
    assert numeros == sorted(numeros)


def test_seletor_rf_respeita_top():
    # Inflando a lista com várias páginas que casam:
    paginas = PAGINAS_RF + [
        PaginaPDF(i, "remuneração e CDI e spread") for i in range(10, 30)
    ]
    selecionadas = selecionar_paginas_termos(paginas, tipo="rf", top=5)
    assert len(selecionadas) == 5


# ============================================================
# Seletor FII
# ============================================================

def test_seletor_fii_usa_termos_de_fii():
    selecionadas = selecionar_paginas_termos(PAGINAS_FII, tipo="fii")
    numeros = [pg.numero for pg in selecionadas]
    # pg 2 tem 3+ termos FII; pg 3 tem 'segmento' + 'investimento mínimo'
    assert 2 in numeros
    assert 3 in numeros
    assert 1 not in numeros  # capa
    assert 4 not in numeros


# ============================================================
# Seletor RV (6.1)
# ============================================================

PAGINAS_RV = [
    PaginaPDF(1, "Capa do Prospecto Preliminar."),
    PaginaPDF(
        2,
        "Faixa indicativa de preço por ação entre R$ 18,00 e R$ 22,00. "
        "Procedimento de bookbuilding será conduzido pelo coordenador líder.",
    ),
    PaginaPDF(3, "Apresentação institucional sem termos relevantes."),
    PaginaPDF(
        4,
        "Lock-up de 180 dias para acionistas controladores. "
        "Diluição estimada de 12% sobre o capital social existente. "
        "Free float pós-oferta de aproximadamente 25,3%.",
    ),
    PaginaPDF(
        5,
        "Lote suplementar (greenshoe) de até 15% e lote adicional (hot issue) "
        "de até 20%. Os recursos serão destinados à expansão.",
    ),
    PaginaPDF(6, "Fatores de risco."),
]


def test_seletor_rv_usa_termos_de_rv():
    selecionadas = selecionar_paginas_termos(PAGINAS_RV, tipo="rv", top=10)
    numeros = [pg.numero for pg in selecionadas]
    # Páginas 2, 4 e 5 têm múltiplos termos RV; 1, 3 e 6 não.
    assert 2 in numeros
    assert 4 in numeros
    assert 5 in numeros
    assert 1 not in numeros
    assert 3 not in numeros
    assert 6 not in numeros


def test_seletor_rv_devolve_em_ordem_natural():
    selecionadas = selecionar_paginas_termos(PAGINAS_RV, tipo="rv", top=10)
    numeros = [pg.numero for pg in selecionadas]
    assert numeros == sorted(numeros)


# ============================================================
# Serialização para o prompt
# ============================================================

def test_montar_texto_para_llm_inclui_marcador_de_pagina():
    paginas = [PaginaPDF(1, "Conteúdo A"), PaginaPDF(7, "Conteúdo B")]
    texto = montar_texto_para_llm(paginas)
    assert "=== Página 1 ===" in texto
    assert "=== Página 7 ===" in texto
    assert "Conteúdo A" in texto
    assert "Conteúdo B" in texto
    # Ordem preservada
    assert texto.index("Página 1") < texto.index("Página 7")
