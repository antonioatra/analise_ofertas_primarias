"""Repositórios (camada de acesso) sobre o SQLite.

Não falamos com SQL bruto fora daqui — o resto do pipeline (downloader,
pipeline de extração, mapper `cvm_to_oferta`) consome estas APIs.

Convenção: cada repo recebe `Session` no construtor, **não** abre transação.
Quem chama controla o commit (`with sessao(): ...` em scripts; FastAPI
gerencia via dependency injection mais tarde).
"""
from __future__ import annotations

import hashlib
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.data.models_db import ProspectoExtracao, ProspectoPDF


# ============================================================
# Util — hash de arquivo
# ============================================================

def sha256_de_bytes(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def sha256_de_arquivo(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ============================================================
# RepoProspectoPDF
# ============================================================

class RepoProspectoPDF:
    def __init__(self, session: Session) -> None:
        self.s = session

    def obter_por_sha256(self, sha256: str) -> ProspectoPDF | None:
        return self.s.scalar(
            select(ProspectoPDF).where(ProspectoPDF.sha256 == sha256)
        )

    def inserir_se_novo(
        self,
        *,
        sha256: str,
        url_origem: str,
        via_descoberta: str,
        path_local: str,
        cnpj_emissor: str | None = None,
        nome_emissor: str | None = None,
        categoria: str | None = None,
        data_documento: date | None = None,
        paginas: int | None = None,
    ) -> ProspectoPDF:
        """Insere o PDF se o sha256 ainda não existe; retorna o registro vivo."""
        existente = self.obter_por_sha256(sha256)
        if existente is not None:
            return existente

        pdf = ProspectoPDF(
            sha256=sha256,
            url_origem=url_origem,
            via_descoberta=via_descoberta,
            path_local=path_local,
            cnpj_emissor=cnpj_emissor,
            nome_emissor=nome_emissor,
            categoria=categoria,
            data_documento=data_documento,
            paginas=paginas,
        )
        self.s.add(pdf)
        self.s.flush()  # garante pdf.id sem precisar de commit
        return pdf


# ============================================================
# RepoProspectoExtracao
# ============================================================

class RepoProspectoExtracao:
    def __init__(self, session: Session) -> None:
        self.s = session

    # ---- leitura -----------------------------------------------------

    def obter_por_numero_requerimento(
        self, numero_requerimento: str, *, status: str = "OK"
    ) -> ProspectoExtracao | None:
        """Pega a extração mais recente para o `numero_requerimento` no status pedido.

        Usado pelo mapper `cvm_to_oferta` para decidir entre taxa real e
        estimativa. Default `status='OK'` — quem precisar inspecionar
        QUARENTENA passa explicitamente.
        """
        return self.s.scalar(
            select(ProspectoExtracao)
            .where(
                ProspectoExtracao.numero_requerimento == numero_requerimento,
                ProspectoExtracao.extraction_status == status,
            )
            .order_by(ProspectoExtracao.extracted_at.desc())
            .limit(1)
        )

    def listar_por_status(self, status: str) -> list[ProspectoExtracao]:
        return list(
            self.s.scalars(
                select(ProspectoExtracao)
                .where(ProspectoExtracao.extraction_status == status)
                .order_by(ProspectoExtracao.extracted_at.desc())
            )
        )

    # ---- escrita -----------------------------------------------------

    def salvar(
        self,
        *,
        prospecto_pdf_id: int,
        numero_requerimento: str,
        cnpj_emissor: str,
        llm_model: str,
        extraction_status: str,
        extraction_confidence: str,
        termos: dict[str, Any] | None = None,
        validation_errors: str | None = None,
        llm_raw_response: str | None = None,
    ) -> ProspectoExtracao:
        """Upsert por (prospecto_pdf_id, llm_model).

        Mesma combinação rodada de novo sobrescreve a linha existente —
        evita explosão de tentativas idênticas. Modelos diferentes coexistem
        (auditoria histórica).
        """
        termos = termos or {}
        existente = self.s.scalar(
            select(ProspectoExtracao).where(
                ProspectoExtracao.prospecto_pdf_id == prospecto_pdf_id,
                ProspectoExtracao.llm_model == llm_model,
            )
        )

        campos: dict[str, Any] = {
            "numero_requerimento": numero_requerimento,
            "cnpj_emissor": cnpj_emissor,
            "extraction_status": extraction_status,
            "extraction_confidence": extraction_confidence,
            "validation_errors": validation_errors,
            "llm_raw_response": llm_raw_response,
            **termos,
        }

        if existente is None:
            ext = ProspectoExtracao(
                prospecto_pdf_id=prospecto_pdf_id,
                llm_model=llm_model,
                **campos,
            )
            self.s.add(ext)
            self.s.flush()
            return ext

        for k, v in campos.items():
            setattr(existente, k, v)
        existente.extracted_at = datetime.now(UTC).replace(tzinfo=None)
        self.s.flush()
        return existente

    def quarentenar(
        self,
        *,
        prospecto_pdf_id: int,
        numero_requerimento: str,
        cnpj_emissor: str,
        llm_model: str,
        validation_errors: str,
        llm_raw_response: str | None = None,
    ) -> ProspectoExtracao:
        """Atalho para salvar com status=QUARENTENA e confidence=baixa.

        Mantém auditoria do que o LLM devolveu mesmo sem promover para uso.
        """
        return self.salvar(
            prospecto_pdf_id=prospecto_pdf_id,
            numero_requerimento=numero_requerimento,
            cnpj_emissor=cnpj_emissor,
            llm_model=llm_model,
            extraction_status="QUARENTENA",
            extraction_confidence="baixa",
            validation_errors=validation_errors,
            llm_raw_response=llm_raw_response,
        )
