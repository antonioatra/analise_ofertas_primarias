"""D22h — CLI batch: roda pipeline de extração de prospecto (D22g) em lote.

Para cada `ProspectoPDF` já baixado pelo D22f que ainda **não tem extração
`OK`** com o modelo alvo, dispara `processar_oferta`. Idempotente: re-rodar
não re-extrai o que já está OK (override via `--forcar`).

A oferta CVM correspondente é resolvida via `numero_requerimento` (chave
de join), batendo no R160 ao vivo. Se não encontrar (oferta encerrada,
fora do top), o PDF é pulado com status `SEM_OFERTA`.

No fim escreve CSV de cobertura e imprime resumo:

    Total: N
      OK: 17 (>= 15 ✓ critério §10)
      QUARENTENA: 4
      FALHA: 2
      DESCARTADA: 1
      PULADA: 6
      SEM_OFERTA: 0

Uso:
    python -m scripts.extrair_batch --tipo rf --limite 50
    python -m scripts.extrair_batch --tipo fii --forcar
    python -m scripts.extrair_batch --tipo all --csv backend/data/cobertura/d22h.csv

Rodar a partir da raiz do projeto.
"""
from __future__ import annotations

import argparse
import csv
import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Iterable, Literal

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Carrega backend/.env (mesma lógica do api/main.py) para GROQ_API_KEY.
try:
    from dotenv import load_dotenv  # type: ignore[import-not-found]
    for _path in (ROOT / "backend" / ".env", ROOT / ".env.local", ROOT / ".env"):
        if _path.exists():
            load_dotenv(_path, override=False)
except ImportError:
    pass

from sqlalchemy import select  # noqa: E402

from backend.core.models import OfertaCVM  # noqa: E402
from backend.core.prospecto_pipeline import (  # noqa: E402
    ResumoPipeline,
    processar_oferta,
)
from backend.data.database import sessao  # noqa: E402
from backend.data.models_db import ProspectoExtracao, ProspectoPDF  # noqa: E402
from backend.ingestion.connectors.cvm import (  # noqa: E402
    fetch_emissoes_fii_cvm,
    fetch_ofertas_cvm,
    fetch_ofertas_rv_cvm,
)
from backend.ml.extraction_client import DEFAULT_EXTRACTION_MODEL  # noqa: E402

logger = logging.getLogger("extrair_batch")

Tipo = Literal["rf", "fii", "rv", "all"]

CSV_COLS = (
    "numero_requerimento",
    "emissor",
    "cnpj_emissor",
    "tipo",
    "sha256",
    "url_pdf",
    "resultado",        # OK | QUARENTENA | FALHA | DESCARTADA | PULADA | SEM_OFERTA
    "confidence",
    "taxa",
    "unidade",
    "indexador",
    "pagina",
    "erros",
)

# Heurística de tipo a partir do `valor_mobiliario` da R160 (espelha
# `_inferir_tipo` do `prospecto_pipeline.py`). Mantida local para evitar
# import privado e para tornar o filtro `--tipo` consistente com o pipeline.
def _tipo_pipeline(valor_mob: str | None) -> Literal["rf", "fii", "rv"]:
    vm = (valor_mob or "").upper()
    if "FII" in vm or "FUNDO" in vm:
        return "fii"
    if "AÇ" in vm or "ACAO" in vm or "BDR" in vm or "UNIT" in vm:
        return "rv"
    return "rf"


# ============================================================
# Resolução: PDFs pendentes + OfertaCVM correspondente
# ============================================================

