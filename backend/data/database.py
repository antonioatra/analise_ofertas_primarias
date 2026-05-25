"""Bootstrap do SQLite local (D22e — pipeline de extração de prospecto).

Single-process FastAPI + SQLAlchemy 2.0 declarativo. SQLite resolve em zero
configuração; o arquivo `backend/data/case.db` é gitignored e regenerável a
partir dos PDFs cacheados (ver `backend/data/init_db.py`).

Para testes, passe um `url` alternativo (ex.: `sqlite:///:memory:`) — o engine
é construído sob demanda, então cada teste consegue um banco isolado.
"""
from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

# ============================================================
# Caminhos canônicos
# ============================================================

_BACKEND_DIR = Path(__file__).resolve().parent.parent  # .../backend
_DATA_DIR = _BACKEND_DIR / "data"
_DB_PATH = _DATA_DIR / "case.db"
PDF_DIR = _DATA_DIR / "pdfs"

DEFAULT_DB_URL = f"sqlite:///{_DB_PATH}"


# ============================================================
# Base declarativa (compartilhada por models_db.py)
# ============================================================

class Base(DeclarativeBase):
    """Base declarativa SQLAlchemy 2.0 para todo o ORM do projeto."""


# ============================================================
# Engine / session factory (lazy singletons)
# ============================================================

_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None


def _resolver_url(url: str | None) -> str:
    if url is not None:
        return url
    env = os.environ.get("CASE_DB_URL")
    return env if env else DEFAULT_DB_URL


def get_engine(url: str | None = None, *, echo: bool = False) -> Engine:
    """Engine singleton. Passar `url` força recriação (útil em testes)."""
    global _engine, _SessionLocal
    target = _resolver_url(url)
    if _engine is not None and str(_engine.url) == target:
        return _engine

    connect_args: dict[str, object] = {}
    if target.startswith("sqlite"):
        connect_args["check_same_thread"] = False
        # Aumenta tolerância a lock concorrente. Sem isso, uvicorn (que faz
        # lookup de extração em todo /screener) e batch (scripts/extrair_batch)
        # rodando lado a lado disparam "database is locked" e os INSERTs
        # entram em PendingRollbackError. 30s cobre janelas longas de batch.
        connect_args["timeout"] = 30
        if target == DEFAULT_DB_URL:
            _DATA_DIR.mkdir(parents=True, exist_ok=True)

    _engine = create_engine(target, echo=echo, future=True, connect_args=connect_args)

    # WAL: leitores não bloqueiam escritor e vice-versa. Pragmas só fazem
    # sentido no SQLite real (não em :memory: de testes — mas o pragma é
    # idempotente, custo zero quando não aplica). synchronous=NORMAL é o
    # default recomendado pro WAL (durabilidade ok, mais throughput).
    if target.startswith("sqlite") and ":memory:" not in target:
        @event.listens_for(_engine, "connect")
        def _set_sqlite_pragmas(dbapi_conn, _conn_record):  # noqa: ANN001
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.execute("PRAGMA busy_timeout=30000")  # 30s — defesa em camadas
            cur.close()

    _SessionLocal = sessionmaker(bind=_engine, autoflush=False, expire_on_commit=False)
    return _engine


def get_sessionmaker() -> sessionmaker[Session]:
    if _SessionLocal is None:
        get_engine()
    assert _SessionLocal is not None
    return _SessionLocal


@contextmanager
def sessao() -> Iterator[Session]:
    """Context manager padrão para uso em scripts/repos.

    Commit no sucesso, rollback no erro, close sempre.
    """
    factory = get_sessionmaker()
    s = factory()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()
