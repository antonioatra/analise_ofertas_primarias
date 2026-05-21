"""Testes do pdf_downloader (D22f).

Não baixa nada real: monkeypatch de `_baixar_para_tmp` para escrever o
arquivo direto no `tmp_path`.
"""
from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.data.database import Base
from backend.data.repos import RepoProspectoPDF
from backend.ingestion.connectors import pdf_downloader as dl_mod
from backend.ingestion.connectors.pdf_downloader import DownloadFalhou, baixar_pdf


@pytest.fixture
def session() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as s:
        yield s


def _patch_baixar(monkeypatch, conteudo: bytes):
    """Substitui _baixar_para_tmp por um stub que escreve `conteudo` num tmpfile."""
    def fake(url: str, *, timeout: float = 60.0):
        import tempfile
        f = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf.tmp")
        try:
            f.write(conteudo)
        finally:
            f.close()
        return Path(f.name), len(conteudo)
    monkeypatch.setattr(dl_mod, "_baixar_para_tmp", fake)


# ============================================================
# Happy path + dedup
# ============================================================

def test_baixar_novo_persiste_e_grava_arquivo(monkeypatch, tmp_path: Path, session: Session):
    conteudo = b"%PDF-1.7" + b"x" * (60 * 1024)  # > TAMANHO_MIN_BYTES
    _patch_baixar(monkeypatch, conteudo)

    repo = RepoProspectoPDF(session)
    res = baixar_pdf(
        url="https://x.com/prospecto.pdf",
        via_descoberta="scraping_cvm",
        repo_pdf=repo,
        cnpj_emissor="00.000.000/0001-00",
        nome_emissor="Emissora X",
        categoria="Prospecto Definitivo",
        pdf_dir=tmp_path,
    )
    assert res.novo is True
    assert res.bytes_baixados == len(conteudo)
    destino = tmp_path / f"{res.pdf.sha256}.pdf"
    assert destino.exists()
    assert destino.read_bytes() == conteudo
    assert res.pdf.via_descoberta == "scraping_cvm"
    assert res.pdf.categoria == "Prospecto Definitivo"


def test_baixar_dedup_quando_sha_ja_existe(monkeypatch, tmp_path: Path, session: Session):
    conteudo = b"%PDF-1.7" + b"y" * (60 * 1024)
    _patch_baixar(monkeypatch, conteudo)

    repo = RepoProspectoPDF(session)
    r1 = baixar_pdf(
        url="https://x.com/a.pdf", via_descoberta="emissor_url",
        repo_pdf=repo, pdf_dir=tmp_path,
    )
    r2 = baixar_pdf(
        url="https://outro.com/duplicado.pdf", via_descoberta="scraping_cvm",
        repo_pdf=repo, pdf_dir=tmp_path,
    )
    assert r1.novo is True and r2.novo is False
    assert r1.pdf.id == r2.pdf.id
    # url_origem permanece o da primeira inserção (dedup não reescreve)
    assert r2.pdf.url_origem == "https://x.com/a.pdf"
    # arquivo único em disco
    arquivos = list(tmp_path.glob("*.pdf"))
    assert len(arquivos) == 1


# ============================================================
# Rejeições
# ============================================================

def test_baixar_arquivo_muito_pequeno_rejeita(monkeypatch, tmp_path: Path, session: Session):
    _patch_baixar(monkeypatch, b"erro 404")
    repo = RepoProspectoPDF(session)
    with pytest.raises(DownloadFalhou, match="muito pequeno"):
        baixar_pdf(
            url="https://x.com/erro.pdf",
            via_descoberta="emissor_url",
            repo_pdf=repo,
            pdf_dir=tmp_path,
        )
    # nada persistido nem em disco nem no DB
    assert list(tmp_path.glob("*.pdf")) == []
    assert session.query(dl_mod.ProspectoPDF).count() == 0


def test_baixar_http_error_propaga_como_download_falhou(monkeypatch, tmp_path: Path, session: Session):
    import httpx

    def boom(*a, **kw):
        raise httpx.ConnectError("conexão recusada")
    monkeypatch.setattr(dl_mod, "_baixar_para_tmp", boom)

    repo = RepoProspectoPDF(session)
    with pytest.raises(DownloadFalhou):
        baixar_pdf(
            url="https://x.com/a.pdf",
            via_descoberta="scraping_cvm",
            repo_pdf=repo,
            pdf_dir=tmp_path,
        )
