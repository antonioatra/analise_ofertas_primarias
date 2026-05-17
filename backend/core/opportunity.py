"""Camada 3 — Composição score + anomaly → Oportunidade.

Decisão D14.5 (manual §6 + tarefas v4 linhas 149-158):

    oportunidade = anomaly_flag AND (
        score_qualidade ≥ mediana_tipo
        OR residual_anomalo_é_explicável
    )

Captura o ponto: *nem toda anomalia é oportunidade; nem toda oportunidade
vem de score alto*. Anomalias em critérios `confianca: baixa` ficam
*indicativas* (`acionavel=False`) — overfitting narrativo bloqueado por
construção (ver D12 §1).

Não-objetivos: este módulo não busca dados, não calcula scoring, não roda
detectores. Só compõe saídas das camadas 1 e 2 sob a regra acima.
"""
from __future__ import annotations

from statistics import median
from typing import Iterable, Sequence

from .anomaly import detectar_anomalias
from .models import AnomalyFlag, Oferta, Oportunidade, XAIDriver

# Critério emitido pelo detector 1 do anomaly.py — usado para reconhecer
# "residual anômalo" sem acoplar a strings literais espalhadas.
_PREFIXO_RESIDUAL = "residual_emissor::"


def _is_residual_explicavel(flag: AnomalyFlag) -> bool:
    """Residual anômalo é "explicável" se aponta mispricing favorável
    com confiança não-baixa.

    Convenção do detector 1: z>0 ⇔ residual_signed>0 ⇔ TEA paga acima do
    que curva+prazo+crédito+sentiment explicam ⇒ candidato a mispricing
    *favorável ao investidor*. z<0 sugere informação privada negativa
    (não-oportunidade do lado do comprador).
    """
    if not flag.criterio.startswith(_PREFIXO_RESIDUAL):
        return False
    if flag.confianca == "baixa":
        return False
    return flag.z_score > 0


def _mediana_score_por_tipo(ofertas: Sequence[Oferta]) -> dict[str, float]:
    """Mediana de `score_oportunidade` agrupada por `tipo`.

    Tipos com N<2 caem no fallback `score_oportunidade` da própria oferta
    (efetivamente desabilita o ramo "score≥mediana" pra esse tipo —
    `residual_anomalo_explicavel` ainda pode disparar).
    """
    por_tipo: dict[str, list[float]] = {}
    for o in ofertas:
        por_tipo.setdefault(o.tipo, []).append(o.score_oportunidade)
    return {tipo: median(vs) for tipo, vs in por_tipo.items() if len(vs) >= 2}


def compor_oportunidades(
    oferta: Oferta,
    flags: Iterable[AnomalyFlag],
    mediana_tipo: float,
) -> list[Oportunidade]:
    """Aplica a regra a cada flag emitida para a oferta. Retorna 0..N oportunidades.

    Pública para permitir testes injetando flags fabricadas (cobrir o ramo
    `confianca=baixa` sem depender da janela viva do anomaly).
    """
    oportunidades: list[Oportunidade] = []
    for flag in flags:
        score_acima = oferta.score_oportunidade >= mediana_tipo
        residual_explicavel = _is_residual_explicavel(flag)
        if not (score_acima or residual_explicavel):
            continue

        motivo: str
        if score_acima and residual_explicavel:
            motivo = "ambos"
        elif score_acima:
            motivo = "score_acima_da_mediana"
        else:
            motivo = "residual_anomalo_explicavel"

        acionavel = flag.confianca != "baixa"
        prefixo_aviso = "" if acionavel else "Indicativa (confiança baixa). "

        oportunidades.append(Oportunidade(
            oferta_id=oferta.id,
            emissor=oferta.emissor,
            tipo_oferta=oferta.tipo,
            flag=flag,
            score_qualidade=oferta.score_oportunidade,
            mediana_tipo=mediana_tipo,
            motivo=motivo,  # type: ignore[arg-type]
            acionavel=acionavel,
            explicacao=(
                f"{prefixo_aviso}{flag.explicacao} "
                f"Score da oferta {oferta.score_oportunidade:.0f} "
                f"vs mediana {mediana_tipo:.0f} no tipo {oferta.tipo}."
            ),
        ))
    return oportunidades


def detectar_oportunidades(
    ofertas: Sequence[Oferta],
    drivers_xai_por_oferta: dict[str, Sequence[XAIDriver]],
    distribuicoes: dict[str, object] | None = None,
    *,
    threshold_z: float = 2.0,
) -> list[Oportunidade]:
    """Roda anomaly em cada oferta e compõe oportunidades sob a regra D14.5.

    Args:
        ofertas: recorte de ofertas RF a avaliar (top do screener,
            relatório, etc.). Mediana de score é calculada sobre este
            conjunto, agrupada por `tipo`.
        drivers_xai_por_oferta: dict `oferta.id → drivers` da saída do
            `xai_explainer.explain_oferta_rf`. Ofertas ausentes do dict
            rodam anomaly com lista vazia (detector 1 simplesmente não emite).
        distribuicoes: idem `anomaly.detectar_anomalias` — chaves
            `residual_por_rating`, `spread_por_tipo`, `premio_secundario_dist`.
            Vazio → nenhuma anomalia → lista vazia (degradação consciente).
        threshold_z: corte de z para detectores. Padrão |z|≥2.

    Returns:
        Lista de `Oportunidade` ordenada por (acionavel desc, magnitude desc,
        score desc). Anomalias `confianca: baixa` aparecem ao fim com
        `acionavel=False`.
    """
    distribuicoes = distribuicoes or {}
    medianas = _mediana_score_por_tipo(ofertas)

    todas: list[Oportunidade] = []
    for oferta in ofertas:
        flags = detectar_anomalias(
            oferta,
            drivers_xai_por_oferta.get(oferta.id, []),
            distribuicoes=distribuicoes,
            threshold_z=threshold_z,
        )
        if not flags:
            continue
        mediana = medianas.get(oferta.tipo, oferta.score_oportunidade)
        todas.extend(compor_oportunidades(oferta, flags, mediana))

    _ORDEM_MAG = {"extrema": 0, "forte": 1, "moderada": 2}
    todas.sort(key=lambda o: (
        not o.acionavel,
        _ORDEM_MAG.get(o.flag.magnitude, 99),
        -o.score_qualidade,
    ))
    return todas
