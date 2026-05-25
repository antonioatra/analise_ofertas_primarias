"""Mocks Python — espelho de `src/data/mockData.ts`.

Permite ao backend operar com dados realistas antes do pipeline de ingestão real.
Mesmas instituições, tipos de ativo e ordens de grandeza do mock TypeScript.
"""
from __future__ import annotations

import random
from datetime import date, timedelta

from .math_engine import calcular_premio_bps, calcular_urgency_score
from .models import (
    Anomalia,
    CenarioMacro,
    Distribuidor,
    EventoMacro,
    Lastro,
    Oferta,
    OfertaRV,
    PontoCurvaDI,
    Termometro,
    TipoOferta,
    Trend,
    XAIDriver,
)

# ============================================================
# Catálogos
# ============================================================

DISTRIBUIDORES_BASE: list[list[Distribuidor]] = [
    ["BTG"], ["XP"], ["BTG", "XP"],
    ["Itaú"], ["Bradesco"], ["Inter"],
    ["BTG", "XP", "Itaú"], ["BTG", "Bradesco"],
]

EMISSORES: dict[TipoOferta, list[str]] = {
    "Debênture": ["Eletrobras", "Vale", "Petrobras", "Sabesp", "Klabin", "Ambev"],
    "Debênture Incentivada": ["Eletrobras", "CCR", "Engie Brasil", "Taesa", "Eneva", "Equatorial"],
    "CRI": ["Multiplan", "JHSF", "Iguatemi", "Cyrela", "BR Properties", "Helbor"],
    "CRA": ["Suzano", "JBS", "Marfrig", "Raízen", "BRF", "Cosan"],
    "CDB": ["BTG Pactual", "XP", "Itaú Unibanco", "Bradesco", "Banco Inter"],
    "LCI": ["BTG Pactual", "XP", "Itaú Unibanco", "Bradesco", "Banco Inter"],
    "LCA": ["BTG Pactual", "XP", "Itaú Unibanco", "Bradesco", "Banco Inter"],
    "LF": ["BTG Pactual", "Itaú Unibanco", "Bradesco"],
}

PRODUTOS = [
    {"tipo": "Debênture", "indexador": "IPCA+", "min": 6.5, "max": 8.5, "uni": "%"},
    {"tipo": "Debênture", "indexador": "CDI", "min": 105, "max": 130, "uni": "% CDI"},
    {"tipo": "Debênture Incentivada", "indexador": "IPCA+", "min": 5.8, "max": 7.5, "uni": "%"},
    {"tipo": "CRI", "indexador": "IPCA+", "min": 6.5, "max": 8.0, "uni": "%"},
    {"tipo": "CRI", "indexador": "CDI", "min": 100, "max": 125, "uni": "% CDI"},
    {"tipo": "CRA", "indexador": "IPCA+", "min": 6.0, "max": 7.8, "uni": "%"},
    {"tipo": "CRA", "indexador": "CDI", "min": 100, "max": 122, "uni": "% CDI"},
    {"tipo": "CDB", "indexador": "Prefixado", "min": 12.0, "max": 16.5, "uni": "%"},
    {"tipo": "CDB", "indexador": "CDI", "min": 100, "max": 130, "uni": "% CDI"},
    {"tipo": "CDB", "indexador": "IPCA+", "min": 5.5, "max": 8.5, "uni": "%"},
    {"tipo": "LCI", "indexador": "CDI", "min": 88, "max": 102, "uni": "% CDI"},
    {"tipo": "LCA", "indexador": "CDI", "min": 85, "max": 100, "uni": "% CDI"},
    {"tipo": "LF", "indexador": "CDI", "min": 95, "max": 110, "uni": "% CDI"},
]

