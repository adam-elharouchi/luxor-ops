"""Database access: a thin layer over psycopg (v3) with a connection pool.

Design decision (docs/DECISIONS.md): raw SQL via psycopg, not an ORM. Migrations
are plain .sql files; queries are explicit and easy to read and defend. Rows come
back as dicts so templates can use attribute access.
"""
from __future__ import annotations

import contextlib
import logging
import os
import sys
from typing import Any, Iterator, Optional

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

# Pool settings. Module-level so tests can shorten the timers.
POOL_MAX_IDLE = 120        # close connections idle 2 min
POOL_MAX_LIFETIME = 900    # recycle every 15 min

_url: str = ""
_pool: Optional[ConnectionPool] = None
_pool_pid: Optional[int] = None

log = logging.getLogger("luxor.db")

# Send connection problems (ours and the pool's own "error connecting" warnings)
# to stderr, which the host's log viewer shows. Without this they are silent.
if not logging.getLogger("luxor").handlers:
    _handler = logging.StreamHandler(sys.stderr)
    _handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    for _name in ("luxor", "psycopg.pool"):
        logging.getLogger(_name).addHandler(_handler)
        logging.getLogger(_name).setLevel(logging.WARNING)


def init_pool(database_url: str) -> None:
    """Remember the database URL. The pool itself is created on first use, in
    the process that uses it.

    Why lazily: a ConnectionPool makes replacement connections from background
    threads, and threads do not survive fork(). The host starts gunicorn with
    --preload, which runs create_app() in the master and then forks the worker.
    A pool opened in the master therefore has no threads in the worker: the
    connections it made at startup keep working until the first one is retired
    (idle or old), and then nothing makes new ones, so every request waits for
    the pool and fails, with no error logged."""
    global _url
    _url = (database_url or "").strip()


def _new_pool() -> ConnectionPool:
    pool = ConnectionPool(
        conninfo=_url,
        min_size=1,
        max_size=5,
        open=False,
        # A pooled connection can die silently (the Supabase pooler drops idle
        # clients; networks drop quiet sockets), so test each one before handing
        # it out and retire idle and old ones.
        check=ConnectionPool.check_connection,
        max_idle=POOL_MAX_IDLE,
        max_lifetime=POOL_MAX_LIFETIME,
        timeout=10,                              # fail fast if none free
        kwargs={
            "row_factory": dict_row,
            # Disables server-side prepared statements so the app works through
            # a transaction-mode pooler (e.g. the Supabase pooler).
            "prepare_threshold": None,
            "connect_timeout": 10,
            # Detect dead sockets within about a minute instead of never.
            "keepalives": 1,
            "keepalives_idle": 30,
            "keepalives_interval": 10,
            "keepalives_count": 3,
        },
    )
    pool.open()
    return pool


def get_pool() -> ConnectionPool:
    """This process's pool, created on first use (and again after a fork)."""
    global _pool, _pool_pid
    if not _url:
        raise RuntimeError("Database pool is not initialised. Set DATABASE_URL.")
    pid = os.getpid()
    if _pool is None or _pool_pid != pid:
        # After a fork the inherited pool is unusable (no worker threads) and
        # its sockets belong to the parent: drop it without closing them.
        _pool, _pool_pid = _new_pool(), pid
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
    if not _url:
        return False
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
        return True
    except Exception as e:  # noqa: BLE001 — report, don't raise
        log.warning("database ping failed: %s: %s", type(e).__name__, e)
        return False
