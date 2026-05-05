"""Motor matemático financeiro — funções determinísticas.

Single Source of Truth para conversões de taxa, prazo e cálculo de prêmios.
Sem I/O, sem estado global. Cada função é unitariamente testável.

Convenções:
- Taxas anuais sempre em % a.a. (não decimal). Ex: 11.20 e não 0.1120.
- TEA = Taxa Efetiva Anual em base 252 (dias úteis), padrão do mercado BR.
- bps = basis points (1 bp = 0.01%).
"""
from __future__ import annotations

from datetime import date

# Fator anual padrão para conversão DU ↔ DC no mercado brasileiro
DIAS_UTEIS_ANO = 252
DIAS_CORRIDOS_ANO = 365

# Códigos de mês para vértices DI da B3 (CME-style: F=jan, ..., Z=dez,
# pulando letras ambíguas).
MESES_DI = {
    1: "F", 2: "G", 3: "H", 4: "J", 5: "K", 6: "M",
    7: "N", 8: "Q", 9: "U", 10: "V", 11: "X", 12: "Z",
}


# ============================================================
# Conversões para Taxa Efetiva Anual (TEA)
# ============================================================

def cdi_pct_para_tea(taxa_pct_cdi: float, cdi_anual: float = 10.50) -> float:
    """Converte taxa expressa em % do CDI (ex: 110% CDI) para TEA.

    >>> cdi_pct_para_tea(110.0, cdi_anual=10.5)
    11.55
    """
    return round(cdi_anual * taxa_pct_cdi / 100.0, 4)


def cdi_spread_para_tea(spread_anual: float, cdi_anual: float = 10.50) -> float:
    """Converte CDI + spread (ex: CDI + 1.8%) para TEA.

    A composição correta no padrão ANBIMA é (1+CDI)*(1+spread)-1, mas no
    varejo se aplica a aproximação aditiva: TEA ≈ CDI + spread. Mantemos
    a aproximação por consistência com o mercado.

    >>> cdi_spread_para_tea(1.8, cdi_anual=10.5)
    12.3
    """
    return round(cdi_anual + spread_anual, 4)


def ipca_para_tea(taxa_real_anual: float, ipca_anual: float = 4.50) -> float:
    """Converte IPCA + taxa real (ex: IPCA + 6.2%) para TEA nominal.

    Composição multiplicativa correta:
        (1 + real) * (1 + ipca) - 1

    >>> ipca_para_tea(6.20, ipca_anual=4.50)
    10.979
    """
    real = taxa_real_anual / 100.0
    ipca = ipca_anual / 100.0
    nominal = (1 + real) * (1 + ipca) - 1
    return round(nominal * 100, 4)


def pre_para_tea(taxa_anual: float) -> float:
    """Pré-fixada já é TEA por definição. Identidade explícita para legibilidade.

    >>> pre_para_tea(13.50)
    13.5
    """
    return round(taxa_anual, 4)


def to_tea(
    indexador: str,
    taxa: float,
    *,
    cdi_anual: float = 10.50,
    ipca_anual: float = 4.50,
) -> float:
    """Dispatcher: converte qualquer indexador para TEA nominal.

    Convenção:
    - "Prefixado": taxa já é TEA.
    - "CDI": taxa em % do CDI (ex: 110.0). Para CDI+spread, use cdi_spread_para_tea direto.
    - "IPCA+": taxa é o spread real sobre IPCA.

    >>> to_tea("Prefixado", 13.5)
    13.5
    >>> to_tea("CDI", 110.0, cdi_anual=10.5)
    11.55
    >>> to_tea("IPCA+", 6.2, ipca_anual=4.5)
    10.979
    """
    if indexador == "Prefixado":
        return pre_para_tea(taxa)
    if indexador == "CDI":
        return cdi_pct_para_tea(taxa, cdi_anual=cdi_anual)
    if indexador == "IPCA+":
        return ipca_para_tea(taxa, ipca_anual=ipca_anual)
    raise ValueError(f"Indexador desconhecido: {indexador}")


# ============================================================
# Conversões de Prazo
# ============================================================

def dias_corridos_para_uteis(dc: int) -> int:
    """Aproximação determinística usando 252/365.

    Para precisão de mercado, integrar com ANBIMA calendar via bizdays.

    >>> dias_corridos_para_uteis(365)
    252
    >>> dias_corridos_para_uteis(180)
    124
    """
    return round(dc * DIAS_UTEIS_ANO / DIAS_CORRIDOS_ANO)