def _carregar_index_cvm() -> dict[str, OfertaCVM]:
    """Constrói índice `numero_requerimento → OfertaCVM` para todas as ofertas
    em distribuição (RF + FII). Cache local da sessão (sem hit secundário).
    """
    idx: dict[str, OfertaCVM] = {}
    try:
        for o in fetch_ofertas_cvm(apenas_em_distribuicao=True, limit=500):
            idx[o.numero_requerimento] = o
    except Exception as exc:  # noqa: BLE001
        logger.warning("fetch_ofertas_cvm falhou (%s); índice RF parcial.", exc)
    try:
        for o in fetch_emissoes_fii_cvm(apenas_em_distribuicao=True, limit=500):
            idx[o.numero_requerimento] = o
    except Exception as exc:  # noqa: BLE001
        logger.warning("fetch_emissoes_fii_cvm falhou (%s); índice FII parcial.", exc)
    # 6.1 — também indexa ofertas RV (IPO/Follow-on/BDR). RV é universo
    # pequeno, dezenas/ano — limit 200 é mais que suficiente.
    try:
        rv = fetch_ofertas_rv_cvm(apenas_em_distribuicao=False, limit=200)
        for o_rv in rv:
            # Reusa OfertaCVM stub mínimo (campos chave pra resolver no DB).
            cnpj_norm = (o_rv.cnpj or "").replace(".", "").replace("/", "").replace("-", "")
            num_req = o_rv.id.removeprefix("RV-CVM-")
            idx[num_req] = OfertaCVM(
                numero_requerimento=num_req,
                valor_mobiliario=o_rv.tipo_valor_mobiliario or "Ações",
                nome_emissor=o_rv.emissor,
                cnpj_emissor=cnpj_norm or None,
                nome_lider=o_rv.coordenador_lider,
                tipo_oferta="PRIMARIA",
                data_registro=o_rv.data_inicio,
                data_encerramento=o_rv.data_fim,
                status=o_rv.status,
            )
    except Exception as exc:  # noqa: BLE001
        logger.warning("fetch_ofertas_rv_cvm falhou (%s); índice RV parcial.", exc)
    return idx


def _pdfs_para_processar(
    session,
    *,
    modelo: str,
    forcar: bool,
    limite: int,
) -> list[ProspectoPDF]:
    """PDFs no DB sem extração OK para `modelo` (a menos que `forcar=True`).

    Ordenação: mais recentes primeiro (`baixado_em DESC`) — top do batch
    tende a ser as ofertas mais quentes.
    """
    stmt = select(ProspectoPDF).order_by(ProspectoPDF.baixado_em.desc())
    if limite > 0:
        stmt = stmt.limit(limite)
    todos = list(session.scalars(stmt))

    if forcar:
        return todos

    out: list[ProspectoPDF] = []
    for pdf in todos:
        ja_ok = session.scalar(
            select(ProspectoExtracao).where(
                ProspectoExtracao.prospecto_pdf_id == pdf.id,
                ProspectoExtracao.llm_model == modelo,
                ProspectoExtracao.extraction_status == "OK",
            )
        )
        if ja_ok is None:
            out.append(pdf)
    return out


# ============================================================
# Processamento de 1 PDF
# ============================================================

def _linha_csv(
    pdf: ProspectoPDF,
    cvm: OfertaCVM | None,
    resumo: ResumoPipeline | None,
    *,
    resultado_override: str | None = None,
) -> dict[str, object]:
    ext = resumo.extracao if resumo else None
    return {
        "numero_requerimento": cvm.numero_requerimento if cvm else "",
        "emissor": (cvm.nome_emissor if cvm else pdf.nome_emissor) or "",
        "cnpj_emissor": (cvm.cnpj_emissor if cvm else pdf.cnpj_emissor) or "",
        "tipo": _tipo_pipeline(cvm.valor_mobiliario if cvm else None) if cvm else "",
        "sha256": pdf.sha256,
        "url_pdf": pdf.url_origem,
        "resultado": resultado_override or (resumo.resultado if resumo else "?"),
        "confidence": ext.extraction_confidence if ext else "",
        "taxa": ext.taxa if ext else "",
        "unidade": ext.unidade if ext else "",
        "indexador": ext.indexador if ext else "",
        "pagina": ext.taxa_pagina if ext else "",
        "erros": "; ".join(resumo.erros) if resumo and resumo.erros else "",
    }


