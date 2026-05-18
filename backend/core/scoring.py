"""Scoring v2 — Camada 1 do motor de detecção de desvios de precificação.

Refactor de `comparator.py` com **payload auditável** e variantes novas
para ofertas primárias RV (IPO/Follow-on) e Emissão FII.

Decisões D12 (`_docs/manual_metricas_ofertas_primarias.md`):
- Critérios v2 inteiramente derivados de distribuições observáveis;
  sem tabela curada.
- Cada critério expõe `{valor, expressao, fonte_url, data_coleta,
  amostra, confianca}` no payload — o popover "ver fonte" do D18 lê isto.
- Degradação consciente: confiança `baixa` quando coordenador/gestora
  não aparece no R160 da janela viva; nesse caso score = 3 (neutro) e
  `flag_curado=True`.
- Variante **RF** mantém critérios v1 do `comparator.py` (manual §2,
  "não rescrito") — `scoring.py` delega para o comparator legado e
  reembala em `CriterioScore` para uniformizar o contrato.

Não-objetivos (ficam para D13.5 / D14.5):
- Detecção de anomalias (z-score sobre residuais) — `core/anomaly.py`.
- Composição score+anomalia → oportunidade — `core/opportunity.py`.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Mapping

from .comparator import comparar_ofertas as _comparar_rf_legacy
from .distribuicoes import (
    confianca_de,
    percentile_rank,
    score_1_5_de_percentil,
    score_por_bandas,
)
from .models import (
    ComparacaoScore,
    CriterioScore,
    EmissaoFII,
    Oferta,
    OfertaRV,
    TipoComparacao,
    VencedorCriterio,
)

# ============================================================
# Fontes canônicas (popover "ver fonte" do D18)
# ============================================================

FONTE_CVM_R160 = "https://dados.cvm.gov.br/dataset/oferta-distrib"
FONTE_CVM_IPE = "https://dados.cvm.gov.br/dataset/cia_aberta-doc-ipe"
FONTE_BRAPI = "https://brapi.dev/api/quote"
FONTE_ANBIMA_SEC = "https://www.anbima.com.br/informacoes/merc-sec-debentures"
FONTE_PROSPECTO = "prospecto_preliminar"  # fonte composta: vem do dossiê da oferta

# ============================================================
# Pesos por variante (manual §3 e §4)
# ============================================================

PESOS_RV = {
    "tamanho": 0.10,
    "coordenador": 0.20,
    "amplitude_faixa": 0.15,
    "lockup": 0.10,
    "excess_return_setor": 0.20,
    "desconto_tela": 0.125,   # só Follow-on
    "diluicao": 0.125,        # só Follow-on
}

PESOS_FII = {
    "tamanho": 0.15,
    "gestora": 0.25,
    "taxa_adm": 0.25,
    "premio_vp": 0.20,
    "custos": 0.15,
}


# ============================================================
# Helpers
# ============================================================

def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _vencedor_por_score(score_a: float, score_b: float, eps: float = 0.15) -> VencedorCriterio:
    """Vencedor pela diferença de score normalizado 1-5. Empate se |Δ| < eps."""
    if abs(score_a - score_b) < eps:
        return "empate"
    return "A" if score_a > score_b else "B"


def _fmt_brl_milhoes(v: float | None) -> str:
    if v is None:
        return "—"
    return f"R$ {v/1e6:.0f}M"


def _fmt_pct(v: float | None, casas: int = 1) -> str:
    if v is None:
        return "—"
    return f"{v*100:.{casas}f}%"


# ============================================================
# Variante RF — wrapper sobre comparator.py legado
# ============================================================

# Mapa de critério legado → fonte canônica. Critérios RF são raw observations
# (taxa do prospecto, rating de agência), não derivações de distribuição; por
# isso `amostra=1` e `confianca=alta` por padrão.
_FONTE_RF_POR_CRITERIO = {
    "Taxa Efetiva Anual (TEA)": FONTE_PROSPECTO,
    "Score de Oportunidade": FONTE_CVM_R160,
    "Rating de Crédito": "https://www.spglobal.com/ratings",
    "Qualidade do Lastro": FONTE_PROSPECTO,
    "Prêmio Primário ↔ Secundário": FONTE_ANBIMA_SEC,
    "Janela de Reserva (urgência)": FONTE_CVM_R160,
    "Valor Mínimo": FONTE_PROSPECTO,
    "Incentivo Fiscal (IR PF)": "https://www.planalto.gov.br/ccivil_03/_ato2007-2010/2011/lei/l12431.htm",
}


def _comparar_rf(a: Oferta, b: Oferta, cdi_anual: float, ipca_anual: float) -> ComparacaoScore:
    """Wrap do comparator legado em payload v2. Critérios RF v1 preservados."""
    legacy = _comparar_rf_legacy(a, b, cdi_anual=cdi_anual, ipca_anual=ipca_anual)
    ts = _now_iso()
    criterios: list[CriterioScore] = []
    for c in legacy.criterios:
        fonte = _FONTE_RF_POR_CRITERIO.get(c.criterio, FONTE_CVM_R160)
        criterios.append(CriterioScore(
            criterio=c.criterio,
            valor=None,
            expressao=f"comparator.py v1 — vencedor {c.vencedor}",
            fonte_url=fonte,
            data_coleta=ts,
            amostra=1,
            confianca="alta",
            valor_display=f"A: {c.valor_a} · B: {c.valor_b}",
            valor_oferta_a=c.valor_a,
            valor_oferta_b=c.valor_b,
            vencedor=c.vencedor,
            peso=c.peso,
            explicacao=c.explicacao,
            flag_curado=False,
        ))
    return ComparacaoScore(
        oferta_a_id=legacy.oferta_a_id,
        oferta_b_id=legacy.oferta_b_id,
        tipo="rf",
        criterios=criterios,
        score_a=legacy.score_a,
        score_b=legacy.score_b,
        vencedor_geral=legacy.vencedor_geral,
        sintese=legacy.sintese,
        alerta_compatibilidade=legacy.alerta_compatibilidade,
        recomendacao_conservador=legacy.recomendacao_conservador,
        recomendacao_arrojado=legacy.recomendacao_arrojado,
    )


# ============================================================
# Variante RV — IPO × IPO / Follow-on × Follow-on (6 critérios)
# ============================================================

def _criterio_tamanho_rv(a: OfertaRV, b: OfertaRV, dist: list[float], ts: str) -> CriterioScore:
    """Manual §3.1 — score = 1 + 4 × percentile_rank(volume, dist_24m)."""
    vol_a = a.valor_total_ofertado or 0.0
    vol_b = b.valor_total_ofertado or 0.0
    n = len(dist)
    p_a = percentile_rank(vol_a, dist)
    p_b = percentile_rank(vol_b, dist)
    score_a = score_1_5_de_percentil(p_a)
    score_b = score_1_5_de_percentil(p_b)
    venc = _vencedor_por_score(score_a, score_b)
    return CriterioScore(
        criterio="tamanho_normalizado",
        valor=score_a - score_b,
        expressao="score = 1 + 4 × percentile_rank(volume_oferta, dist_IPO/FO_24m)",
        fonte_url=FONTE_CVM_R160,
        data_coleta=ts,
        amostra=n,
        confianca=confianca_de(n, 730),
        valor_display=f"A: {_fmt_brl_milhoes(vol_a)} (s={score_a:.1f}) · B: {_fmt_brl_milhoes(vol_b)} (s={score_b:.1f})",
        valor_oferta_a=_fmt_brl_milhoes(vol_a),
        valor_oferta_b=_fmt_brl_milhoes(vol_b),
        vencedor=venc,
        peso=PESOS_RV["tamanho"],
        explicacao="Volume normalizado por percentil contra o histórico R160 de 24 meses.",
    )


def _score_coordenador(
    nome_lider: str | None,
    cnpj_lider: str | None,
    demais: list[str],
    volumes_ytd: Mapping[str, float],
    volumes_dist: list[float],
) -> tuple[float, bool, int]:
    """Manual §3.2 — agregado por CNPJ no R160 12m. Sindicato = 0.7·líder + 0.3·média(demais).

    Retorna (score_1_5, flag_curado, amostra). flag_curado=True quando o líder
    não aparece no R160 da janela viva (degradação consciente → score = 3).
    """
    n = len(volumes_dist)
    chave_lider = cnpj_lider or nome_lider or ""
    if chave_lider not in volumes_ytd or n < 2:
        return 3.0, True, n
    score_lider = score_1_5_de_percentil(percentile_rank(volumes_ytd[chave_lider], volumes_dist))
    if not demais:
        score_total = score_lider
    else:
        scores_demais = []
        for d in demais:
            if d in volumes_ytd:
                scores_demais.append(score_1_5_de_percentil(percentile_rank(volumes_ytd[d], volumes_dist)))
            else:
                scores_demais.append(3.0)  # neutro pros desconhecidos
        media_demais = sum(scores_demais) / len(scores_demais)
        score_total = 0.7 * score_lider + 0.3 * media_demais
    return score_total, False, n


def _criterio_coordenador_rv(
    a: OfertaRV, b: OfertaRV, dist: Mapping[str, float], ts: str
) -> CriterioScore:
    """Manual §3.2."""
    volumes = list(dist.values())
    s_a, curado_a, n = _score_coordenador(
        a.coordenador_lider, a.cnpj_coordenador_lider, a.demais_coordenadores, dist, volumes
    )
    s_b, curado_b, _ = _score_coordenador(
        b.coordenador_lider, b.cnpj_coordenador_lider, b.demais_coordenadores, dist, volumes
    )
    confianca = "baixa" if (curado_a or curado_b) else confianca_de(n, 365)
    venc = _vencedor_por_score(s_a, s_b)
    return CriterioScore(
        criterio="score_coordenador",
        valor=s_a - s_b,
        expressao="sindicato = 0.7 × percentile_rank(vol_líder_12m) + 0.3 × mean(score_demais)",
        fonte_url=FONTE_CVM_R160,
        data_coleta=ts,
        amostra=n,
        confianca=confianca,
        valor_display=f"A: {a.coordenador_lider or '?'} (s={s_a:.1f}) · B: {b.coordenador_lider or '?'} (s={s_b:.1f})",
        valor_oferta_a=a.coordenador_lider or "—",
        valor_oferta_b=b.coordenador_lider or "—",
        vencedor=venc,
        peso=PESOS_RV["coordenador"],
        explicacao=(
            "Coordenador desconhecido no R160 12m — score neutro 3 (degradação consciente)."
            if (curado_a or curado_b) else
            "Score derivado do volume coordenado no R160 dos últimos 12 meses (janela viva)."
        ),
        flag_curado=curado_a or curado_b,
    )


def _score_amplitude(preco_min: float | None, preco_max: float | None) -> tuple[float, float | None]:
    """Bandas do manual §3.3. Retorna (score_1_5, amplitude_observada)."""
    if preco_min is None or preco_max is None or preco_min <= 0:
        return 3.0, None
    midpoint = (preco_min + preco_max) / 2
    if midpoint == 0:
        return 3.0, None
    amp = (preco_max - preco_min) / midpoint
    # bandas: [0, 0.10) → 5; [0.10, 0.20) → 3; [0.20, +∞) → 1
    score = score_por_bandas(amp, [(0.0, 0.10, 5.0), (0.10, 0.20, 3.0), (0.20, 1e9, 1.0)], 3.0)
    return score, amp


def _criterio_amplitude_rv(a: OfertaRV, b: OfertaRV, ts: str) -> CriterioScore:
    """Manual §3.3 — amplitude = (max - min) / midpoint."""
    s_a, amp_a = _score_amplitude(a.preco_minimo, a.preco_maximo)
    s_b, amp_b = _score_amplitude(b.preco_minimo, b.preco_maximo)
    venc = _vencedor_por_score(s_a, s_b)
    return CriterioScore(
        criterio="amplitude_faixa_preco",
        valor=(amp_a or 0) - (amp_b or 0),
        expressao="amplitude = (preço_max − preço_min) / midpoint",
        fonte_url=FONTE_PROSPECTO,
        data_coleta=ts,
        amostra=1,
        confianca="alta",
        valor_display=f"A: {_fmt_pct(amp_a)} (s={s_a:.1f}) · B: {_fmt_pct(amp_b)} (s={s_b:.1f})",
        valor_oferta_a=_fmt_pct(amp_a),
        valor_oferta_b=_fmt_pct(amp_b),
        vencedor=venc,
        peso=PESOS_RV["amplitude_faixa"],
        explicacao="Menor amplitude = menor incerteza de preço precificada no bookbuilding.",
    )


def _score_lockup(meses: int | None) -> float:
    if meses is None:
        return 3.0
    return score_por_bandas(float(meses), [(0.0, 3.0, 1.0), (3.0, 6.0, 3.0), (6.0, 1e6, 5.0)], 3.0)


def _criterio_lockup_rv(a: OfertaRV, b: OfertaRV, ts: str) -> CriterioScore:
    """Manual §3.4 — meses de lock-up para controladores."""
    s_a = _score_lockup(a.lockup_meses)
    s_b = _score_lockup(b.lockup_meses)
    venc = _vencedor_por_score(s_a, s_b)
    return CriterioScore(
        criterio="lockup_controladores",
        valor=(a.lockup_meses or 0) - (b.lockup_meses or 0),
        expressao="bandas: <3m→1, 3-6m→3, ≥6m→5",
        fonte_url=FONTE_PROSPECTO,
        data_coleta=ts,
        amostra=1,
        confianca="alta",
        valor_display=f"A: {a.lockup_meses or '—'}m (s={s_a:.1f}) · B: {b.lockup_meses or '—'}m (s={s_b:.1f})",
        valor_oferta_a=f"{a.lockup_meses}m" if a.lockup_meses else "—",
        valor_oferta_b=f"{b.lockup_meses}m" if b.lockup_meses else "—",
        vencedor=venc,
        peso=PESOS_RV["lockup"],
        explicacao="Lock-up mais longo sinaliza comprometimento dos controladores.",
    )


def _score_excess_return(
    setor: str | None,
    dist_setor: Mapping[str, list[float]],
    dist_ibov: list[float],
) -> tuple[float, int, bool]:
    """Manual §3.5 — median(R_oferta(D+30) − R_setor(D+30)) sobre últimos 5 IPO/FO.

    Retorna (score_1_5, amostra, usou_fallback_ibov).
    """
    serie = dist_setor.get(setor) if setor else None
    usou_fallback = False
    if not serie:
        serie = dist_ibov
        usou_fallback = True
    if not serie:
        return 3.0, 0, usou_fallback
    sorted_ = sorted(serie)
    mid = len(sorted_) // 2
    mediana = sorted_[mid] if len(sorted_) % 2 else (sorted_[mid - 1] + sorted_[mid]) / 2
    # sigmoide centrada em 0 com escala 0.05 (5pp) → score 1..5
    # score(0) = 3; score(+5pp) ≈ 4.5; score(-5pp) ≈ 1.5
    from math import exp
    z = mediana / 0.05
    s = 1.0 + 4.0 / (1.0 + exp(-z))
    return s, len(serie), usou_fallback


def _criterio_excess_return_rv(
    a: OfertaRV, b: OfertaRV,
    dist_setor: Mapping[str, list[float]], dist_ibov: list[float],
    ts: str,
) -> CriterioScore:
    """Manual §3.5 — excess return histórico do setor (fallback IBOV)."""
    s_a, n_a, fb_a = _score_excess_return(a.setor, dist_setor, dist_ibov)
    s_b, n_b, fb_b = _score_excess_return(b.setor, dist_setor, dist_ibov)
    n = min(n_a, n_b) if (n_a and n_b) else max(n_a, n_b)
    # Sempre baixa (N=5 sempre); media se usou fallback IBOV com amostra grande
    confianca = "baixa"
    if (fb_a or fb_b) and n >= 20:
        confianca = "media"
    venc = _vencedor_por_score(s_a, s_b)
    fallback_msg = " (fallback IBOV)" if (fb_a or fb_b) else ""
    return CriterioScore(
        criterio="excess_return_setor_12m",
        valor=s_a - s_b,
        expressao="median(R_oferta(D+30) − R_setor(D+30))",
        fonte_url=FONTE_BRAPI,
        data_coleta=ts,
        amostra=n,
        confianca=confianca,
        valor_display=f"A: setor {a.setor or '—'}{fallback_msg} (s={s_a:.1f}) · B: setor {b.setor or '—'} (s={s_b:.1f})",
        valor_oferta_a=a.setor or "—",
        valor_oferta_b=b.setor or "—",
        vencedor=venc,
        peso=PESOS_RV["excess_return_setor"],
        explicacao="Excess return relativo separa qualidade da oferta do regime de mercado.",
        flag_curado=fb_a or fb_b,
    )


def _score_desconto_tela(cotacao_d1: float | None, preco_min: float | None, preco_max: float | None) -> tuple[float | None, float | None]:
    """Manual §3.6a — só Follow-on. Retorna (score_1_5, desconto_observado) ou (None, None) se N/A."""
    if cotacao_d1 is None or preco_min is None or preco_max is None or cotacao_d1 <= 0:
        return None, None
    midpoint = (preco_min + preco_max) / 2
    desconto = (cotacao_d1 - midpoint) / cotacao_d1
    # <0% (prêmio) → 1; 0-3% → 3; 3-8% → 5; >8% → 3 (sinal de socorro)
    score = score_por_bandas(desconto, [
        (-1.0, 0.0, 1.0), (0.0, 0.03, 3.0), (0.03, 0.08, 5.0), (0.08, 1e9, 3.0)
    ], 3.0)
    return score, desconto


def _score_diluicao(qtd_ofertada: float | None, qtd_existente: float | None) -> tuple[float | None, float | None]:
    """Manual §3.6b — diluicao = qtd_ofertada / qtd_existente."""
    if qtd_ofertada is None or qtd_existente is None or qtd_existente <= 0:
        return None, None
    diluicao = qtd_ofertada / qtd_existente
    score = score_por_bandas(diluicao, [(0.0, 0.15, 5.0), (0.15, 0.30, 3.0), (0.30, 1e9, 1.0)], 3.0)
    return score, diluicao


def _criterio_desconto_diluicao(
    oferta: OfertaRV, ts: str, lado: str
) -> tuple[CriterioScore | None, CriterioScore | None]:
    """Retorna (desconto_tela_crit, diluicao_crit) — cada um pode ser None se N/A.

    `lado` é "A" ou "B" — só usado em logs/explicações.
    """
    s_desc, desc = _score_desconto_tela(oferta.cotacao_atual, oferta.preco_minimo, oferta.preco_maximo)
    s_dil, dil = _score_diluicao(oferta.numero_acoes_ofertadas, oferta.qtd_acoes_existentes)

    desc_crit = None
    if s_desc is not None:
        desc_crit = CriterioScore(
            criterio="desconto_vs_tela",
            valor=desc,
            expressao="desconto = (preço_tela_D-1 − midpoint) / preço_tela_D-1",
            fonte_url=FONTE_BRAPI,
            data_coleta=ts,
            amostra=1,
            confianca="alta",
            valor_display=_fmt_pct(desc),
            peso=PESOS_RV["desconto_tela"],
            explicacao="Desconto 3-8% costuma ser ponto doce; >8% pode sinalizar socorro.",
        )
    dil_crit = None
    if s_dil is not None:
        dil_crit = CriterioScore(
            criterio="diluicao",
            valor=dil,
            expressao="diluicao = qtd_ofertada / qtd_existente",
            fonte_url=FONTE_PROSPECTO,
            data_coleta=ts,
            amostra=1,
            confianca="alta",
            valor_display=_fmt_pct(dil),
            peso=PESOS_RV["diluicao"],
            explicacao="Diluição abaixo de 15% mantém poder relativo do acionista.",
        )
    return desc_crit, dil_crit


def _comparar_rv(
    a: OfertaRV, b: OfertaRV, distribuicoes: Mapping[str, object]
) -> ComparacaoScore:
    """Variante IPO/FO — 6 critérios (manual §3). IPO puro tem 4 (renormaliza)."""
    ts = _now_iso()
    vol_dist: list[float] = list(distribuicoes.get("volume_ofertas_24m") or [])
    coord_dist: Mapping[str, float] = dict(distribuicoes.get("volume_coordenador_ytd") or {})
    setor_dist: Mapping[str, list[float]] = dict(distribuicoes.get("excess_return_setor") or {})
    ibov_dist: list[float] = list(distribuicoes.get("excess_return_ibov") or [])

    criterios: list[CriterioScore] = [
        _criterio_tamanho_rv(a, b, vol_dist, ts),
        _criterio_coordenador_rv(a, b, coord_dist, ts),
        _criterio_amplitude_rv(a, b, ts),
        _criterio_lockup_rv(a, b, ts),
        _criterio_excess_return_rv(a, b, setor_dist, ibov_dist, ts),
    ]

    # 3.6 — só vale pra Follow-on (precisa de cotação D-1 + capital existente)
    desc_a, dil_a = _criterio_desconto_diluicao(a, ts, "A")
    desc_b, dil_b = _criterio_desconto_diluicao(b, ts, "B")
    if desc_a and desc_b:
        criterios.append(_parear_desconto(desc_a, desc_b))
    if dil_a and dil_b:
        criterios.append(_parear_diluicao(dil_a, dil_b))

    return _consolidar(a.id, b.id, "rv", criterios, a, b)


def _parear_desconto(ca: CriterioScore, cb: CriterioScore) -> CriterioScore:
    """Empata desconto_vs_tela de A e B mantendo o payload."""
    score_a = _score_desconto_tela_only(ca.valor)
    score_b = _score_desconto_tela_only(cb.valor)
    venc = _vencedor_por_score(score_a, score_b)
    return CriterioScore(
        criterio=ca.criterio,
        valor=(ca.valor or 0) - (cb.valor or 0),
        expressao=ca.expressao,
        fonte_url=ca.fonte_url,
        data_coleta=ca.data_coleta,
        amostra=ca.amostra,
        confianca=ca.confianca,
        valor_display=f"A: {ca.valor_display} · B: {cb.valor_display}",
        valor_oferta_a=ca.valor_display,
        valor_oferta_b=cb.valor_display,
        vencedor=venc,
        peso=ca.peso,
        explicacao=ca.explicacao,
    )


def _score_desconto_tela_only(desconto: float | None) -> float:
    if desconto is None:
        return 3.0
    return score_por_bandas(desconto, [
        (-1.0, 0.0, 1.0), (0.0, 0.03, 3.0), (0.03, 0.08, 5.0), (0.08, 1e9, 3.0)
    ], 3.0)


def _parear_diluicao(ca: CriterioScore, cb: CriterioScore) -> CriterioScore:
    score_a = score_por_bandas(ca.valor or 0, [(0.0, 0.15, 5.0), (0.15, 0.30, 3.0), (0.30, 1e9, 1.0)], 3.0)
    score_b = score_por_bandas(cb.valor or 0, [(0.0, 0.15, 5.0), (0.15, 0.30, 3.0), (0.30, 1e9, 1.0)], 3.0)
    venc = _vencedor_por_score(score_a, score_b)
    return CriterioScore(
        criterio=ca.criterio,
        valor=(ca.valor or 0) - (cb.valor or 0),
        expressao=ca.expressao,
        fonte_url=ca.fonte_url,
        data_coleta=ca.data_coleta,
        amostra=ca.amostra,
        confianca=ca.confianca,
        valor_display=f"A: {ca.valor_display} · B: {cb.valor_display}",
        valor_oferta_a=ca.valor_display,
        valor_oferta_b=cb.valor_display,
        vencedor=venc,
        peso=ca.peso,
        explicacao=ca.explicacao,
    )


# ============================================================
# Variante FII — Emissão × Emissão (5 critérios)
# ============================================================

def _criterio_tamanho_fii(a: EmissaoFII, b: EmissaoFII, dist: list[float], ts: str) -> CriterioScore:
    """Manual §4.1."""
    vol_a = a.volume_total or 0.0
    vol_b = b.volume_total or 0.0
    n = len(dist)
    s_a = score_1_5_de_percentil(percentile_rank(vol_a, dist))
    s_b = score_1_5_de_percentil(percentile_rank(vol_b, dist))
    venc = _vencedor_por_score(s_a, s_b)
    return CriterioScore(
        criterio="tamanho_emissao_fii",
        valor=s_a - s_b,
        expressao="score = 1 + 4 × percentile_rank(volume_emissao, dist_FII_24m)",
        fonte_url=FONTE_CVM_R160,
        data_coleta=ts,
        amostra=n,
        confianca=confianca_de(n, 730),
        valor_display=f"A: {_fmt_brl_milhoes(vol_a)} (s={s_a:.1f}) · B: {_fmt_brl_milhoes(vol_b)} (s={s_b:.1f})",
        valor_oferta_a=_fmt_brl_milhoes(vol_a),
        valor_oferta_b=_fmt_brl_milhoes(vol_b),
        vencedor=venc,
        peso=PESOS_FII["tamanho"],
        explicacao="Volume normalizado contra histórico R160 de emissões FII em 24 meses.",
    )


def _score_gestora(
    gestora: str,
    cnpj: str | None,
    perfis: Mapping[str, dict],
    vols: list[float],
    ns: list[float],
) -> tuple[float, bool]:
    """Manual §4.2 — composite = 0.5·p(vol_36m) + 0.3·p(n_emissoes_36m) + 0.2·taxa_conclusao."""
    chave = cnpj if (cnpj and cnpj in perfis) else gestora
    perfil = perfis.get(chave)
    if not perfil:
        return 3.0, True
    p_vol = percentile_rank(perfil.get("volume", 0.0), vols)
    p_n = percentile_rank(perfil.get("n_emissoes", 0.0), ns)
    taxa_conc = max(0.0, min(1.0, perfil.get("taxa_conclusao", 0.0)))
    composite = 0.5 * p_vol + 0.3 * p_n + 0.2 * taxa_conc
    return 1.0 + 4.0 * composite, False


def _criterio_gestora_fii(
    a: EmissaoFII, b: EmissaoFII, perfis: Mapping[str, dict], ts: str
) -> CriterioScore:
    """Manual §4.2."""
    vols = [p.get("volume", 0.0) for p in perfis.values()]
    ns = [p.get("n_emissoes", 0.0) for p in perfis.values()]
    s_a, curado_a = _score_gestora(a.gestora, a.cnpj_gestora, perfis, vols, ns)
    s_b, curado_b = _score_gestora(b.gestora, b.cnpj_gestora, perfis, vols, ns)
    n = len(perfis)
    confianca = "baixa" if (curado_a or curado_b) else confianca_de(n, 1095)  # 36m
    venc = _vencedor_por_score(s_a, s_b)
    return CriterioScore(
        criterio="score_gestora_fii",
        valor=s_a - s_b,
        expressao="composite = 0.5·p(vol_36m) + 0.3·p(n_emissoes_36m) + 0.2·taxa_conclusao",
        fonte_url=FONTE_CVM_R160,
        data_coleta=ts,
        amostra=n,
        confianca=confianca,
        valor_display=f"A: {a.gestora} (s={s_a:.1f}) · B: {b.gestora} (s={s_b:.1f})",
        valor_oferta_a=a.gestora,
        valor_oferta_b=b.gestora,
        vencedor=venc,
        peso=PESOS_FII["gestora"],
        explicacao=(
            "Gestora desconhecida no R160 36m — score neutro 3 (degradação consciente)."
            if (curado_a or curado_b) else
            "Score derivado de volume + frequência + taxa de conclusão das emissões."
        ),
        flag_curado=curado_a or curado_b,
    )


def _criterio_taxa_adm_fii(
    a: EmissaoFII, b: EmissaoFII, dist: list[float], ts: str
) -> CriterioScore:
    """Manual §4.3 — score = 1 + 4·(1 − percentile_rank(taxa_adm, dist))."""
    ta_a = a.taxa_administracao_pct or 0.0
    ta_b = b.taxa_administracao_pct or 0.0
    n = len(dist)
    p_a = percentile_rank(ta_a, dist)
    p_b = percentile_rank(ta_b, dist)
    # Quanto menor a taxa, maior o score → inverte percentil
    s_a = score_1_5_de_percentil(1.0 - p_a)
    s_b = score_1_5_de_percentil(1.0 - p_b)
    venc = _vencedor_por_score(s_a, s_b)
    return CriterioScore(
        criterio="taxa_administracao_fii",
        valor=ta_b - ta_a,  # menor = melhor → diff positiva se A é melhor
        expressao="score = 1 + 4 × (1 − percentile_rank(taxa_adm, dist_FII_ativos))",
        fonte_url=FONTE_PROSPECTO,
        data_coleta=ts,
        amostra=n,
        confianca=confianca_de(n, 365),
        valor_display=f"A: {ta_a:.2f}%a.a. (s={s_a:.1f}) · B: {ta_b:.2f}%a.a. (s={s_b:.1f})",
        valor_oferta_a=f"{ta_a:.2f}%a.a.",
        valor_oferta_b=f"{ta_b:.2f}%a.a.",
        vencedor=venc,
        peso=PESOS_FII["taxa_adm"],
        explicacao="Taxa de adm mais baixa preserva retorno líquido do cotista.",
    )


def _score_premio_vp(preco_emissao: float | None, vp: float | None) -> tuple[float | None, float | None]:
    """Manual §4.4 — só FII já listado emitindo nova série."""
    if preco_emissao is None or vp is None or vp <= 0:
        return None, None
    delta = (preco_emissao - vp) / vp
    # < -5% → 5; -5% a +5% → 3; > +5% → 1
    score = score_por_bandas(delta, [(-1.0, -0.05, 5.0), (-0.05, 0.05, 3.0), (0.05, 1e9, 1.0)], 3.0)
    return score, delta


def _criterio_premio_vp_fii(a: EmissaoFII, b: EmissaoFII, ts: str) -> CriterioScore | None:
    """Manual §4.4 — N/A se algum dos dois é primeira emissão."""
    s_a, d_a = _score_premio_vp(a.preco_emissao, a.vp_cota_atual)
    s_b, d_b = _score_premio_vp(b.preco_emissao, b.vp_cota_atual)
    if s_a is None or s_b is None:
        return None
    venc = _vencedor_por_score(s_a, s_b)
    return CriterioScore(
        criterio="premio_desconto_vp",
        valor=(d_a or 0) - (d_b or 0),
        expressao="delta = (preço_emissao − VP_cota) / VP_cota",
        fonte_url=FONTE_BRAPI,
        data_coleta=ts,
        amostra=1,
        confianca="alta",
        valor_display=f"A: {_fmt_pct(d_a)} (s={s_a:.1f}) · B: {_fmt_pct(d_b)} (s={s_b:.1f})",
        valor_oferta_a=_fmt_pct(d_a),
        valor_oferta_b=_fmt_pct(d_b),
        vencedor=venc,
        peso=PESOS_FII["premio_vp"],
        explicacao="Desconto sobre VP é entrada favorecida; prêmio penaliza retorno esperado.",
    )


def _criterio_custos_fii(a: EmissaoFII, b: EmissaoFII, ts: str) -> CriterioScore:
    """Manual §4.5 — (estruturação + distribuição) / volume_total."""
    def calc(emissao: EmissaoFII) -> tuple[float, float | None]:
        if emissao.volume_total in (None, 0) or emissao.custo_estruturacao is None or emissao.custo_distribuicao is None:
            return 3.0, None
        custos = (emissao.custo_estruturacao + emissao.custo_distribuicao) / emissao.volume_total
        score = score_por_bandas(custos, [(0.0, 0.03, 5.0), (0.03, 0.05, 3.0), (0.05, 1e9, 1.0)], 3.0)
        return score, custos

    s_a, c_a = calc(a)
    s_b, c_b = calc(b)
    venc = _vencedor_por_score(s_a, s_b)
    return CriterioScore(
        criterio="custos_distribuicao_fii",
        valor=(c_a or 0) - (c_b or 0),
        expressao="custos = (taxa_estruturação + taxa_distribuição) / volume_total",
        fonte_url=FONTE_PROSPECTO,
        data_coleta=ts,
        amostra=1,
        confianca="alta",
        valor_display=f"A: {_fmt_pct(c_a)} (s={s_a:.1f}) · B: {_fmt_pct(c_b)} (s={s_b:.1f})",
        valor_oferta_a=_fmt_pct(c_a),
        valor_oferta_b=_fmt_pct(c_b),
        vencedor=venc,
        peso=PESOS_FII["custos"],
        explicacao="Custos menores preservam mais capital aplicado em ativos.",
    )


def _comparar_fii(
    a: EmissaoFII, b: EmissaoFII, distribuicoes: Mapping[str, object]
) -> ComparacaoScore:
    """Variante FII Emissão × Emissão — 5 critérios (manual §4)."""
    ts = _now_iso()
    vol_dist: list[float] = list(distribuicoes.get("volume_fii_24m") or [])
    perfis: Mapping[str, dict] = dict(distribuicoes.get("gestora_perfis_36m") or {})
    taxa_adm_dist: list[float] = list(distribuicoes.get("taxa_adm_fii_ativos") or [])

    criterios: list[CriterioScore] = [
        _criterio_tamanho_fii(a, b, vol_dist, ts),
        _criterio_gestora_fii(a, b, perfis, ts),
        _criterio_taxa_adm_fii(a, b, taxa_adm_dist, ts),
    ]
    premio = _criterio_premio_vp_fii(a, b, ts)
    if premio:
        criterios.append(premio)
    criterios.append(_criterio_custos_fii(a, b, ts))

    return _consolidar(a.id, b.id, "fii_emissao", criterios, a, b)


# ============================================================
# Consolidação (score ponderado + síntese)
# ============================================================

def _consolidar(
    a_id: str, b_id: str, tipo: TipoComparacao,
    criterios: list[CriterioScore],
    a_obj: object, b_obj: object,
) -> ComparacaoScore:
    """Calcula score ponderado A vs B (0-100) e síntese determinística.

    Critérios `n/a` (vencedor "n/a") saem do denominador → pesos renormalizam
    automaticamente. Empates dividem o peso meio a meio.
    """
    peso_total = sum(c.peso for c in criterios if c.vencedor != "n/a")
    if peso_total == 0:
        score_a = score_b = 50.0
    else:
        peso_a = sum(c.peso for c in criterios if c.vencedor == "A")
        peso_b = sum(c.peso for c in criterios if c.vencedor == "B")
        peso_emp = sum(c.peso for c in criterios if c.vencedor == "empate")
        score_a = ((peso_a + 0.5 * peso_emp) / peso_total) * 100
        score_b = ((peso_b + 0.5 * peso_emp) / peso_total) * 100

    margem = abs(score_a - score_b)
    if margem < 5:
        vencedor: VencedorCriterio = "empate"
    else:
        vencedor = "A" if score_a > score_b else "B"

    sintese = _sintese(a_obj, b_obj, criterios, score_a, score_b, vencedor)
    return ComparacaoScore(
        oferta_a_id=a_id,
        oferta_b_id=b_id,
        tipo=tipo,
        criterios=criterios,
        score_a=round(score_a, 1),
        score_b=round(score_b, 1),
        vencedor_geral=vencedor,
        sintese=sintese,
        alerta_compatibilidade=None,
    )


def _sintese(
    a_obj: object, b_obj: object,
    criterios: list[CriterioScore],
    score_a: float, score_b: float,
    vencedor: VencedorCriterio,
) -> str:
    def _nome(o: object) -> str:
        return getattr(o, "emissor", None) or getattr(o, "nome_fundo", None) or getattr(o, "id", "?")

    nome_a, nome_b = _nome(a_obj), _nome(b_obj)
    pontos_a = [c.criterio for c in criterios if c.vencedor == "A"]
    pontos_b = [c.criterio for c in criterios if c.vencedor == "B"]
    curados = [c.criterio for c in criterios if c.flag_curado]

    if vencedor == "empate":
        cabeca = f"{nome_a} e {nome_b} estão empatados no score ponderado ({score_a:.0f} vs {score_b:.0f})."
    else:
        v = nome_a if vencedor == "A" else nome_b
        p = nome_b if vencedor == "A" else nome_a
        cabeca = f"{v} vence {p} no score ponderado ({score_a:.0f} vs {score_b:.0f})."

    det_a = f"A vence em: {', '.join(pontos_a)}." if pontos_a else ""
    det_b = f"B vence em: {', '.join(pontos_b)}." if pontos_b else ""
    aviso_curados = (
        f" Atenção: critérios com dado curado/neutro: {', '.join(curados)}."
        if curados else ""
    )
    return f"{cabeca} {det_a} {det_b}{aviso_curados}".strip()


# ============================================================
# API pública
# ============================================================

def comparar_ofertas(
    a, b,
    *,
    tipo: TipoComparacao,
    distribuicoes: Mapping[str, object] | None = None,
    cdi_anual: float = 10.50,
    ipca_anual: float = 4.50,
) -> ComparacaoScore:
    """Camada 1 — scoring head-to-head com payload v2 auditável.

    Args:
        a, b: ofertas a comparar. Tipo depende de `tipo`:
              - `rf`         → `Oferta`
              - `rv`         → `OfertaRV`
              - `fii_emissao`→ `EmissaoFII`
        tipo: variante do scoring (manual §2/§3/§4).
        distribuicoes: dicionário com séries históricas necessárias para
            critérios derivados. Chaves esperadas por variante:
            - rv: `volume_ofertas_24m: list[float]`,
                  `volume_coordenador_ytd: dict[chave, float]`,
                  `excess_return_setor: dict[setor, list[float]]`,
                  `excess_return_ibov: list[float]`.
            - fii_emissao: `volume_fii_24m`, `gestora_perfis_36m`,
                  `taxa_adm_fii_ativos`.
            Em produção, vem do agregador R160 (cache 90d).
            Em testes, fixture inline.
        cdi_anual, ipca_anual: usados só na variante RF (delega comparator).

    Returns:
        ComparacaoScore com payload `{valor, expressao, fonte_url,
        data_coleta, amostra, confianca}` por critério.
    """
    distribuicoes = distribuicoes or {}
    if tipo == "rf":
        if not isinstance(a, Oferta) or not isinstance(b, Oferta):
            raise TypeError("tipo='rf' exige duas instâncias de Oferta")
        return _comparar_rf(a, b, cdi_anual, ipca_anual)
    if tipo == "rv":
        if not isinstance(a, OfertaRV) or not isinstance(b, OfertaRV):
            raise TypeError("tipo='rv' exige duas instâncias de OfertaRV")
        return _comparar_rv(a, b, distribuicoes)
    if tipo == "fii_emissao":
        if not isinstance(a, EmissaoFII) or not isinstance(b, EmissaoFII):
            raise TypeError("tipo='fii_emissao' exige duas instâncias de EmissaoFII")
        return _comparar_fii(a, b, distribuicoes)
    raise ValueError(f"tipo inválido: {tipo!r}")
