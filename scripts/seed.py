#!/usr/bin/env python3
"""Seed the database with sample data.

Phase 0 seeds one location and a sample staff roster so the app has something
real to show and the DB connection is provable end-to-end. Later phases expand
this into the full cafe from the spec (positions, availability, ~35 menu items,
~40 ingredients + recipes, 8 weeks of Clover-shaped orders, matching Sling
timesheets, and a few stock counts with built-in variance).

Idempotent: re-running upserts the same rows. Use --reset to wipe first.

Usage:
    python scripts/seed.py            # idempotent upsert
    python scripts/seed.py --reset    # delete seeded rows, then seed
"""
from __future__ import annotations

import os
import pathlib
import sys

import psycopg
from dotenv import load_dotenv

PROJECT_ROOT = pathlib.Path(__file__).resolve().parent.parent

LOCATION_NAME = "Luxor Cafe"

# name, email, role, hourly_rate, max_hours_per_week, min_hours_per_week
STAFF = [
    ("Omar (Owner)",   "owner@luxorcafe.test", "owner", 0.00,  40, None),
    ("Aisha Haddad",   "aisha@luxorcafe.test", "staff", 17.50, 25, 10),
    ("Ben Carter",     "ben@luxorcafe.test",   "staff", 16.00, 20, None),
    ("Carla Nguyen",   "carla@luxorcafe.test", "staff", 18.00, 30, 12),
    ("Diego Alvarez",  "diego@luxorcafe.test", "staff", 18.50, 30, None),
    ("Emma Schultz",   "emma@luxorcafe.test",  "staff", 16.50, 15, None),
    ("Farah Idrissi",  "farah@luxorcafe.test", "staff", 17.00, 20, None),
    ("Gabe Thompson",  "gabe@luxorcafe.test",  "staff", 19.00, 40, 32),
    ("Hana Park",      "hana@luxorcafe.test",  "staff", 16.50, 15, None),
]


def database_url() -> str:
    load_dotenv(PROJECT_ROOT / ".env")
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        sys.exit("DATABASE_URL is not set. Copy .env.example to .env and fill it in.")
    return url


def reset(cur) -> None:
    cur.execute("delete from employees")
    cur.execute("delete from locations")


def seed(cur) -> None:
    cur.execute(
        "insert into locations (name) values (%s) on conflict (name) do nothing",
        (LOCATION_NAME,),
    )
    cur.execute("select id from locations where name = %s", (LOCATION_NAME,))
    location_id = cur.fetchone()["id"]

    for name, email, role, rate, max_h, min_h in STAFF:
        cur.execute(
            """
            insert into employees
                (location_id, name, email, role, hourly_rate, max_hours_per_week, min_hours_per_week)
            values (%s, %s, %s, %s, %s, %s, %s)
            on conflict (email) do update set
                location_id        = excluded.location_id,
                name               = excluded.name,
                role               = excluded.role,
                hourly_rate        = excluded.hourly_rate,
                max_hours_per_week = excluded.max_hours_per_week,
                min_hours_per_week = excluded.min_hours_per_week
            """,
            (location_id, name, email, role, rate, max_h, min_h),
        )


def main(argv: list) -> int:
    do_reset = "--reset" in argv
    from psycopg.rows import dict_row

    with psycopg.connect(database_url(), row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            if do_reset:
                print("resetting seeded tables ...")
                reset(cur)
            seed(cur)
        conn.commit()
        with conn.cursor() as cur:
            cur.execute("select count(*) as n from employees")
            n = cur.fetchone()["n"]

    print(f"seed complete: {n} employees in '{LOCATION_NAME}'")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
