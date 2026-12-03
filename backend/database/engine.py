"""SQLite engine. WAL mode; sync SQLAlchemy run in threads where needed."""

from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from backend.database.models import Base

logger = logging.getLogger("quant12.db")

_engine: Engine | None = None
_SessionLocal: sessionmaker | None = None


def init_db(db_path: str) -> Engine:
    global _engine, _SessionLocal
    path = Path(db_path)
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    url = f"sqlite:///{path}"
    _engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})

    @event.listens_for(_engine, "connect")
    def _set_pragmas(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(_engine)
    _SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False)
    logger.info("database ready at %s", url)
    return _engine


def get_engine() -> Engine:
    if _engine is None:
        raise RuntimeError("database not initialized; call init_db()")
    return _engine


def get_session() -> Session:
    if _SessionLocal is None:
        raise RuntimeError("database not initialized; call init_db()")
    return _SessionLocal()