PRAZOS = [
    {"d": 90, "lbl": "3 Meses", "m": 3},
    {"d": 180, "lbl": "6 Meses", "m": 6},
    {"d": 360, "lbl": "1 Ano", "m": 12},
    {"d": 720, "lbl": "2 Anos", "m": 24},
    {"d": 1080, "lbl": "3 Anos", "m": 36},
    {"d": 1800, "lbl": "5 Anos", "m": 60},
    {"d": 2520, "lbl": "7 Anos", "m": 84},
]

SETORES_LASTRO = {
    "CRI": ["Imobiliário Residencial", "Imobiliário Comercial", "Shopping Centers", "Logística"],
    "CRA": ["Papel & Celulose", "Frigoríficos", "Etanol/Açúcar", "Grãos", "Aves & Suínos"],
}

RATINGS = ["AAA", "AA+", "AA", "AA-", "A+", "A", "BBB+", "BBB"]


# ============================================================
# Helpers
# ============================================================

def _gerar_lastro(rng: random.Random, tipo: TipoOferta, devedor: str) -> Lastro | None:
    if tipo not in ("CRI", "CRA"):
        return None
    setores = SETORES_LASTRO[tipo]
    setor = rng.choice(setores)
    concentracao = 100.0 if rng.random() > 0.6 else round(60 + rng.random() * 35, 0)
    rating_lastro = rng.choice(RATINGS)
    quality_score = round(50 + rng.random() * 45, 0)
    if concentracao == 100:
        explicacao = (
            f"Devedor único ({devedor}). Concentração total — risco idiossincrático "
            f"elevado, compensado pelo rating {rating_lastro}."
        )
    else:
        explicacao = f"Pool diversificado liderado por {devedor} ({concentracao:.0f}%). Setor {setor}."
    return Lastro(
        devedor_principal=devedor,
        concentracao_pct=concentracao,
        setor=setor,
        rating_lastro=rating_lastro,
        quality_score=quality_score,
        explicacao=explicacao,
    )


# ============================================================
# Geração
# ============================================================

def gerar_cenario_macro() -> CenarioMacro:
    """Snapshot macro determinístico (não usa random)."""
    return CenarioMacro(
        termometro=Termometro(
            selic_atual=14.75,
            selic_projecao_12m=13.50,
            ipca_12m=4.87,
            ipca_projecao=4.50,
            dolar=5.68,
            ibovespa="134.250",
            ibovespa_delta=1.2,
            resumo_ia=(
                "Curva DI sinaliza expectativa de manutenção da SELIC no próximo COPOM. "
                "Janela favorável para debêntures incentivadas longas e CRI/CRA com "
                "lastro defensivo. CDB primário pressionado pela captação ampla nas "
                "plataformas BTG e XP."
            ),
        ),
        trends=[
            Trend(
                icone="🏛️",
                categoria="Debêntures Incentivadas",
                variacao_48h=0.12,
                resumo="Onda de emissões IPCA+ pressiona prêmios para cima (Lei 12.431).",
                sparkline=[6.20, 6.25, 6.30, 6.32, 6.35, 6.38, 6.42],
            ),
            Trend(
                icone="🏗️",
                categoria="CRI / CRA",
                variacao_48h=-0.08,
                resumo="Compressão de spread frente ao secundário; lastros defensivos em alta.",
                sparkline=[6.95, 6.92, 6.88, 6.85, 6.82, 6.80, 6.82],
            ),
            Trend(
                icone="🏦",
                categoria="CDB Pré · BTG/XP",
                variacao_48h=0.05,
                resumo="Captação primária estável; spread amplo na ponta longa.",
                sparkline=[12.30, 12.35, 12.40, 12.42, 12.45, 12.45, 12.50],
            ),
            Trend(
                icone="🏠",
                categoria="LCI / LCA",
                variacao_48h=0.0,
                resumo="Disponibilidade restrita; isenção mantém demanda firme.",
                sparkline=[9.90, 9.95, 9.95, 10.00, 9.98, 9.95, 9.95],
            ),
        ],
        anomalias=[
            Anomalia(
                instituicao="Eletrobras (BTG · XP)",
                produto="Debênture Incentivada · 7y",
                taxa_display="IPCA+ 6.20%",
                descricao="-45 bps abaixo do par do setor (campanha de captação)",
                severidade="alto",
            ),
            Anomalia(
                instituicao="Suzano (BTG)",
                produto="CRA · 5y",
                taxa_display="CDI + 1.8%",
                descricao="Anomalia de liquidez no secundário puxou spread",
                severidade="medio",
            ),
            Anomalia(
                instituicao="Multiplan (XP)",
                produto="CRI · 8y",
                taxa_display="IPCA+ 7.30%",
                descricao="Spread elevado vs setor imobiliário comparável",
                severidade="alto",
            ),
        ],
        eventos_proximos=[
            EventoMacro(data=date(2026, 5, 8), nome="Reunião institucional do projeto", relevancia="alta"),
            EventoMacro(data=date(2026, 5, 9), nome="Divulgação IPCA Abril (IBGE)", relevancia="alta"),
            EventoMacro(data=date(2026, 5, 12), nome="COPOM (decisão SELIC)", relevancia="alta"),
            EventoMacro(data=date(2026, 5, 14), nome="Leilão LFT/NTN-B (Tesouro)", relevancia="media"),
        ],
    )


