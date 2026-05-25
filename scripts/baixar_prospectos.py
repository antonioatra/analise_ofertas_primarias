"""D22f — CLI batch: descobre + baixa prospectos das ofertas R160.

Para cada oferta em distribuição (top N por valor registrado), tenta as 3
vias do `prospecto_discovery` em ordem e, se achar URL, dispara o
`pdf_downloader`. Persiste tudo no SQLite local (D22e).

No fim escreve um CSV de cobertura — input do critério de aceitação §10 do
plano (≥ 15 ofertas com extração depois). Esta etapa só responde a
"quantos PDFs eu consegui baixar" — a parte de extração LLM é D22g.

Uso:
    python -m scripts.baixar_prospectos --top 30 --tipo rf
    python -m scripts.baixar_prospectos --top 20 --tipo fii
    python -m scripts.baixar_prospectos --top 30 --tipo all --csv backend/data/cobertura/d22f.csv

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

from backend.core.models import OfertaCVM  # noqa: E402
from backend.data.database import sessao  # noqa: E402
from backend.data.repos import RepoProspectoPDF  # noqa: E402
from backend.ingestion.connectors.cvm import (  # noqa: E402
    fetch_emissoes_fii_cvm,
    fetch_ofertas_cvm,
)
from backend.ingestion.connectors.pdf_downloader import (  # noqa: E402
    DownloadFalhou,
    baixar_pdf,
)
from backend.ingestion.connectors.prospecto_discovery import (  # noqa: E402
    ProspectoEncontrado,
    descobrir,
)

logger = logging.getLogger("baixar_prospectos")

Tipo = Literal["rf", "fii", "all"]

CSV_COLS = (
    "numero_requerimento",
    "valor_mobiliario",
    "emissor",
    "cnpj_emissor",
    "valor_registrado",
    "endereco_emissor_url",
    "via_vencedora",
    "url_pdf",
    "categoria",
    "sha256",
    "bytes",
    "status",          # OK_NOVO | OK_DEDUP | SEM_URL | ERRO_DOWNLOAD
    "erro",
)


# ============================================================
# Coleta de ofertas-alvo
# ============================================================

def _coletar_ofertas(tipo: Tipo, top: int) -> list[OfertaCVM]:
    """Top N ofertas em distribuição por valor_total_registrado desc."""
    pool: list[OfertaCVM] = []
    if tipo in ("rf", "all"):
        pool += fetch_ofertas_cvm(apenas_em_distribuicao=True, limit=200)
    if tipo in ("fii", "all"):
        pool += fetch_emissoes_fii_cvm(apenas_em_distribuicao=True, limit=200)

    # Dedup por numero_requerimento (caso "all" + overlap improvável).
    visto: set[str] = set()
    deduped: list[OfertaCVM] = []
    for o in pool:
        if o.numero_requerimento in visto:
            continue
        visto.add(o.numero_requerimento)
        deduped.append(o)

    deduped.sort(key=lambda o: o.valor_total_registrado or 0, reverse=True)
    return deduped[:top]


# ============================================================
# Processamento de 1 oferta
# ============================================================

def _processar(
    oferta: OfertaCVM,
    *,
    repo: RepoProspectoPDF,
    skip_discovery: bool = False,
) -> dict[str, object]:
    """Retorna a linha do CSV para esta oferta (sem escrever)."""
    linha: dict[str, object] = {
        "numero_requerimento": oferta.numero_requerimento,
        "valor_mobiliario": oferta.valor_mobiliario,
        "emissor": oferta.nome_emissor,
        "cnpj_emissor": oferta.cnpj_emissor or "",
        "valor_registrado": oferta.valor_total_registrado or "",
        "endereco_emissor_url": oferta.endereco_emissor_url or "",
        "via_vencedora": "",
        "url_pdf": "",
        "categoria": "",
        "sha256": "",
        "bytes": "",
        "status": "",
        "erro": "",
    }

    if skip_discovery:
        linha["status"] = "SEM_URL"
        linha["erro"] = "skip_discovery=True"
        return linha

    try:
        achado: ProspectoEncontrado | None = descobrir(oferta)
    except Exception as exc:
        logger.exception("descobrir falhou para %s", oferta.numero_requerimento)
        linha["status"] = "ERRO_DOWNLOAD"
        linha["erro"] = f"discovery: {exc}"
        return linha

    if achado is None:
        linha["status"] = "SEM_URL"
        return linha

    linha["via_vencedora"] = achado.via
    linha["url_pdf"] = achado.url
    linha["categoria"] = achado.categoria or ""

    try:
        resultado = baixar_pdf(
            url=achado.url,
            via_descoberta=achado.via,
            repo_pdf=repo,
            cnpj_emissor=oferta.cnpj_emissor,
            nome_emissor=oferta.nome_emissor,
            categoria=achado.categoria,
        )
    except DownloadFalhou as exc:
        linha["status"] = "ERRO_DOWNLOAD"
        linha["erro"] = str(exc)
        return linha
    except Exception as exc:
        logger.exception("baixar_pdf inesperado para %s", oferta.numero_requerimento)
        linha["status"] = "ERRO_DOWNLOAD"
        linha["erro"] = f"download: {exc}"
        return linha

    linha["sha256"] = resultado.pdf.sha256
    linha["bytes"] = resultado.bytes_baixados
    linha["status"] = "OK_NOVO" if resultado.novo else "OK_DEDUP"
    return linha


# ============================================================
# CSV writer + resumo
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
    por_status: dict[str, int] = {}
    por_via: dict[str, int] = {}
    for l in linhas:
        s = str(l["status"]) or "?"
        por_status[s] = por_status.get(s, 0) + 1
        v = str(l["via_vencedora"]) or "—"
        if l["status"] in ("OK_NOVO", "OK_DEDUP"):
            por_via[v] = por_via.get(v, 0) + 1

    out = [f"Total: {total} ofertas"]
    for k in ("OK_NOVO", "OK_DEDUP", "SEM_URL", "ERRO_DOWNLOAD"):
        if k in por_status:
            out.append(f"  {k}: {por_status[k]}")
    if por_via:
        out.append("Cobertura por via (apenas OK):")
        for k, v in sorted(por_via.items(), key=lambda kv: -kv[1]):
            out.append(f"  {k}: {v}")
    return "\n".join(out)


# ============================================================
# Main
# ============================================================

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Batch de descoberta + download de prospectos.")
    parser.add_argument("--top", type=int, default=30, help="Top N por valor registrado (default 30).")
    parser.add_argument("--tipo", choices=("rf", "fii", "all"), default="rf")
    parser.add_argument(
        "--csv",
        default=None,
        help="Caminho do CSV de saída (default: backend/data/cobertura/d22f_cobertura_<tipo>_<timestamp>.csv).",
    )
    parser.add_argument(
        "--skip-discovery",
        action="store_true",
        help="Pula descoberta — usa para testar o pipeline sem chamar rede externa.",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=("DEBUG", "INFO", "WARNING", "ERROR"),
    )
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=args.log_level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    if args.csv:
        csv_path = Path(args.csv)
    else:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        csv_path = ROOT / "backend" / "data" / "cobertura" / f"d22f_cobertura_{args.tipo}_{ts}.csv"
        csv_path.parent.mkdir(parents=True, exist_ok=True)

    print(f"Coletando top {args.top} ofertas ({args.tipo})...")
    ofertas = _coletar_ofertas(args.tipo, args.top)
    print(f"  → {len(ofertas)} ofertas")

    linhas: list[dict[str, object]] = []
    with sessao() as s:
        repo = RepoProspectoPDF(s)
        for i, o in enumerate(ofertas, 1):
            print(f"[{i}/{len(ofertas)}] {o.numero_requerimento} — {o.nome_emissor[:60]}")
            linha = _processar(o, repo=repo, skip_discovery=args.skip_discovery)
            linhas.append(linha)
            print(f"   status={linha['status']} via={linha['via_vencedora'] or '—'}")

    _escrever_csv(linhas, csv_path)
    print()
    print(_resumir(linhas))
    print(f"\nCSV: {csv_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
