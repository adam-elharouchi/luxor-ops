#!/usr/bin/env python3
"""Apply pending SQL migrations in filename order.

Each *.sql file in this directory is applied once, inside a transaction, and
recorded in a schema_migrations table. Re-running only applies new files.

Usage:
    python migrations/apply.py            # apply all pending migrations
    python migrations/apply.py --status   # show applied/pending; apply nothing
"""
from __future__ import annotations

import os
import pathlib
import sys

import psycopg
from dotenv import load_dotenv

MIGRATIONS_DIR = pathlib.Path(__file__).resolve().parent
PROJECT_ROOT = MIGRATIONS_DIR.parent


def database_url() -> str:
    load_dotenv(PROJECT_ROOT / ".env")
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        sys.exit("DATABASE_URL is not set. Copy .env.example to .env and fill it in.")
    return url


def migration_files() -> list[pathlib.Path]:
    return sorted(p for p in MIGRATIONS_DIR.glob("*.sql"))


def applied_versions(conn) -> set:
    with conn.cursor() as cur:
        cur.execute(
            """
            create table if not exists schema_migrations (
                version     text primary key,
                applied_at  timestamptz not null default now()
            )
            """
        )
        conn.commit()
        cur.execute("select version from schema_migrations")
        return {row[0] for row in cur.fetchall()}


def main(argv: list) -> int:
    status_only = "--status" in argv
    files = migration_files()

    # prepare_threshold=None disables server-side prepared statements so this
    # runner works through a transaction-mode pooler (e.g. the Supabase pooler).
    with psycopg.connect(database_url(), prepare_threshold=None) as conn:
        applied = applied_versions(conn)
        pending = [f for f in files if f.name not in applied]

        print(f"{len(applied)} applied, {len(pending)} pending")
        for f in files:
            print(f"  [{'x' if f.name in applied else ' '}] {f.name}")

        if status_only:
            return 0
        if not pending:
            print("nothing to do")
            return 0

        for f in pending:
            print(f"applying {f.name} ...", end=" ", flush=True)
            with conn.cursor() as cur:
                # No params -> psycopg runs the whole multi-statement script.
                cur.execute(f.read_text())
                cur.execute(
                    "insert into schema_migrations (version) values (%s)", (f.name,)
                )
            conn.commit()
            print("ok")

        print(f"applied {len(pending)} migration(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