def gerar_curva_di() -> list[PontoCurvaDI]:
    dados = [
        ("DI1F25", 14.68, 14.50, 13.90),
        ("DI1J25", 14.65, 14.45, 13.80),
        ("DI1F26", 14.40, 14.20, 13.40),
        ("DI1F27", 13.90, 13.80, 12.90),
        ("DI1F28", 13.50, 13.50, 12.60),
        ("DI1F29", 13.20, 13.30, 12.50),
        ("DI1F31", 12.80, 13.00, 12.40),
        ("DI1F33", 12.75, 12.95, 12.35),
    ]
    return [
        PontoCurvaDI(contrato=c, hoje=h, **{"30d_atras": d30, "90d_atras": d90})
        for c, h, d30, d90 in dados
    ]


def gerar_ofertas_mercado(
    n: int = 280,
    seed: int | None = None,
    hoje: date | None = None,
) -> list[Oferta]:
    """Gera lista de ofertas primárias mockadas.

    Use `seed` para reprodutibilidade em testes.
    """
    rng = random.Random(seed)
    base = hoje or date.today()
    ofertas: list[Oferta] = []

    for i in range(n):
        produto = rng.choice(PRODUTOS)
        tipo: TipoOferta = produto["tipo"]
        emissor = rng.choice(EMISSORES[tipo])
        distribuidor = list(rng.choice(DISTRIBUIDORES_BASE))
        taxa = produto["min"] + rng.random() * (produto["max"] - produto["min"])

        is_quente = rng.random() > 0.78
        is_fria = rng.random() > 0.85
        if is_quente:
            score = rng.randint(85, 100)
            veredito = "Quente"
        elif is_fria:
            score = rng.randint(20, 50)
            veredito = "Fria"
        else:
            score = rng.randint(50, 85)
            veredito = "Morna"

        prazo = rng.choice(PRAZOS)
        dias_restantes = rng.randint(1, 14)
        janela_fim = base + timedelta(days=dias_restantes)
        janela_inicio = base - timedelta(days=rng.randint(0, 5))
        urgency = calcular_urgency_score(janela_fim, score, hoje=base)

        tem_secundario = tipo in ("Debênture", "Debênture Incentivada", "CRI", "CRA")
        if tem_secundario:
            taxa_secundario = round(taxa + (rng.random() - 0.5) * 0.8, 2)
            premio_bps = calcular_premio_bps(taxa, taxa_secundario)
        else:
            taxa_secundario = None
            premio_bps = None

        produto_display = "Debênture Inc." if tipo == "Debênture Incentivada" else tipo

        ofertas.append(Oferta(
            id=f"OF-{1000 + i}",
            instituicao=emissor,
            emissor=emissor,
            distribuidor=distribuidor,
            produto=produto_display,
            tipo=tipo,
            indexador=produto["indexador"],
            taxa=round(taxa, 2),
            unidade=produto["uni"],
            prazo_dias=prazo["d"],
            prazo_label=prazo["lbl"],
            prazo_meses=prazo["m"],
            perfil_risco=("Arrojado" if score > 80 else "Moderado" if score > 50 else "Conservador"),
            rating=rng.choice(RATINGS),
            spread_vs_media=round(rng.random() * 4 - 2, 2),
            delta_24h=round(rng.random() * 1 - 0.5, 2),
            score_oportunidade=score,
            veredito=veredito,
            validade_horas=dias_restantes * 24,
            janela_inicio=janela_inicio,
            janela_fim=janela_fim,
            urgency_score=urgency,
            lastro=_gerar_lastro(rng, tipo, emissor),
            taxa_secundario=taxa_secundario,
            premio_bps=premio_bps,
            valor_minimo=rng.choice([1000.0, 5000.0, 10000.0, 50000.0]),
        ))

    # Garante destaque de anomalia na primeira posição (após sort por score)
    ofertas[0] = ofertas[0].model_copy(update={
        "instituicao": "Eletrobras",
        "emissor": "Eletrobras",
        "distribuidor": ["BTG", "XP"],
        "produto": "Debênture Inc.",
        "tipo": "Debênture Incentivada",
        "indexador": "IPCA+",
        "taxa": 6.20,
        "unidade": "%",
        "prazo_label": "7 Anos",
        "prazo_dias": 2520,
        "prazo_meses": 84,
        "perfil_risco": "Moderado",
        "rating": "AA-",
        "spread_vs_media": -0.45,
        "delta_24h": 0.12,
        "score_oportunidade": 95.0,
        "veredito": "Quente",
        "urgency_score": 87.0,
        "janela_inicio": base - timedelta(days=2),
        "janela_fim": base + timedelta(days=3),
        "validade_horas": 72,
        "lastro": None,
        "taxa_secundario": 5.80,
        "premio_bps": 40,
        "valor_minimo": 1000.0,
    })

    return sorted(ofertas, key=lambda o: o.score_oportunidade, reverse=True)


