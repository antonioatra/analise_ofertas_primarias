"""rv_tool — LangChain @tool de lookup em ofertas primárias de RV.

Fonte: CVM Resolução 160 (mesmo dataset das ofertas RF) via
`fetch_ofertas_rv_cvm`, com enriquecimentos do prospecto preliminar
(D22h §6.1) quando há extração `status='OK'` no DB: preço, lockup,
diluição, lote suplementar/adicional, destinação dos recursos.

Diferença do `screener_tool`: aquele filtra por tipo/distribuidor/indexador
(RF), este faz lookup por emissor/ticker/coordenador (RV — universo
pequeno, dezenas/ano).
"""
from __future__ import annotations

from typing import Any

from langchain_core.tools import tool

from backend.core.models import OfertaRV


def _formatar_oferta_rv(o: OfertaRV) -> str:
    """Render compacto e LLM-friendly de uma oferta de RV.

    Rotulação explícita pra evitar que o LLM confunda:
      - `faixa book` (bookbuilding, R$/ação) ≠ `mkt secundário` (BRAPI, cotação D-1)
      - `volume da oferta` (R$ total) ≠ `preço`
      - datas vêm como "registro" (data_inicio) e "encerramento previsto" (data_fim)
        com ano explícito pra LLM não inventar período.
    """
    partes: list[str] = [f"- [{o.id}] {o.emissor}"]
    if o.ticker:
        partes.append(f"({o.ticker})")
    partes.append(f"· {o.tipo_oferta}")
    if o.setor:
        partes.append(f"· setor: {o.setor}")

    base = " ".join(partes)
    detalhes: list[str] = []
    if o.valor_total_ofertado:
        v = o.valor_total_ofertado
        vol = f"R$ {v/1e9:.2f} bi" if v >= 1e9 else f"R$ {v/1e6:.0f} mi"
        detalhes.append(f"volume da oferta {vol}")
    # Faixa indicativa do bookbuilding (R$/ação) — não confundir com cotação.
    if o.preco_minimo is not None and o.preco_maximo is not None:
        detalhes.append(f"faixa book R$ {o.preco_minimo:.2f}–{o.preco_maximo:.2f}/ação")
    elif o.preco_definido is not None:
        detalhes.append(f"preço fixado R$ {o.preco_definido:.2f}/ação")
    if o.coordenador_canonico or o.coordenador_lider:
        detalhes.append(f"líder {o.coordenador_canonico or o.coordenador_lider}")
    if o.natureza_oferta:
        detalhes.append(f"natureza: {o.natureza_oferta}")
    if o.lockup_meses is not None:
        detalhes.append(f"lock-up {o.lockup_meses}m")
    if o.free_float_pos_pct is not None:
        detalhes.append(f"free float pós {o.free_float_pos_pct:.1f}%")
    if o.lote_suplementar_pct is not None:
        detalhes.append(f"greenshoe {o.lote_suplementar_pct:.0f}%")
    # Cotação secundária do BRAPI (preço de mercado D-1, NÃO faixa do book).
    if o.cotacao_atual is not None:
        detalhes.append(f"mkt secundário R$ {o.cotacao_atual:.2f}/ação (D-1, BRAPI)")
    # Datas oficiais R160 — ano explícito pra LLM não inventar período.
    if o.data_inicio:
        detalhes.append(f"registro {o.data_inicio.isoformat()}")
    if o.data_fim:
        detalhes.append(f"encerramento previsto {o.data_fim.isoformat()}")
    detalhes.append(f"status: {o.status}")

    selo_termos = ""
    if o.termos_pagina is not None or o.termos_trecho:
        pg = f", pg {o.termos_pagina}" if o.termos_pagina else ""
        selo_termos = f" (✔ prospecto{pg})"

    if o.destinacao_recursos:
        trecho = o.destinacao_recursos
        if len(trecho) > 200:
            trecho = trecho[:200] + "…"
        detalhes.append(f'destinação: "{trecho}"')

    return base + selo_termos + " | " + " · ".join(detalhes)


def _ofertas_rv_live() -> list[OfertaRV]:
    """Importa lazy o `_achar_oferta_rv` pra reusar a lista enriquecida.

    Em vez de chamar `fetch_ofertas_rv_cvm` cru, reusa o caminho do
    backend (com `_enriquecer_com_brapi`, `_enriquecer_com_cnae`,
    `_enriquecer_com_prospecto_rv`) — mesmo conteúdo da tela
    `/renda-variavel`. Evita divergência de campos.
    """
    from backend.api.main import (
        _enriquecer_com_brapi,
        _enriquecer_com_cnae,
        _enriquecer_com_prospecto_rv,
    )
    from backend.ingestion.connectors.cvm import fetch_ofertas_rv_cvm

    ofs = fetch_ofertas_rv_cvm(apenas_em_distribuicao=False, limit=200)
    if not ofs:
        return []
    return _enriquecer_com_prospecto_rv(_enriquecer_com_cnae(_enriquecer_com_brapi(ofs)))


