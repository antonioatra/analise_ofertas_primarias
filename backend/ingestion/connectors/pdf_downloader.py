"""Download de prospecto PDF + persistência no SQLite (D22f).

Fluxo:
1. Baixa URL via httpx streaming → arquivo temporário.
2. Calcula SHA-256 sobre o conteúdo.
3. Se o sha já existe no `prospecto_pdf`, descarta o temporário e retorna
   o registro existente (dedup global).
4. Caso contrário, move para `backend/data/pdfs/<sha>.pdf` e insere a
   linha no banco via `RepoProspectoPDF.inserir_se_novo`.

Não tenta interpretar o conteúdo aqui — parsing fica no `pdf_extractor`
(D22g). Só garante que o blob está em disco com um id estável.
"""
from __future__ import annotations

import logging
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from backend.data.database import PDF_DIR
from backend.data.models_db import ProspectoPDF
from backend.data.repos import RepoProspectoPDF, sha256_de_arquivo

logger = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64; rv:121.0) Gecko/20100101 Firefox/121.0"
)

# PDF pequeno é prospecto suspeito (ou erro genérico salvo como PDF). Cota baixa
# pra não rejeitar capas/lâminas; gate real fica no validador de extração.
TAMANHO_MIN_BYTES = 50 * 1024  # 50 KB


class DownloadFalhou(RuntimeError):
    """Exceção fim-de-fila: rede inacessível ou conteúdo claramente inválido."""


# ============================================================
# ZIP → PDF (suporte ao endpoint SRE de download)
# ============================================================

_ZIP_MAGIC = b"PK\x03\x04"


def _eh_zip(path: Path) -> bool:
    """Detecta ZIP por magic bytes (mais robusto que content-type do servidor)."""
    try:
        with path.open("rb") as f:
            return f.read(4) == _ZIP_MAGIC
    except OSError:
        return False


def _extrair_pdf_do_zip(zip_path: Path) -> tuple[Path, int]:
    """Extrai o primeiro PDF interno para um arquivo tmp; retorna (path, bytes).

    A API SRE empacota 1 PDF por documento. Se vierem N PDFs (caso atípico),
    pega o maior — costuma ser o prospecto principal. Levanta `DownloadFalhou`
    se o ZIP for inválido ou não contiver PDF.
    """
    try:
        with zipfile.ZipFile(zip_path) as z:
            pdfs = [
                info for info in z.infolist()
                if info.filename.lower().endswith(".pdf") and not info.is_dir()
            ]
            if not pdfs:
                raise DownloadFalhou(f"ZIP sem PDF interno: {zip_path}")
            pdfs.sort(key=lambda i: i.file_size, reverse=True)
            alvo = pdfs[0]
            saida = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf.tmp")
            saida.close()
            with z.open(alvo) as src, open(saida.name, "wb") as dst:
                total = 0
                while True:
                    chunk = src.read(64 * 1024)
                    if not chunk:
                        break
                    dst.write(chunk)
                    total += len(chunk)
            return Path(saida.name), total
    except zipfile.BadZipFile as exc:
        raise DownloadFalhou(f"ZIP corrompido: {zip_path} — {exc}") from exc


@dataclass(frozen=True)
class ResultadoDownload:
    """O que o caller (script `baixar_prospectos`) precisa logar."""

    pdf: ProspectoPDF
    novo: bool          # True se este download criou a linha; False se já existia
    bytes_baixados: int


# ============================================================
# Streaming HTTP → arquivo temporário
# ============================================================