# ============================================================
# Síntese e XAI
# ============================================================

def gerar_sintetica_llm(emissor: str, taxa: float, veredito: str) -> str:
    """Stub de síntese LLM — em produção vem do `synthesizer` agent."""
    if veredito == "Quente":
        return (
            f"Oportunidade atípica gerada por janela de captação da {emissor}. "
            f"A taxa de {taxa:.2f}% encontra-se acima da média do segmento. "
            "A análise XAI atribui o prêmio principalmente à curva DI base + spread "
            "de crédito; a isenção de IR (Lei 12.431, quando aplicável) compensa "
            "parcialmente o prêmio de prazo. Sem deterioração de balanço do emissor — "
            "caracteriza prêmio de escassez no canal primário."
        )
    if veredito == "Morna":
        return (
            f"Oferta em linha com o mercado. O prêmio atual da {emissor} reflete a "
            "precificação padrão da curva forward. Não há distorções claras na "
            "composição XAI; primário e secundário convergem dentro de ±10 bps. "
            "Recomendação neutra."
        )
    return (
        f"Cuidado: custo de oportunidade alto. A taxa ofertada pela {emissor} está "
        "inferior à curva DI precificada para o mesmo vértice. Comparada ao secundário, "
        "esta primária está com ágio relevante. Composição XAI mostra prêmio de prazo "
        "subdimensionado."
    )


