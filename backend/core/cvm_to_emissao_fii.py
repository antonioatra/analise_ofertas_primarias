"""Mapper OfertaCVM (R160 Anexo C, Cotas de FII) → EmissaoFII.

A R160 publica a estrutura da emissão de cotas de FII (emissor=nome do fundo,
gestor, administrador, volume, datas, status, prospecto) mas não publica VP da
cota, taxa de administração ou número da emissão — esses entram pelo Informe
Mensal Estruturado de FII (CNPJ-indexed).

Comportamento por origem:
- FII em **1ª emissão** (ainda não opera, sem informe mensal): VP/taxa adm = None;
  scoring degrada via `confianca: baixa` por construção (já implementado em
  `_criterio_premio_vp_fii` e `_criterio_taxa_adm_fii`).
- FII **listado com nova série**: enriquecimento via informe mensal (VP, taxa
  adm derivada de Taxa_Administracao_Pagar/PL, segmento, ISIN).

`numero_emissao` prioriza o campo `Emissao` do CSV R160 (preenchimento ~55% em
FII, mas é o número canônico quando presente). Se ausente:
- Regex sobre o nome do fundo ("X Emissão" / "X Série") → número inferido.
- Sem match + presente no informe mensal → marca como `>=2` (heurística).
- Sem match + ausente do informe → assume `1`.

Custos de estruturação/distribuição não vêm do CSV — só prospecto. Ficam None.
"""
from __future__ import annotations

import logging
import re
from datetime import date

from backend.core.models import EmissaoFII, OfertaCVM
from backend.ingestion.connectors.cvm_fii import InfoMensalFII

logger = logging.getLogger(__name__)

# Regex tolerante: "1ª Emissão", "2ª emissao", "3 Emissao", "3ª Série".
_RE_NUMERO_EMISSAO = re.compile(
    r"\b(\d{1,2})\s*[ªa\.]?\s*(?:Emiss[aã]o|S[eé]rie)\b",
    re.IGNORECASE,
)


def _inferir_numero_emissao(
    nome: str,
    listado: bool,
    csv_emissao: int | None = None,
) -> int:
    """Deduz número da emissão (CSV `Emissao` > regex no nome > heurística).

    `csv_emissao` (campo `Emissao` do R160, ~55% preenchido em FII) é o número
    canônico quando presente. `listado=True` (CNPJ no informe mensal) implica
    fundo já em operação — oferta é necessariamente uma **subsequente** (>= 2ª).
    """
    if csv_emissao and 1 <= csv_emissao <= 99:
        return csv_emissao
    if not nome:
        return 2 if listado else 1
    m = _RE_NUMERO_EMISSAO.search(nome)
    if m:
        try:
            n = int(m.group(1))
            if 1 <= n <= 99:
                return n
        except ValueError:
            pass
    return 2 if listado else 1


