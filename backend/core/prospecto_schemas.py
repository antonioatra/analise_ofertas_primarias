"""Schemas Pydantic para extração estruturada do prospecto via LLM (D22g).

Dois schemas paralelos — um para RF (CRA/CRI/Debênture) e outro para FII —
porque os termos relevantes são distintos:

- **RF** foca em remuneração (indexador + spread / % CDI / prefixado),
  prazo, ticket, rating, coordenadores, lastro, garantias.
- **FII** foca em taxa de administração contratual, segmento declarado,
  política de distribuição, ticket, custos de estruturação/distribuição.

Todos os campos são **opcionais** por construção: o LLM é instruído a
retornar `None` quando o campo não aparece literalmente no texto (anti-
hallucination de §4.4 do plano). A validação posterior em
`prospecto_validador.py` rejeita combinações inconsistentes (ex.: tanto
`percentual_cdi` quanto `spread_pp` preenchidos).

Os descritores dos campos são lidos pelo `instructor` e enviados como
parte do schema ao modelo — por isso são didáticos com exemplos, não
prosa interna.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

# Whitelist canônica do indexador. Qualquer valor fora disso vira erro
# no validador. "DI" é tratado como sinônimo de "CDI" e normalizado lá.
Indexador = Literal["CDI", "IPCA+", "Prefixado"]


# ============================================================
# RF — CRA, CRI, Debênture
# ============================================================

class TermosOfertaRF(BaseModel):
    """Termos extraídos de um prospecto de oferta primária de renda fixa."""

    indexador: Indexador | None = Field(
        None,
        description=(
            "'IPCA+' quando a remuneração é IPCA mais um spread real. "
            "'CDI' quando é %CDI OU CDI + spread. "
            "'Prefixado' quando é taxa nominal fixa anual."
        ),
    )
    spread_pp: float | None = Field(
        None,
        description=(
            "Spread em pontos percentuais ao ano sobre o indexador. "
            "Exemplos: 'IPCA+ 0,85%a.a.' → 0.85; 'CDI + 1,80%a.a.' → 1.80. "
            "Use ESTE para CDI + spread ou IPCA + spread, nunca para % CDI."
        ),
    )
    percentual_cdi: float | None = Field(
        None,
        description=(
            "Quando a remuneração é expressa como '% do CDI'. "
            "Exemplo: '108% do CDI' → 108.0. "
            "Use ESTE OU spread_pp, NUNCA ambos."
        ),
    )
    taxa_prefixada_pct: float | None = Field(
        None,
        description=(
            "Taxa nominal anual quando o título é prefixado. "
            "Exemplo: '12,5% a.a.' → 12.5."
        ),
    )

    prazo_meses: int | None = Field(
        None,
        description=(
            "Prazo total da emissão em meses. "
            "Exemplos: '7 anos' → 84; '10 anos' → 120; '36 meses' → 36."
        ),
    )
    ticket_minimo_brl: float | None = Field(
        None,
        description=(
            "Aplicação mínima por investidor, em reais. "
            "Exemplo: 'R$ 1.000,00' → 1000.0."
        ),
    )

    rating_emissao: str | None = Field(
        None,
        description=(
            "Rating da emissão (não do emissor). "
            "Exemplos: 'AAA(bra)', 'AA+.br'. "
            "Se houver múltiplos ratings, escolha o mais conservador."
        ),
    )
    rating_agencia: str | None = Field(
        None,
        description=(
            "Agência que atribuiu o rating: 'Fitch', 'S&P', \"Moody's\", "
            "'Liberum', 'Austin'."
        ),
    )

    coordenador_lider: str | None = Field(
        None,
        description="Nome do coordenador líder da oferta (banco ou corretora).",
    )
    coordenadores_demais: list[str] = Field(
        default_factory=list,
        description="Demais coordenadores listados na capa do prospecto.",
    )

    garantias_resumo: str | None = Field(
        None,
        max_length=500,
        description=(
            "Resumo livre (até 500 caracteres) das garantias reais e "
            "fidejussórias da emissão. Ex.: alienação fiduciária, fiança, "
            "aval, cessão fiduciária de recebíveis."
        ),
    )
    lastro_descricao: str | None = Field(
        None,
        max_length=500,
        description=(
            "Para CRI/CRA: descrição do lastro (devedor, setor, "
            "concentração). Para Debênture: deixe None."
        ),
    )

    # --- Auditabilidade ---
    pagina_da_taxa: int | None = Field(
        None,
        description=(
            "Página do PDF (1-indexada) em que aparece a taxa principal."
        ),
    )
    trecho_da_taxa: str | None = Field(
        None,
        max_length=300,
        description=(
            "Citação EXATA do PDF (até 300 caracteres) que contém a taxa. "
            "Não parafraseie."
        ),
    )


# ============================================================
# FII — emissão primária
# ============================================================

class TermosEmissaoFII(BaseModel):
    """Termos extraídos de um prospecto de emissão primária de FII."""

    taxa_administracao_anual_pct: float | None = Field(
        None,
        description=(
            "Taxa de administração anual contratual em %. "
            "Exemplo: '1,15% a.a.' → 1.15. "
            "NÃO confundir com taxa de gestão ou de performance."
        ),
    )
    segmento_prospecto: str | None = Field(
        None,
        description=(
            "Segmento declarado pelo administrador. "
            "Exemplos: 'Tijolo - Logística', 'Tijolo - Lajes Corporativas', "
            "'Recebíveis (CRI)', 'Fundo de Fundos', 'Híbrido'."
        ),
    )
    politica_distribuicao: str | None = Field(
        None,
        max_length=300,
        description=(
            "Política de distribuição de rendimentos (frequência + "
            "percentual mínimo). Ex.: 'mensal, 95% do lucro caixa semestral'."
        ),
    )

    ticket_minimo_brl: float | None = Field(
        None,
        description="Aplicação mínima por investidor em reais.",
    )
    custo_estruturacao_brl: float | None = Field(
        None,
        description="Custo total de estruturação em reais (absoluto).",
    )
    custo_distribuicao_brl: float | None = Field(
        None,
        description="Custo total de distribuição em reais (absoluto).",
    )

    coordenador_lider: str | None = Field(
        None, description="Coordenador líder da emissão."
    )
    coordenadores_demais: list[str] = Field(
        default_factory=list, description="Demais coordenadores."
    )

    # --- Auditabilidade ---
    pagina_da_taxa_adm: int | None = Field(
        None,
        description=(
            "Página do PDF (1-indexada) em que aparece a taxa de "
            "administração contratual."
        ),
    )
    trecho_da_taxa_adm: str | None = Field(
        None,
        max_length=300,
        description=(
            "Citação EXATA do trecho com a taxa de administração."
        ),
    )