def gerar_historico_oferta_stub(
    taxa_atual: float,
    meses: int = 12,
    seed: int | None = None,
) -> list[dict]:
    """Stub de histórico 12m. v1 lerá do Postgres (tabela `historico_taxas`)."""
    rng = random.Random(seed)
    nomes_meses = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
    hoje = date.today()
    taxa = taxa_atual
    dados: list[dict] = []
    for i in range(meses):
        ano = hoje.year - (1 if hoje.month - (meses - 1 - i) <= 0 else 0)
        mes_idx = (hoje.month - (meses - 1 - i) - 1) % 12
        nome = nomes_meses[mes_idx]
        dados.append({"mes": f"{nome}/{str(ano)[2:]}", "taxa": round(taxa, 2)})
        taxa += (rng.random() - 0.5) * 0.3
    return dados


def gerar_xai_drivers(taxa_final: float, base_curva: float = 11.20) -> list[XAIDriver]:
    """Stub de waterfall XAI — em produção vem do SHAP do opportunity_scorer."""
    diff = taxa_final - base_curva
    macro = round(diff * 0.4, 2)
    liquidez = round(diff * 0.35, 2)
    institucional = round(diff * 0.25, 2)

    return [
        XAIDriver(
            fator="Curva Base (DI Vértice)",
            impacto=base_curva,
            tipo="base",
            explicacao="Taxa risk-free no vértice equivalente da curva DI futura.",
        ),
        XAIDriver(
            fator="Prêmio Risco Macro",
            impacto=macro,
            tipo="adicao" if macro > 0 else "subtracao",
            explicacao="Prêmio exigido pela incerteza macro (SELIC, inflação, fiscal).",
        ),
        XAIDriver(
            fator="Prêmio Liquidez",
            impacto=liquidez,
            tipo="adicao" if liquidez > 0 else "subtracao",
            explicacao="Compensação por menor liquidez no secundário relativo.",
        ),
        XAIDriver(
            fator="Spread Institucional",
            impacto=institucional,
            tipo="adicao" if institucional > 0 else "subtracao",
            explicacao="Spread de crédito específico do emissor ajustado por rating e setor.",
        ),
    ]


# ============================================================
# Renda Variável — fallback quando CVM/BRAPI offline
# ============================================================