def dias_uteis_para_corridos(du: int) -> int:
    """Aproximação inversa.

    >>> dias_uteis_para_corridos(252)
    365
    """
    return round(du * DIAS_CORRIDOS_ANO / DIAS_UTEIS_ANO)


def normalizar_prazo_label(prazo_dias: int) -> str:
    """Devolve label canônico de prazo para exibição na UI.

    >>> normalizar_prazo_label(90)
    '3 Meses'
    >>> normalizar_prazo_label(2520)
    '7 Anos'
    """
    if prazo_dias <= 90:
        return "3 Meses"
    if prazo_dias <= 180:
        return "6 Meses"
    if prazo_dias <= 360:
        return "1 Ano"
    if prazo_dias <= 720:
        return "2 Anos"
    if prazo_dias <= 1080:
        return "3 Anos"
    if prazo_dias <= 1800:
        return "5 Anos"
    if prazo_dias <= 2520:
        return "7 Anos"
    return "+7 Anos"


# ============================================================
# Vértices DI (B3)
# ============================================================

def vertice_di_por_data(data_vencimento: date) -> str:
    """Devolve o código do contrato DI futuro mais próximo.

    Padrão B3: DI1<MES_LETRA><ANO_2D>. Ex: DI1F26 = janeiro/2026.

    >>> vertice_di_por_data(date(2026, 1, 15))
    'DI1F26'
    >>> vertice_di_por_data(date(2027, 6, 30))
    'DI1M27'
    """
    letra = MESES_DI[data_vencimento.month]
    ano = data_vencimento.year % 100
    return f"DI1{letra}{ano:02d}"


def vertice_di_por_prazo_meses(meses: int, hoje: date | None = None) -> str:
    """Devolve o vértice DI futuro a `meses` da data atual.

    >>> vertice_di_por_prazo_meses(12, hoje=date(2026, 5, 4))
    'DI1K27'
    """
    base = hoje or date.today()
    ano = base.year + (base.month - 1 + meses) // 12
    mes = (base.month - 1 + meses) % 12 + 1
    return vertice_di_por_data(date(ano, mes, 1))


# ============================================================
# Spreads e prêmios
# ============================================================

def calcular_spread(taxa_oferta: float, taxa_referencia: float) -> float:
    """Diferença simples entre taxa ofertada e referência (em pontos percentuais).

    Positivo = oferta paga mais que referência.

    >>> calcular_spread(13.5, 11.2)
    2.3
    """
    return round(taxa_oferta - taxa_referencia, 4)


def calcular_premio_bps(taxa_primario: float, taxa_secundario: float) -> int:
    """Diferencial 2 — Primário ↔ Secundário em basis points.

    Positivo: primária paga ágio (investidor leva mais que no secundário).
    Negativo: primária está com desconto vs secundário (investidor paga ágio).

    >>> calcular_premio_bps(6.20, 5.80)
    40
    >>> calcular_premio_bps(13.0, 13.5)
    -50
    """
    return round((taxa_primario - taxa_secundario) * 100)


# ============================================================
# Janela de Reserva (Diferencial 3)
# ============================================================

def calcular_urgency_score(
    janela_fim: date,
    score_oportunidade: float,
    *,
    hoje: date | None = None,
    janela_max_dias: int = 14,
) -> float:
    """Combina urgência temporal com qualidade da oferta.

    Fórmula:
        urgencia_tempo = max(0, 100 - dias_restantes * (100 / janela_max_dias))
        urgency = 0.5 * urgencia_tempo + 0.5 * score_oportunidade

    >>> calcular_urgency_score(date(2026, 5, 8), 90, hoje=date(2026, 5, 4))
    80.7
    >>> calcular_urgency_score(date(2026, 5, 5), 90, hoje=date(2026, 5, 4))
    91.4
    """
    base = hoje or date.today()
    dias_restantes = max(0, (janela_fim - base).days)
    urgencia_tempo = max(0.0, 100.0 - dias_restantes * (100.0 / janela_max_dias))
    score = 0.5 * urgencia_tempo + 0.5 * score_oportunidade
    return round(min(100.0, score), 1)