def _processar_pdf(
    pdf: ProspectoPDF,
    cvm: OfertaCVM | None,
    session,
    *,
    modelo: str,
    forcar: bool,
    tipo_filtro: Tipo,
) -> dict[str, object]:
    if cvm is None:
        return _linha_csv(pdf, None, None, resultado_override="SEM_OFERTA")

    # D22h.9 — Discovery SRE pega documentos cujo nome contém qualquer token
    # de prospecto (inclui "Anúncio de Início" como fallback), mas o LLM
    # exige texto de prospecto cheio. Filtra aqui antes de gastar request:
    # se a categoria não tem "Prospecto", não vai bater nas páginas-chave.
    cat = (pdf.categoria or "").lower()
    if cat and "prospecto" not in cat:
        return _linha_csv(pdf, cvm, None, resultado_override="NAO_PROSPECTO")

    pipeline_tipo = _tipo_pipeline(cvm.valor_mobiliario)
    if tipo_filtro != "all" and pipeline_tipo != tipo_filtro:
        return _linha_csv(pdf, cvm, None, resultado_override="FILTRADO")

    try:
        resumo = processar_oferta(
            cvm=cvm, pdf=pdf, session=session,
            tipo=pipeline_tipo, modelo=modelo, forcar=forcar,
        )
    except Exception as exc:  # noqa: BLE001 — garante que 1 PDF ruim não derruba o lote
        logger.exception("processar_oferta inesperado em %s", pdf.sha256[:8])
        return _linha_csv(
            pdf, cvm, None,
            resultado_override=f"ERRO_INESPERADO: {exc}",
        )

    return _linha_csv(pdf, cvm, resumo)


# ============================================================
# CSV + resumo
# ============================================================

def _escrever_csv(linhas: Iterable[dict[str, object]], caminho: Path) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with caminho.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLS)
        w.writeheader()
        for linha in linhas:
            w.writerow(linha)


def _resumir(linhas: list[dict[str, object]]) -> str:
    total = len(linhas)
    por_resultado: dict[str, int] = {}
    confidence_ok: dict[str, int] = {}
    for l in linhas:
        r = str(l["resultado"]) or "?"
        por_resultado[r] = por_resultado.get(r, 0) + 1
        if r == "OK":
            c = str(l["confidence"]) or "baixa"
            confidence_ok[c] = confidence_ok.get(c, 0) + 1

    out = [f"Total: {total} PDFs processados"]
    for k in ("OK", "QUARENTENA", "FALHA", "DESCARTADA", "PULADA",
              "SEM_OFERTA", "FILTRADO", "NAO_PROSPECTO"):
        if k in por_resultado:
            out.append(f"  {k}: {por_resultado[k]}")
    if confidence_ok:
        out.append("Confiança das OK:")
        for k in ("alta", "media", "baixa"):
            if k in confidence_ok:
                out.append(f"  {k}: {confidence_ok[k]}")

    n_ok = por_resultado.get("OK", 0)
    n_ok_acionavel = confidence_ok.get("alta", 0) + confidence_ok.get("media", 0)
    alvo = 15
    selo = "✓" if n_ok_acionavel >= alvo else "✗"
    out.append("")
    out.append(
        f"Critério §10: {n_ok_acionavel}/{alvo} OK com confiança ≥ média {selo}"
    )
    return "\n".join(out)