@retry(
    retry=retry_if_exception_type((httpx.HTTPError, httpx.TimeoutException)),
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=10),
    reraise=True,
)
def _baixar_para_tmp(url: str, *, timeout: float = 60.0) -> tuple[Path, int]:
    """Baixa em streaming para arquivo temporário; retorna (caminho, bytes)."""
    headers = {"User-Agent": USER_AGENT, "Accept": "application/pdf,*/*;q=0.8"}
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf.tmp")
    total = 0
    try:
        with httpx.stream(
            "GET", url, timeout=timeout, follow_redirects=True, headers=headers
        ) as r:
            r.raise_for_status()
            with open(tmp.name, "wb") as f:
                for chunk in r.iter_bytes(chunk_size=64 * 1024):
                    f.write(chunk)
                    total += len(chunk)
        return Path(tmp.name), total
    except Exception:
        # Limpa o tmp em caso de erro pra não vazar disco.
        try:
            Path(tmp.name).unlink(missing_ok=True)
        except OSError:
            pass
        raise


# ============================================================
# API pública
# ============================================================

def baixar_pdf(
    *,
    url: str,
    via_descoberta: str,
    repo_pdf: RepoProspectoPDF,
    cnpj_emissor: str | None = None,
    nome_emissor: str | None = None,
    categoria: str | None = None,
    pdf_dir: Path | None = None,
    tamanho_min_bytes: int = TAMANHO_MIN_BYTES,
) -> ResultadoDownload:
    """Baixa o PDF e persiste o registro.

    Args:
        url: URL pública do PDF.
        via_descoberta: 'emissor_url' | 'scraping_cvm' | 'fundos_cvm' — armazenado
            no DB para auditoria de cobertura por via.
        repo_pdf: repositório vivo (caller controla a sessão).
        cnpj_emissor, nome_emissor, categoria: metadados opcionais para popular
            a linha.
        pdf_dir: override de diretório (default `backend/data/pdfs/`).
        tamanho_min_bytes: defesa contra erro genérico salvo como PDF.

    Raises:
        DownloadFalhou: erro de rede após retries, ou arquivo claramente inválido.
    """
    pdf_dir = pdf_dir or PDF_DIR
    pdf_dir.mkdir(parents=True, exist_ok=True)

    try:
        tmp_path, total_bytes = _baixar_para_tmp(url)
    except httpx.HTTPError as exc:
        raise DownloadFalhou(f"HTTP error baixando {url}: {exc}") from exc

    try:
        # D22h.9 — Endpoint SRE entrega ZIP contendo o PDF. Detecta por magic
        # bytes (`PK\x03\x04`) e extrai o primeiro PDF interno. dedup pelo
        # sha do PDF (não do ZIP) — re-empacotamentos do mesmo PDF batem.
        if _eh_zip(tmp_path):
            extraido, novo_total = _extrair_pdf_do_zip(tmp_path)
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            tmp_path = extraido
            total_bytes = novo_total

        if total_bytes < tamanho_min_bytes:
            raise DownloadFalhou(
                f"Arquivo muito pequeno ({total_bytes} B < {tamanho_min_bytes} B); "
                f"provavelmente não é prospecto: {url}"
            )

        digest = sha256_de_arquivo(tmp_path)

        existente = repo_pdf.obter_por_sha256(digest)
        if existente is not None:
            logger.info(
                "PDF já existe (sha=%s, id=%s, via=%s); descartando download.",
                digest[:8], existente.id, existente.via_descoberta,
            )
            return ResultadoDownload(pdf=existente, novo=False, bytes_baixados=total_bytes)

        destino = pdf_dir / f"{digest}.pdf"
        # Move em vez de copy+delete (mesmo FS = atomic na maioria dos casos).
        tmp_path.replace(destino)
        tmp_path = None  # sinaliza pro finally que o arquivo já foi adotado

        pdf = repo_pdf.inserir_se_novo(
            sha256=digest,
            url_origem=url,
            via_descoberta=via_descoberta,
            path_local=str(destino),
            cnpj_emissor=cnpj_emissor,
            nome_emissor=nome_emissor,
            categoria=categoria,
        )
        return ResultadoDownload(pdf=pdf, novo=True, bytes_baixados=total_bytes)
    finally:
        # Se o move acima rodou, tmp_path foi setado a None; se não, limpa.
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
