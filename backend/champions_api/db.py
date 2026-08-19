from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import NullPool

from .config import settings

def _engine_kwargs() -> dict:
    """Pool settings that suit where this is running.

    A serverless function is a fresh process per cold start and is frozen
    between invocations, so an in-process connection pool has nothing to pool
    and its idle connections leak against the database's connection cap. When
    the URL points at a external pooler (Neon and Supabase both expose one),
    hand pooling to it and keep none locally.
    """
    url = settings.database_url
    external_pooler = "-pooler." in url or "pgbouncer=true" in url
    if external_pooler or settings.serverless:
        return {"poolclass": NullPool}
    return {"pool_pre_ping": True, "pool_size": 5, "max_overflow": 10}


engine = create_engine(settings.database_url, future=True, **_engine_kwargs())
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


class Base(DeclarativeBase):
    pass


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
