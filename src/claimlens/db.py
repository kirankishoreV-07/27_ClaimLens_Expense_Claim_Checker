"""Database access: one connection pool, parameterised queries only (psycopg 3)."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from claimlens.config import get_settings

log = logging.getLogger(__name__)
_pool: ConnectionPool | None = None


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(
            get_settings().database_url, min_size=1, max_size=8, kwargs={"row_factory": dict_row}, open=True
        )
    return _pool


@contextmanager
def connection() -> Iterator[psycopg.Connection]:
    """A pooled connection; the block runs inside one transaction (commit on success, rollback on error)."""
    with pool().connection() as conn:
        yield conn


def close() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


def ping() -> bool:
    try:
        with connection() as conn:
            return conn.execute("SELECT 1 AS ok").fetchone()["ok"] == 1
    except psycopg.Error as exc:
        log.warning("db ping failed: %s", exc)
        return False
