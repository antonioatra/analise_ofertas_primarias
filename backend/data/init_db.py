"""CLI para criar/recriar o schema do SQLite local.

Uso:
    python -m backend.data.init_db            # create_all (idempotente)
    python -m backend.data.init_db --recreate # drop_all + create_all

Drop-and-recreate é seguro: os dados são regeneráveis a partir dos PDFs
cacheados em `backend/data/pdfs/` (basta re-rodar `scripts/extrair_batch.py`).
"""
from __future__ import annotations

import argparse
import sys

from backend.data.database import Base, PDF_DIR, get_engine

# Import necessário: registra ProspectoPDF / ProspectoExtracao no metadata.
import backend.data.models_db  # noqa: F401


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inicializa o SQLite do pipeline de prospecto.")
    parser.add_argument(
        "--recreate",
        action="store_true",
        help="Drop + create all (destrutivo; dados são regeneráveis).",
    )
    args = parser.parse_args(argv)

    engine = get_engine()
    PDF_DIR.mkdir(parents=True, exist_ok=True)

    if args.recreate:
        print(f"⚠️  Drop all em {engine.url}")
        Base.metadata.drop_all(engine)

    Base.metadata.create_all(engine)
    tabelas = ", ".join(sorted(Base.metadata.tables.keys()))
    print(f"✓ Schema pronto em {engine.url} — tabelas: {tabelas}")
    print(f"✓ Diretório de PDFs: {PDF_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
