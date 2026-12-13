"""Database engine/session. SQLite for local dev, PostgreSQL in deployment (PRD §7)."""
from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings


class Base(DeclarativeBase):
    pass


_settings = get_settings()
_connect_args = {"check_same_thread": False} if _settings.database_url.startswith("sqlite") else {}
engine = create_engine(_settings.database_url, connect_args=_connect_args, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def init_db() -> None:
    from sqlalchemy import inspect

    from . import models  # noqa: F401  (register tables)

    insp = inspect(engine)
    if "sessions" in insp.get_table_names():
        cols = {c["name"] for c in insp.get_columns("sessions")}
        if "access_token_hash" in cols or "clinic_id" not in cols:
            raise RuntimeError(
                "The database was created by a pre-accounts version of MediVoice (anonymous sessions without a "
                "clinic). Those records cannot be safely assigned to a clinic. For a development database, delete "
                f"it ({engine.url.database}) and restart; for real data, write a reviewed migration.")
    Base.metadata.create_all(engine)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