@tool
def rv_tool(
    emissor: str | None = None,
    ticker: str | None = None,
    coordenador: str | None = None,
    tipo_oferta: str | None = None,
    apenas_em_distribuicao: bool = False,
    limit: int = 5,
) -> str:
    """Busca ofertas primárias de Renda Variável (IPO/Follow-on/Re-IPO/BDR).

    Args:
        emissor: nome ou parte do nome do emissor (case-insensitive). Ex: "VITRU", "AZUL".
        ticker: ticker B3 (ex: "VTRU3", "AZUL4"). Útil pra empresas listadas.
        coordenador: nome do coordenador líder (ex: "BTG", "Itaú BBA", "XP").
        tipo_oferta: "IPO" | "Follow-on" | "Re-IPO" | "BDR".
        apenas_em_distribuicao: se True, filtra só ofertas com status "Em distribuição".
        limit: máximo de ofertas no resultado (padrão 5).

    Returns:
        Texto estruturado das ofertas que casam. Marca `(✔ prospecto)` quando
        os campos do prospecto preliminar (preço, lockup, diluição,
        destinação) foram extraídos via pipeline D22h §6.1; ausência do selo
        = oferta com estrutura R160 apenas. Cite a origem ao recomendar.
    """
    try:
        ofertas = _ofertas_rv_live()
    except Exception as exc:  # noqa: BLE001
        return f"Não consegui consultar a CVM RV agora ({exc})."
    if not ofertas:
        return "CVM Resolução 160 (RV) indisponível ou sem ofertas no momento."

    resultado = list(ofertas)
    if emissor:
        e = emissor.strip().lower()
        resultado = [o for o in resultado if e in (o.emissor or "").lower()]
    if ticker:
        t = ticker.strip().upper()
        resultado = [o for o in resultado if (o.ticker or "").upper() == t]
    if coordenador:
        c = coordenador.strip().lower()
        resultado = [
            o for o in resultado
            if c in (o.coordenador_canonico or o.coordenador_lider or "").lower()
        ]
    if tipo_oferta:
        t = tipo_oferta.strip().lower()
        resultado = [o for o in resultado if t in (o.tipo_oferta or "").lower()]
    if apenas_em_distribuicao:
        resultado = [o for o in resultado if "distribu" in (o.status or "").lower()]

    if not resultado:
        return (
            "Nenhuma oferta RV corresponde aos filtros. "
            f"Universo total CVM R160 RV: {len(ofertas)} ofertas (24m)."
        )

    top = resultado[:limit]
    header = f"{len(top)} oferta(s) RV encontrada(s) (de {len(resultado)} no filtro):"
    linhas = [_formatar_oferta_rv(o) for o in top]
    return "\n".join([header, *linhas])


# Tickers B3 são 4 letras + 1-2 dígitos (PETR4, VTRU3, MGLU3, ITSA4).
import re as _re

TICKER_PATTERN = _re.compile(r"\b([A-Z]{4}\d{1,2})\b")


def rv_args_from_query(query: str) -> dict[str, Any]:
    """Extrai filtros heurísticos da pergunta para o `rv_tool`.

    Heurística simples (sem function calling):
      - Ticker: regex B3 (ex: VTRU3).
      - Tipo: "ipo" / "follow-on" / "re-ipo" / "bdr" no texto.
      - Coordenador: "btg" / "itaú" / "xp" / "bradesco" / "ubs" no texto.
      - Emissor: heurística — palavras MAIÚSCULAS (>=3 chars) que não são
        tipo/coordenador/ticker viram candidato. Útil pra "me fale da AZUL".
    """
    args: dict[str, Any] = {"limit": 5}
    q = query.strip()
    ql = q.lower()

    m = TICKER_PATTERN.search(q.upper())
    if m:
        args["ticker"] = m.group(1)

    for t_lower, t_canon in (
        ("re-ipo", "Re-IPO"),
        ("follow-on", "Follow-on"),
        ("follow on", "Follow-on"),
        ("bdr", "BDR"),
        ("ipo", "IPO"),
    ):
        if t_lower in ql:
            args["tipo_oferta"] = t_canon
            break

    for c in ("btg", "itaú", "itau", "xp", "bradesco", "ubs"):
        if c in ql:
            args["coordenador"] = c
            break

    if "distribuição" in ql or "distribuicao" in ql or "em aberto" in ql:
        args["apenas_em_distribuicao"] = True

    if "emissor" not in args and "ticker" not in args:
        # Pega tokens com >=3 chars MAIÚSCULAS consecutivas (ex: VITRU, AZUL,
        # KINEA). Filtra palavras curtas e stopwords óbvias.
        STOPWORDS = {"IPO", "BDR", "BTG", "XP", "UBS", "S.A", "LTDA", "S.A.", "EM"}
        candidatos = _re.findall(r"\b[A-Z]{3,}(?:[A-ZÀ-Ü]{0,})\b", q)
        candidatos = [c for c in candidatos if c not in STOPWORDS]
        if candidatos:
            # Pega o token mais longo (assume nome do emissor é mais específico)
            args["emissor"] = max(candidatos, key=len)

    return args