# ============================================================
# Main
# ============================================================

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Batch de extração estruturada de prospectos (D22h).",
    )
    parser.add_argument(
        "--tipo", choices=("rf", "fii", "rv", "all"), default="all",
        help="Filtra por tipo de oferta (default: all).",
    )
    parser.add_argument(
        "--limite", type=int, default=50,
        help="Limite de PDFs do banco a considerar (default: 50). 0 = sem limite.",
    )
    parser.add_argument(
        "--forcar", action="store_true",
        help="Re-extrai mesmo quando já existe OK para (pdf, modelo).",
    )
    parser.add_argument(
        "--modelo", default=DEFAULT_EXTRACTION_MODEL,
        help=f"Modelo Groq alvo (default: {DEFAULT_EXTRACTION_MODEL}).",
    )
    parser.add_argument(
        "--csv", default=None,
        help="CSV de saída (default: backend/data/cobertura/d22h_extracao_<timestamp>.csv).",
    )
    parser.add_argument(
        "--throttle", type=float, default=3.0,
        help=(
            "Segundos entre chamadas LLM (default 3.0). Free tier Groq tem TPM "
            "de 12k em llama-3.3-70b-versatile — 3s entre prospectos de ~9k "
            "tokens cabe folgado. Reduzir só se tiver tier pago."
        ),
    )
    parser.add_argument(
        "--log-level", default="INFO",
        choices=("DEBUG", "INFO", "WARNING", "ERROR"),
    )
    args = parser.parse_args(argv)

    # Honora `--modelo` na chamada real ao LLM: `extraction_client._extraction_model()`
    # lê `GROQ_EXTRACTION_MODEL`/`GEMINI_EXTRACTION_MODEL` do env ou cai no default.
    # Sem isto, o param `modelo` só vai para idempotência/auditoria; o LLM continua
    # chamando o default. Auto-detecta provider pelo prefixo do nome do modelo.
    import os as _os
    if args.modelo.startswith("gemini-"):
        _os.environ["EXTRACTION_PROVIDER"] = "gemini"
        _os.environ["GEMINI_EXTRACTION_MODEL"] = args.modelo
    else:
        _os.environ["EXTRACTION_PROVIDER"] = "groq"
        _os.environ["GROQ_EXTRACTION_MODEL"] = args.modelo

    logging.basicConfig(
        level=args.log_level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    if args.csv:
        csv_path = Path(args.csv)
    else:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        csv_path = ROOT / "backend" / "data" / "cobertura" / f"d22h_extracao_{ts}.csv"
        csv_path.parent.mkdir(parents=True, exist_ok=True)

    print(f"Carregando índice CVM (RF + FII)...")
    idx_cvm = _carregar_index_cvm()
    print(f"  → {len(idx_cvm)} ofertas em distribuição indexadas")

    import time
    linhas: list[dict[str, object]] = []
    with sessao() as s:
        pdfs = _pdfs_para_processar(
            s, modelo=args.modelo, forcar=args.forcar, limite=args.limite,
        )
        print(f"PDFs no DB sem OK (modelo={args.modelo}): {len(pdfs)}")
        ultimo_chamou_llm = False
        for i, pdf in enumerate(pdfs, 1):
            cvm = _resolver_cvm_para_pdf(pdf, idx_cvm)
            print(
                f"[{i}/{len(pdfs)}] sha={pdf.sha256[:8]} "
                f"emissor={(pdf.nome_emissor or '—')[:40]} "
                f"cvm={'sim' if cvm else 'não'}"
            )
            # Throttle só quando a iteração anterior chegou a chamar o LLM
            # (idempotência / sem-oferta / sem-páginas-chave não consomem TPM).
            if ultimo_chamou_llm and args.throttle > 0:
                time.sleep(args.throttle)

            linha = _processar_pdf(
                pdf, cvm, s,
                modelo=args.modelo, forcar=args.forcar, tipo_filtro=args.tipo,
            )
            linhas.append(linha)
            # Considera que houve chamada LLM quando o resultado é OK/QUARENTENA/DESCARTADA
            # ou FALHA com erro de LLM. Heurística boa o suficiente.
            res = str(linha["resultado"])
            ultimo_chamou_llm = res in {"OK", "QUARENTENA", "DESCARTADA"} or (
                res == "FALHA" and "llm" in str(linha["erros"]).lower()
            )
            print(f"   resultado={res} confidence={linha['confidence']}")

    _escrever_csv(linhas, csv_path)
    print()
    print(_resumir(linhas))
    print(f"\nCSV: {csv_path}")
    return 0


def _resolver_cvm_para_pdf(
    pdf: ProspectoPDF, idx_cvm: dict[str, OfertaCVM],
) -> OfertaCVM | None:
    """Casa o PDF com uma `OfertaCVM` do índice ao vivo.

    Estratégia: match por `cnpj_emissor` (o D22f persiste o CNPJ no PDF
    quando o discovery acertou). Quando há múltiplas ofertas pro mesmo CNPJ
    em distribuição, pega a mais recente por `data_registro` desc — o PDF
    quase sempre é da última distribuição.

    O ideal seria persistir `numero_requerimento` em `ProspectoPDF`, mas isso
    muda o schema de D22f — fica pro v1.
    """
    if not pdf.cnpj_emissor:
        return None
    candidatos = [
        c for c in idx_cvm.values()
        if c.cnpj_emissor and c.cnpj_emissor == pdf.cnpj_emissor
    ]
    if not candidatos:
        return None
    from datetime import date as _date
    candidatos.sort(
        key=lambda c: c.data_registro or c.data_requerimento or _date.min,
        reverse=True,
    )
    return candidatos[0]


if __name__ == "__main__":
    sys.exit(main())
