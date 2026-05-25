"""ORM SQLAlchemy 2.0 do pipeline de prospecto (D22e).

Duas tabelas:

- `prospecto_pdf` — 1 linha por PDF baixado. SHA-256 garante dedup; o blob
  vive em `backend/data/pdfs/<sha>.pdf`.
- `prospecto_extracao` — 1 linha por tentativa de extração estruturada
  (LLM). Separar do PDF permite re-extrair com modelos melhores sem
  rebaixar; `extracted_at` + `llm_model` versionam o histórico.

Chave de join com `OfertaCVM` (R160 enriquecido em D22b/D22c-fii) é
`numero_requerimento` — o mesmo identificador exposto pela CVM.

Esquema do pipeline de extração de prospecto descrito em `docs/SOLUCAO_TECNICA.md`.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.data.database import Base

# ============================================================
# Tipos canônicos (literais documentados)
# ============================================================

ViaDescoberta = Literal["emissor_url", "scraping_cvm", "fundos_cvm"]
ExtractionStatus = Literal["OK", "QUARENTENA", "FALHA"]
ExtractionConfidence = Literal["alta", "media", "baixa"]


# ============================================================
# Tabela: prospecto_pdf
# ============================================================

class ProspectoPDF(Base):
    """PDF de prospecto baixado, dedupado por SHA-256."""

    __tablename__ = "prospecto_pdf"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    url_origem: Mapped[str] = mapped_column(Text, nullable=False)
    via_descoberta: Mapped[str] = mapped_column(String(32), nullable=False)
    cnpj_emissor: Mapped[str | None] = mapped_column(String(20), nullable=True)
    nome_emissor: Mapped[str | None] = mapped_column(String(255), nullable=True)
    categoria: Mapped[str | None] = mapped_column(String(64), nullable=True)
    data_documento: Mapped[date | None] = mapped_column(Date, nullable=True)
    path_local: Mapped[str] = mapped_column(Text, nullable=False)
    paginas: Mapped[int | None] = mapped_column(Integer, nullable=True)
    baixado_em: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.current_timestamp()
    )

    extracoes: Mapped[list["ProspectoExtracao"]] = relationship(
        back_populates="pdf", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_prospecto_pdf_cnpj", "cnpj_emissor", "data_documento"),
    )

    def __repr__(self) -> str:  # pragma: no cover — debug only
        return f"<ProspectoPDF id={self.id} sha={self.sha256[:8]} via={self.via_descoberta}>"


# ============================================================
# Tabela: prospecto_extracao
# ============================================================

class ProspectoExtracao(Base):
    """Tentativa de extração estruturada (LLM) sobre um PDF.

    Pode haver múltiplas linhas por PDF (re-extração com modelo melhor).
    A camada de leitura sempre pega a mais recente com `status='OK'`.
    """

    __tablename__ = "prospecto_extracao"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    prospecto_pdf_id: Mapped[int] = mapped_column(
        ForeignKey("prospecto_pdf.id", ondelete="CASCADE"), nullable=False
    )
    numero_requerimento: Mapped[str] = mapped_column(String(64), nullable=False)
    cnpj_emissor: Mapped[str] = mapped_column(String(20), nullable=False)

    # --- Termos extraídos (todos opcionais) ---
    taxa: Mapped[float | None] = mapped_column(nullable=True)
    unidade: Mapped[str | None] = mapped_column(String(16), nullable=True)
    indexador: Mapped[str | None] = mapped_column(String(16), nullable=True)
    spread_pp: Mapped[float | None] = mapped_column(nullable=True)
    prazo_meses: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ticket_minimo_brl: Mapped[float | None] = mapped_column(nullable=True)
    rating_emissao: Mapped[str | None] = mapped_column(String(32), nullable=True)
    rating_agencia: Mapped[str | None] = mapped_column(String(32), nullable=True)
    coordenador_lider: Mapped[str | None] = mapped_column(String(255), nullable=True)
    coordenadores_demais: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON array
    garantias: Mapped[str | None] = mapped_column(Text, nullable=True)
    lastro_descricao: Mapped[str | None] = mapped_column(Text, nullable=True)

    # --- FII-only ---
    taxa_administracao_anual_pct: Mapped[float | None] = mapped_column(nullable=True)
    segmento_prospecto: Mapped[str | None] = mapped_column(String(64), nullable=True)
    politica_distribuicao: Mapped[str | None] = mapped_column(Text, nullable=True)

    # --- RV-only (6.1, polish.15) — extraídos por `extrair_termos_rv`.
    # Faixa indicativa, lock-up, diluição, lote suplementar/adicional e
    # destinação dos recursos. Coexistem com taxa/segmento (linha rdv vs rf vs fii
    # se distingue pelo tipo da oferta, não pela presença de campos).
    preco_minimo: Mapped[float | None] = mapped_column(nullable=True)
    preco_maximo: Mapped[float | None] = mapped_column(nullable=True)
    preco_definido: Mapped[float | None] = mapped_column(nullable=True)
    lockup_meses: Mapped[int | None] = mapped_column(Integer, nullable=True)
    qtd_acoes_existentes: Mapped[float | None] = mapped_column(nullable=True)
    free_float_pos_pct: Mapped[float | None] = mapped_column(nullable=True)
    lote_suplementar_pct: Mapped[float | None] = mapped_column(nullable=True)
    lote_adicional_pct: Mapped[float | None] = mapped_column(nullable=True)
    destinacao_recursos_pdf: Mapped[str | None] = mapped_column(Text, nullable=True)

    # --- Citação para auditabilidade ---
    taxa_pagina: Mapped[int | None] = mapped_column(Integer, nullable=True)
    taxa_trecho: Mapped[str | None] = mapped_column(Text, nullable=True)

    # --- Auditoria ---
    extraction_status: Mapped[str] = mapped_column(String(16), nullable=False)
    extraction_confidence: Mapped[str] = mapped_column(String(8), nullable=False)
    validation_errors: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON
    extracted_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.current_timestamp()
    )
    llm_model: Mapped[str] = mapped_column(String(64), nullable=False)
    llm_raw_response: Mapped[str | None] = mapped_column(Text, nullable=True)

    pdf: Mapped[ProspectoPDF] = relationship(back_populates="extracoes")

    __table_args__ = (
        Index("ix_prospecto_extracao_numero_req", "numero_requerimento"),
        Index("ix_prospecto_extracao_status", "extraction_status"),
        # Garante 1 extração viva por (pdf, modelo). Re-extrair com mesmo modelo
        # sobrescreve via repo.salvar (upsert). Modelos diferentes coexistem.
        UniqueConstraint("prospecto_pdf_id", "llm_model", name="uq_extracao_pdf_modelo"),
    )

    def __repr__(self) -> str:  # pragma: no cover — debug only
        return (
            f"<ProspectoExtracao id={self.id} req={self.numero_requerimento} "
            f"status={self.extraction_status} conf={self.extraction_confidence}>"
        )
