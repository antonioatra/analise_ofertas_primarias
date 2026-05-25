"""Orquestrador end-to-end do pipeline de prospecto (D22g).

Recebe um `ProspectoPDF` já baixado (D22f produziu) e devolve uma
`ProspectoExtracao` persistida. Encadeia:

    PDF → pdf_extractor (texto + páginas-chave)
        → extraction_client (instructor + Groq)
        → prospecto_validador (gate §4.4)
        → repo.salvar (OK | QUARENTENA) ou descarta

Idempotência: se já existe extração `status='OK'` para o mesmo PDF +
modelo, o pipeline pula sem chamar o LLM. Re-rodar com modelo diferente
cria uma nova linha (coexistência permitida pelo D22e).

Política de erro:
- `pymupdf` ausente / PDF ilegível → marca FALHA no DB e retorna None.
- LLM cai (`LLMUnavailable`) → marca FALHA no DB e retorna None. NÃO
  derruba o caller — screener continua usando estimativa do D19.
- Validação rejeita 1 erro → DESCARTA (nada vai pro DB).
- Validação rejeita 2+ erros → QUARENTENA (vai pro DB para auditoria,
  mas `obter_por_numero_requerimento(status='OK')` não enxerga).
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from sqlalchemy.orm import Session

from backend.core.models import OfertaCVM
from backend.core.pdf_extractor import (
    extrair_texto,
    montar_texto_para_llm,
    selecionar_paginas_termos,
)
from backend.core.prospecto_schemas import (
    TermosEmissaoFII,
    TermosOfertaRF,
    TermosOfertaRV,
)
from backend.core.prospecto_validador import (
    TipoOferta,
    ValidationResult,
    validar,
)
from backend.data.models_db import ProspectoExtracao, ProspectoPDF
from backend.data.repos import RepoProspectoExtracao, RepoProspectoPDF
from backend.ml.extraction_client import (
    DEFAULT_EXTRACTION_MODEL,
    extrair_termos_fii,
    extrair_termos_rf,
    extrair_termos_rv,
)
from backend.ml.llm_client import LLMUnavailable

logger = logging.getLogger(__name__)


# ============================================================
# Tipo de retorno
# ============================================================

ResultadoPipeline = Literal["OK", "DESCARTADA", "QUARENTENA", "FALHA", "PULADA"]


@dataclass(frozen=True)
class ResumoPipeline:
    """O que o caller (`scripts/extrair_batch.py`) precisa logar."""

    resultado: ResultadoPipeline
    extracao: ProspectoExtracao | None
    erros: list[str]

    @property
    def usavel(self) -> bool:
        return self.resultado == "OK" and self.extracao is not None


# ============================================================
# API pública
# ============================================================

def processar_oferta(
    *,
    cvm: OfertaCVM,
    pdf: ProspectoPDF,
    session: Session,
    tipo: TipoOferta | None = None,
    modelo: str | None = None,
    forcar: bool = False,
) -> ResumoPipeline:
    """Roda PDF → LLM → validação → DB para uma única oferta.

    Args:
        cvm: oferta correspondente (chave `numero_requerimento` + `cnpj_emissor`).
        pdf: `ProspectoPDF` já persistido em D22f (com `path_local`).
        session: sessão SQLAlchemy viva (caller controla commit).
        tipo: 'rf' | 'fii'. Default infere de `cvm.valor_mobiliario`.
        modelo: override do modelo do Groq (default `GROQ_EXTRACTION_MODEL`).
        forcar: se True, ignora idempotência e re-extrai mesmo com OK existente.

    Returns:
        `ResumoPipeline` com resultado e a extração (se houver). Não levanta —
        falhas viram `resultado='FALHA'` para o batch continuar.
    """
    tipo = tipo or _inferir_tipo(cvm)
    modelo = modelo or DEFAULT_EXTRACTION_MODEL

    repo_ext = RepoProspectoExtracao(session)

    # 1. Idempotência — pula se já temos OK pro (pdf, modelo)
    if not forcar:
        existente = _existe_ok_para_pdf_modelo(session, pdf.id, modelo)
        if existente is not None:
            logger.info(
                "Extração OK já existe para pdf_id=%s modelo=%s; pulando.",
                pdf.id, modelo,
            )
            return ResumoPipeline(resultado="PULADA", extracao=existente, erros=[])

    # 2. Extrai texto do PDF (pymupdf → pdfplumber se preciso)
    try:
        paginas = extrair_texto(pdf.path_local)
    except (FileNotFoundError, RuntimeError) as exc:
        logger.warning("Falha ao extrair texto de %s: %s", pdf.path_local, exc)
        return _gravar_falha(
            repo_ext, pdf, cvm, modelo,
            erros=[f"pdf_extract_failed: {exc}"],
        )

    selecionadas = selecionar_paginas_termos(paginas, tipo=tipo)
    if not selecionadas:
        logger.warning(
            "Nenhuma página-chave encontrada em %s (tipo=%s); marcando FALHA.",
            pdf.path_local, tipo,
        )
        return _gravar_falha(
            repo_ext, pdf, cvm, modelo,
            erros=["nenhuma página-chave bate com termos-alvo"],
        )

    texto_para_llm = montar_texto_para_llm(selecionadas)

    # 3. LLM
    try:
        if tipo == "rf":
            termos_obj: TermosOfertaRF | TermosEmissaoFII | TermosOfertaRV = extrair_termos_rf(texto_para_llm)
        elif tipo == "rv":
            termos_obj = extrair_termos_rv(texto_para_llm)
        else:
            termos_obj = extrair_termos_fii(texto_para_llm)
    except LLMUnavailable as exc:
        logger.warning("LLM indisponível para %s: %s", cvm.numero_requerimento, exc)
        return _gravar_falha(
            repo_ext, pdf, cvm, modelo,
            erros=[f"llm_unavailable: {exc}"],
        )

    raw_response = termos_obj.model_dump_json()

    # 4. Validação
    resultado_val = validar(termos_obj, tipo)
    logger.info(
        "Validação para %s: erros=%d avisos=%d decisao=%s",
        cvm.numero_requerimento, resultado_val.n_erros, len(resultado_val.avisos),
        resultado_val.decisao,
    )

    if resultado_val.decisao == "DESCARTAR":
        # Não escreve no DB — caller mantém estimativa do D19.
        return ResumoPipeline(
            resultado="DESCARTADA", extracao=None, erros=resultado_val.erros,
        )

    if resultado_val.decisao == "QUARENTENA":
        ext = repo_ext.quarentenar(
            prospecto_pdf_id=pdf.id,
            numero_requerimento=cvm.numero_requerimento,
            cnpj_emissor=cvm.cnpj_emissor or "",
            llm_model=modelo,
            validation_errors=json.dumps(resultado_val.erros, ensure_ascii=False),
            llm_raw_response=raw_response,
        )
        return ResumoPipeline(
            resultado="QUARENTENA", extracao=ext, erros=resultado_val.erros,
        )

    # 5. OK — salva extração utilizável
    termos_db = _termos_para_db(termos_obj, tipo, resultado_val)
    confidence = resultado_val.confidence(tem_trecho=_tem_trecho(termos_obj, tipo))

    ext = repo_ext.salvar(
        prospecto_pdf_id=pdf.id,
        numero_requerimento=cvm.numero_requerimento,
        cnpj_emissor=cvm.cnpj_emissor or "",
        llm_model=modelo,
        extraction_status="OK",
        extraction_confidence=confidence,
        termos=termos_db,
        validation_errors=(
            json.dumps(resultado_val.avisos, ensure_ascii=False)
            if resultado_val.avisos else None
        ),
        llm_raw_response=raw_response,
    )
    return ResumoPipeline(resultado="OK", extracao=ext, erros=[])


# ============================================================
# Helpers internos
# ============================================================

def _inferir_tipo(cvm: OfertaCVM) -> TipoOferta:
    """Heurística simples sobre `valor_mobiliario`."""
    vm = (cvm.valor_mobiliario or "").upper()
    if "FII" in vm or "FUNDO" in vm:
        return "fii"
    # Ações ordinárias/preferenciais, BDR, units → RV (D22-polish.15 / §6.1).
    if "AÇ" in vm or "ACAO" in vm or "BDR" in vm or "UNIT" in vm:
        return "rv"
    return "rf"


def _tem_trecho(
    termos: TermosOfertaRF | TermosEmissaoFII | TermosOfertaRV,
    tipo: TipoOferta,
) -> bool:
    if tipo == "rf":
        trecho = getattr(termos, "trecho_da_taxa", None)
    elif tipo == "rv":
        trecho = getattr(termos, "trecho_dos_termos", None)
    else:
        trecho = getattr(termos, "trecho_da_taxa_adm", None)
    return bool(trecho and trecho.strip())


def _existe_ok_para_pdf_modelo(
    session: Session, pdf_id: int, modelo: str
) -> ProspectoExtracao | None:
    """Olha direto a tabela pra checar idempotência por (pdf_id, modelo)."""
    from sqlalchemy import select

    return session.scalar(
        select(ProspectoExtracao).where(
            ProspectoExtracao.prospecto_pdf_id == pdf_id,
            ProspectoExtracao.llm_model == modelo,
            ProspectoExtracao.extraction_status == "OK",
        )
    )


def _gravar_falha(
    repo_ext: RepoProspectoExtracao,
    pdf: ProspectoPDF,
    cvm: OfertaCVM,
    modelo: str,
    *,
    erros: list[str],
) -> ResumoPipeline:
    """Persiste FALHA na auditoria (re-tentável com modelo diferente)."""
    ext = repo_ext.salvar(
        prospecto_pdf_id=pdf.id,
        numero_requerimento=cvm.numero_requerimento,
        cnpj_emissor=cvm.cnpj_emissor or "",
        llm_model=modelo,
        extraction_status="FALHA",
        extraction_confidence="baixa",
        validation_errors=json.dumps(erros, ensure_ascii=False),
    )
    return ResumoPipeline(resultado="FALHA", extracao=ext, erros=erros)


# ============================================================
# Achatamento: Pydantic → kwargs do RepoProspectoExtracao.salvar
# ============================================================

def _termos_para_db(
    termos: TermosOfertaRF | TermosEmissaoFII | TermosOfertaRV,
    tipo: TipoOferta,
    val: ValidationResult,
) -> dict:
    """Converte os schemas Pydantic para o dict que o repo espera.

    Faz duas decisões importantes:
    - Resolve `taxa` + `unidade` a partir dos campos mutuamente exclusivos
      (spread_pp, percentual_cdi, taxa_prefixada_pct).
    - Serializa `coordenadores_demais` (lista) como JSON string — a
      coluna no DB é TEXT.
    """
    if tipo == "rf":
        t: TermosOfertaRF = termos  # type: ignore[assignment]
        taxa, unidade = _resolver_taxa_rf(t)
        return {
            "taxa": taxa,
            "unidade": unidade,
            "indexador": val.indexador_normalizado,
            "spread_pp": t.spread_pp,
            "prazo_meses": t.prazo_meses,
            "ticket_minimo_brl": t.ticket_minimo_brl,
            "rating_emissao": t.rating_emissao,
            "rating_agencia": t.rating_agencia,
            "coordenador_lider": t.coordenador_lider,
            "coordenadores_demais": (
                json.dumps(t.coordenadores_demais, ensure_ascii=False)
                if t.coordenadores_demais else None
            ),
            "garantias": t.garantias_resumo,
            "lastro_descricao": t.lastro_descricao,
            "taxa_pagina": t.pagina_da_taxa,
            "taxa_trecho": t.trecho_da_taxa,
        }

    if tipo == "rv":
        r: TermosOfertaRV = termos  # type: ignore[assignment]
        return {
            "preco_minimo": r.preco_minimo,
            "preco_maximo": r.preco_maximo,
            "preco_definido": r.preco_definido,
            "lockup_meses": r.lockup_meses,
            "qtd_acoes_existentes": r.qtd_acoes_existentes,
            "free_float_pos_pct": r.free_float_pos_pct,
            "lote_suplementar_pct": r.lote_suplementar_pct,
            "lote_adicional_pct": r.lote_adicional_pct,
            "destinacao_recursos_pdf": r.destinacao_recursos,
            "coordenador_lider": r.coordenador_lider,
            "coordenadores_demais": (
                json.dumps(r.coordenadores_demais, ensure_ascii=False)
                if r.coordenadores_demais else None
            ),
            "taxa_pagina": r.pagina_dos_termos,
            "taxa_trecho": r.trecho_dos_termos,
        }

    f: TermosEmissaoFII = termos  # type: ignore[assignment]
    return {
        "taxa_administracao_anual_pct": f.taxa_administracao_anual_pct,
        "segmento_prospecto": f.segmento_prospecto,
        "politica_distribuicao": f.politica_distribuicao,
        "ticket_minimo_brl": f.ticket_minimo_brl,
        "coordenador_lider": f.coordenador_lider,
        "coordenadores_demais": (
            json.dumps(f.coordenadores_demais, ensure_ascii=False)
            if f.coordenadores_demais else None
        ),
        "taxa_pagina": f.pagina_da_taxa_adm,
        "taxa_trecho": f.trecho_da_taxa_adm,
    }


def _resolver_taxa_rf(t: TermosOfertaRF) -> tuple[float | None, str | None]:
    """Decide qual campo vira `taxa` no DB e qual unidade representar.

    Prioridade: spread_pp (CDI ou IPCA+) > percentual_cdi > taxa_prefixada.
    Validador já garante que spread/% CDI não coexistem.
    """
    if t.spread_pp is not None:
        return float(t.spread_pp), "pp"
    if t.percentual_cdi is not None:
        return float(t.percentual_cdi), "% CDI"
    if t.taxa_prefixada_pct is not None:
        return float(t.taxa_prefixada_pct), "% a.a."
    return None, None
