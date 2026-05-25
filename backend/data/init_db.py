"""CLI para criar/recriar o schema do SQLite local.

Uso:
    python -m backend.data.init_db            # create_all + auto-migrate idempotente
    python -m backend.data.init_db --recreate # drop_all + create_all

Drop-and-recreate é seguro: os dados são regeneráveis a partir dos PDFs
cacheados em `backend/data/pdfs/` (basta re-rodar `scripts/extrair_batch.py`).

Auto-migrate (6.1/polish.15): detecta colunas faltantes em
`prospecto_extracao` (novos campos RV) e roda `ALTER TABLE ADD COLUMN`
para preservar dados existentes sem precisar de --recreate.
"""
from __future__ import annotations

import argparse
import sys

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

from backend.data.database import Base, PDF_DIR, get_engine

# Import necessário: registra ProspectoPDF / ProspectoExtracao no metadata.
import backend.data.models_db  # noqa: F401


# Tipos SQLite das colunas RV introduzidas em 6.1/polish.15. Mantido
# explícito porque `inspect()` não devolve tipos quando precisamos
# emitir o ALTER TABLE.
_COLUNAS_RV_NOVAS: dict[str, str] = {
    "preco_minimo": "FLOAT",
    "preco_maximo": "FLOAT",
    "preco_definido": "FLOAT",
    "lockup_meses": "INTEGER",
    "qtd_acoes_existentes": "FLOAT",
    "free_float_pos_pct": "FLOAT",
    "lote_suplementar_pct": "FLOAT",
    "lote_adicional_pct": "FLOAT",
    "destinacao_recursos_pdf": "TEXT",
}


def _auto_migrar_colunas_rv(engine: Engine) -> list[str]:
    """Adiciona colunas RV ausentes em `prospecto_extracao` (idempotente)."""
    insp = inspect(engine)
    if "prospecto_extracao" not in insp.get_table_names():
        return []
    existentes = {c["name"] for c in insp.get_columns("prospecto_extracao")}
    faltantes = [c for c in _COLUNAS_RV_NOVAS if c not in existentes]
    if not faltantes:
        return []
    with engine.begin() as conn:
        for nome in faltantes:
            tipo = _COLUNAS_RV_NOVAS[nome]
            conn.execute(text(f"ALTER TABLE prospecto_extracao ADD COLUMN {nome} {tipo}"))
    return faltantes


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

    if not args.recreate:
        migradas = _auto_migrar_colunas_rv(engine)
        if migradas:
            print(f"✓ Auto-migrate RV: {len(migradas)} colunas adicionadas → {', '.join(migradas)}")

    tabelas = ", ".join(sorted(Base.metadata.tables.keys()))
    print(f"✓ Schema pronto em {engine.url} — tabelas: {tabelas}")
    print(f"✓ Diretório de PDFs: {PDF_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