def mapear(
    cvm: OfertaCVM,
    info_mensal: InfoMensalFII | None = None,
    hoje: date | None = None,
) -> EmissaoFII | None:
    """Converte uma `OfertaCVM` (slice FII) em `EmissaoFII`.

    Retorna None se a oferta não é de FII (valor_mobiliario fora do escopo) ou
    se o emissor não tem nome.
    """
    if cvm.valor_mobiliario not in ("Cotas de FII", "Cotas de FIAGRO - FII"):
        return None
    if not cvm.nome_emissor:
        return None

    info = info_mensal.get(cvm.cnpj_emissor) if (info_mensal and cvm.cnpj_emissor) else None
    listado = info is not None

    volume_total = cvm.valor_total_registrado
    qtde_cotas = cvm.qtde_total_registrada
    preco_emissao = None
    if volume_total and qtde_cotas and qtde_cotas > 0:
        preco_emissao = volume_total / qtde_cotas

    # Identificadores
    gestora = cvm.gestor or "Gestora não informada"
    administrador = cvm.administrador or (info.get("administrador") if info else None)
    ticker = info.get("isin") if info else None  # ISIN como proxy; ticker B3 só com fundsexplorer

    # Campos vindos só do informe mensal (FIIs listados).
    vp_cota_atual = info.get("vp_cota") if info else None
    taxa_adm = info.get("taxa_adm_anual_pct") if info else None
    segmento = info.get("segmento") if info else None
    isin = info.get("isin") if info else None
    # D22-polish.8 — decomposição da carteira (ativo_passivo).
    pct_tijolo = info.get("pct_tijolo") if info else None
    pct_papel = info.get("pct_papel") if info else None
    pct_fof = info.get("pct_fof") if info else None
    pct_caixa = info.get("pct_caixa") if info else None
    segmento_inferido = info.get("segmento_inferido") if info else None

    numero_emissao = _inferir_numero_emissao(
        cvm.nome_emissor, listado, csv_emissao=cvm.numero_emissao_csv,
    )

    status = cvm.status or ("Em distribuição" if cvm.em_distribuicao else "Encerrada")

    return EmissaoFII(
        id=f"FII-CVM-{cvm.numero_requerimento}",
        nome_fundo=cvm.nome_emissor.strip(),
        ticker=ticker,
        gestora=gestora,
        cnpj_gestora=None,  # R160 não traz CNPJ do gestor — só nome
        administrador=administrador,
        volume_total=volume_total,
        preco_emissao=preco_emissao,
        quantidade_cotas=qtde_cotas,
        vp_cota_atual=vp_cota_atual,
        # D22-polish.6 (23/05/2026): BRAPI passou a exigir token pago para
        # FII (qualquer ticker XYZ11). Free tier devolve 401 MISSING_TOKEN
        # — confirmado em smoke contra KNCR11/MXRF11/HGLG11/XPLG11/HFOF11/
        # KNRI11. Mantemos None aqui; alternativas viáveis (paid Brapi,
        # Yahoo via `XPLG11.SA`, scrape StatusInvest) ficam para v1.
        cotacao_atual=None,
        numero_emissao=numero_emissao,
        taxa_administracao_pct=taxa_adm,
        custo_estruturacao=None,    # só no prospecto
        custo_distribuicao=None,    # só no prospecto
        data_inicio=cvm.data_registro,
        data_fim=cvm.data_encerramento,
        status=status,
        fonte="cvm_real",
        # D22c — Estrutura do R160 (slice FII tem cobertura ≥ 88% nestes campos).
        destinacao_recursos=cvm.destinacao_recursos,
        custodiante=cvm.custodiante,
        escriturador=cvm.escriturador,
        grupo_coordenador=cvm.grupo_coordenador,
        publico_alvo=cvm.publico_alvo,
        mercado_negociacao=cvm.mercado_negociacao,
        regime_distribuicao=cvm.regime_distribuicao,
        bookbuilding=cvm.bookbuilding,
        tipo_requerimento=cvm.tipo_requerimento,
        segmento=segmento,
        isin=isin,
        # D22-polish.8
        pct_tijolo=pct_tijolo,
        pct_papel=pct_papel,
        pct_fof=pct_fof,
        pct_caixa=pct_caixa,
        segmento_inferido=segmento_inferido,
    )


def mapear_lote(
    ofertas_cvm: list[OfertaCVM],
    info_mensal: InfoMensalFII | None = None,
    hoje: date | None = None,
) -> list[EmissaoFII]:
    """Mapeia lote do R160 (slice FII), descartando entries fora do escopo."""
    out: list[EmissaoFII] = []
    for cvm in ofertas_cvm:
        emi = mapear(cvm, info_mensal=info_mensal, hoje=hoje)
        if emi:
            out.append(emi)
    logger.info("cvm_to_emissao_fii: %d emissões mapeadas (de %d)", len(out), len(ofertas_cvm))
    return out


def perfis_gestora_de(emissoes: list[EmissaoFII]) -> dict[str, dict]:
    """Agrega perfil de gestora a partir do lote de emissões (proxy local).

    O critério `_score_gestora` precisa de `{gestora: {volume, n_emissoes, taxa_conclusao}}`
    derivado idealmente do R160 36m. Aqui usamos o que tem em mãos (lote atual)
    como aproximação — gestoras com mais emissões + maior volume agregado têm
    score mais alto. `taxa_conclusao` fica em 1.0 (sem rastreio de cancelamentos).
    """
    perfis: dict[str, dict] = {}
    for e in emissoes:
        chave = e.gestora
        if not chave:
            continue
        p = perfis.setdefault(chave, {"volume": 0.0, "n_emissoes": 0, "taxa_conclusao": 1.0})
        if e.volume_total:
            p["volume"] += e.volume_total
        p["n_emissoes"] += 1
    return perfis