def gerar_ofertas_rv_mock() -> list[OfertaRV]:
    """6 ofertas RV fictícias (4 follow-on, 1 IPO, 1 BDR) cobrindo BTG/XP/Itaú/Bradesco."""
    hoje = date.today()

    def fut(d: int) -> date:
        return hoje + timedelta(days=d)

    return [
        OfertaRV(
            id="RV-001",
            emissor="CSN Mineração S.A.",
            cnpj="08.902.291/0001-15",
            ticker="CMIN3",
            tipo_valor_mobiliario="Ações",
            tipo_oferta="Follow-on",
            setor="Mineração",
            coordenador_lider="BTG Pactual",
            numero_acoes_ofertadas=250_000_000,
            preco_minimo=5.20,
            preco_maximo=6.40,
            valor_total_ofertado=1_450_000_000,
            valor_minimo_aplicacao=1000,
            data_inicio=fut(-3),
            data_fim=fut(7),
            data_liquidacao=fut(11),
            status="Em distribuição",
            cotacao_atual=5.78,
            delta_24h_pct=1.4,
            volume_dia=18_420_000,
            market_cap=31_500_000_000,
            minima_dia=5.65,
            maxima_dia=5.84,
            listada=True,
            fonte="mock",
        ),
        OfertaRV(
            id="RV-002",
            emissor="Raízen Energia S.A.",
            cnpj="08.070.508/0001-78",
            ticker="RAIZ4",
            tipo_valor_mobiliario="Ações",
            tipo_oferta="Follow-on",
            setor="Energia (Bioenergia)",
            coordenador_lider="Itaú BBA",
            numero_acoes_ofertadas=180_000_000,
            preco_minimo=2.40,
            preco_maximo=3.10,
            preco_definido=2.85,
            valor_total_ofertado=513_000_000,
            valor_minimo_aplicacao=3000,
            data_inicio=fut(-5),
            data_fim=fut(2),
            data_liquidacao=fut(6),
            status="Em distribuição",
            cotacao_atual=2.91,
            delta_24h_pct=-0.7,
            volume_dia=12_300_000,
            market_cap=9_800_000_000,
            minima_dia=2.86,
            maxima_dia=2.95,
            listada=True,
            fonte="mock",
        ),
        OfertaRV(
            id="RV-003",
            emissor="Hapvida Participações",
            cnpj="05.197.443/0001-38",
            ticker="HAPV3",
            tipo_valor_mobiliario="Ações",
            tipo_oferta="Follow-on",
            setor="Saúde",
            coordenador_lider="XP Investimentos",
            numero_acoes_ofertadas=320_000_000,
            preco_minimo=3.10,
            preco_maximo=3.80,
            valor_total_ofertado=1_104_000_000,
            valor_minimo_aplicacao=1000,
            data_inicio=fut(0),
            data_fim=fut(10),
            data_liquidacao=fut(14),
            status="Em distribuição",
            cotacao_atual=3.52,
            delta_24h_pct=0.3,
            volume_dia=45_700_000,
            market_cap=24_200_000_000,
            minima_dia=3.48,
            maxima_dia=3.59,
            listada=True,
            fonte="mock",
        ),
        OfertaRV(
            id="RV-004",
            emissor="Cosan Logística S.A.",
            cnpj="17.346.997/0001-39",
            ticker=None,
            tipo_valor_mobiliario="Ações",
            tipo_oferta="IPO",
            setor="Logística",
            coordenador_lider="BTG Pactual",
            numero_acoes_ofertadas=100_000_000,
            preco_minimo=18.00,
            preco_maximo=23.00,
            valor_total_ofertado=2_050_000_000,
            valor_minimo_aplicacao=5000,
            data_inicio=fut(2),
            data_fim=fut(12),
            data_liquidacao=fut(16),
            status="Em análise (Bookbuilding)",
            listada=False,
            fonte="mock",
        ),
        OfertaRV(
            id="RV-005",
            emissor="Rede D'Or São Luiz",
            cnpj="06.047.087/0001-39",
            ticker="RDOR3",
            tipo_valor_mobiliario="Ações",
            tipo_oferta="Follow-on",
            setor="Saúde",
            coordenador_lider="Bradesco BBI",
            numero_acoes_ofertadas=80_000_000,
            preco_minimo=28.00,
            preco_maximo=32.00,
            preco_definido=30.00,
            valor_total_ofertado=2_400_000_000,
            valor_minimo_aplicacao=1000,
            data_inicio=fut(-7),
            data_fim=fut(-1),
            data_liquidacao=fut(3),
            status="Encerrada",
            cotacao_atual=30.45,
            delta_24h_pct=1.5,
            volume_dia=8_900_000,
            market_cap=67_000_000_000,
            minima_dia=30.10,
            maxima_dia=30.78,
            listada=True,
            fonte="mock",
        ),
        OfertaRV(
            id="RV-006",
            emissor="NuBank Holdings (BDR)",
            cnpj="18.236.120/0001-58",
            ticker="NUBR33",
            tipo_valor_mobiliario="BDR",
            tipo_oferta="Listagem BDR",
            setor="Serviços Financeiros",
            coordenador_lider="BTG Pactual",
            numero_acoes_ofertadas=50_000_000,
            preco_minimo=7.50,
            preco_maximo=9.20,
            valor_total_ofertado=420_000_000,
            valor_minimo_aplicacao=1000,
            data_inicio=fut(-1),
            data_fim=fut(8),
            data_liquidacao=fut(12),
            status="Em distribuição",
            cotacao_atual=8.40,
            delta_24h_pct=2.1,
            volume_dia=32_000_000,
            market_cap=39_500_000_000,
            minima_dia=8.22,
            maxima_dia=8.51,
            listada=True,
            fonte="mock",
        ),
    ]
