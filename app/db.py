"""Database access: a thin layer over psycopg (v3) with a connection pool.

Design decision (docs/DECISIONS.md): raw SQL via psycopg, not an ORM. Migrations
are plain .sql files; queries are explicit and easy to read and defend. Rows come
back as dicts so templates can use attribute access.
"""
from __future__ import annotations

import contextlib
from typing import Any, Iterator, Optional

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

_pool: Optional[ConnectionPool] = None


def init_pool(database_url: str) -> None:
    """Create the connection pool. Safe to call with an empty URL (no-op)."""
    global _pool
    if not database_url:
        _pool = None
        return
    if _pool is None:
        _pool = ConnectionPool(
            conninfo=database_url,
            min_size=1,
            max_size=5,
            open=False,
            # prepare_threshold=None disables server-side prepared statements so the
            # app works through a transaction-mode pooler (e.g. the Supabase pooler).
            kwargs={"row_factory": dict_row, "prepare_threshold": None},
        )
        _pool.open()


def get_pool() -> ConnectionPool:
    if _pool is None:
        raise RuntimeError("Database pool is not initialised. Set DATABASE_URL.")
    return _pool


@contextlib.contextmanager
def get_conn() -> Iterator[Any]:
    with get_pool().connection() as conn:
        yield conn


def query(sql: str, params: Optional[tuple] = None) -> list[dict[str, Any]]:
    """Run a read query and return a list of dict rows."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            if cur.description is None:
                return []
            return cur.fetchall()


def execute(sql: str, params: Optional[tuple] = None) -> list[dict[str, Any]]:
    """Run a write statement (INSERT/UPDATE/DELETE). The pool commits on a clean
    exit. Returns rows when the statement has a RETURNING clause, else []."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            if cur.description is None:
                return []
            return cur.fetchall()


def ping() -> bool:
    """Return True if the database answers a trivial query."""
    if _pool is None:
        return False
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
        return True
    except Exception:
        return False
