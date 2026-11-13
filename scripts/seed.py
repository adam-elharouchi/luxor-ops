#!/usr/bin/env python3
"""Seed the database with sample data.

Phase 0 seeded a location and staff. Phase 1 adds positions, position
assignments, and qualifications (can_open / can_close). Later phases expand this
into the full cafe (menu items, ~40 ingredients + recipes, 8 weeks of
Clover-shaped orders, matching Sling timesheets, stock counts with variance).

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
from psycopg.rows import dict_row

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

POSITIONS = ["Barista", "Cashier"]

# email -> list of position names
POSITION_ASSIGNMENTS = {
    "owner@luxorcafe.test": ["Barista", "Cashier"],
    "aisha@luxorcafe.test": ["Barista"],
    "ben@luxorcafe.test":   ["Cashier"],
    "carla@luxorcafe.test": ["Barista", "Cashier"],
    "diego@luxorcafe.test": ["Barista"],
    "emma@luxorcafe.test":  ["Barista"],
    "farah@luxorcafe.test": ["Cashier"],
    "gabe@luxorcafe.test":  ["Barista", "Cashier"],
    "hana@luxorcafe.test":  ["Barista"],
}

# Per spec sample: 3 can_open, 4 can_close (owner excluded from the counts).
CAN_OPEN = {"diego@luxorcafe.test", "carla@luxorcafe.test", "gabe@luxorcafe.test"}
CAN_CLOSE = {"carla@luxorcafe.test", "gabe@luxorcafe.test",
             "aisha@luxorcafe.test", "farah@luxorcafe.test"}


def database_url() -> str:
    load_dotenv(PROJECT_ROOT / ".env")
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        sys.exit("DATABASE_URL is not set. Copy .env.example to .env and fill it in.")
    return url


def reset(cur) -> None:
    cur.execute("delete from employee_positions")
    cur.execute("delete from qualifications")
    cur.execute("delete from positions")
    cur.execute("delete from employees")
    cur.execute("delete from locations")


def seed(cur) -> None:
    # Location
    cur.execute(
        "insert into locations (name) values (%s) on conflict (name) do nothing",
        (LOCATION_NAME,),
    )
    cur.execute("select id from locations where name = %s", (LOCATION_NAME,))
    location_id = cur.fetchone()["id"]

    # Positions
    position_ids: dict[str, str] = {}
    for name in POSITIONS:
        cur.execute(
            """
            insert into positions (location_id, name) values (%s, %s)
            on conflict (location_id, name) do nothing
            """,
            (location_id, name),
        )
        cur.execute(
            "select id from positions where location_id = %s and name = %s",
            (location_id, name),
        )
        position_ids[name] = cur.fetchone()["id"]

    # Employees (+ positions + qualifications)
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
            returning id
            """,
            (location_id, name, email, role, rate, max_h, min_h),
        )
        employee_id = cur.fetchone()["id"]

        for pos_name in POSITION_ASSIGNMENTS.get(email, []):
            cur.execute(
                """
                insert into employee_positions (employee_id, position_id)
                values (%s, %s) on conflict do nothing
                """,
                (employee_id, position_ids[pos_name]),
            )

        cur.execute(
            """
            insert into qualifications (employee_id, can_open, can_close)
            values (%s, %s, %s)
            on conflict (employee_id) do update set
                can_open  = excluded.can_open,
                can_close = excluded.can_close
            """,
            (employee_id, email in CAN_OPEN, email in CAN_CLOSE),
        )


def main(argv: list) -> int:
    do_reset = "--reset" in argv
    with psycopg.connect(database_url(), row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            if do_reset:
                print("resetting seeded tables ...")
                reset(cur)
            seed(cur)
        conn.commit()
        with conn.cursor() as cur:
            cur.execute("select count(*) as n from employees")
            n_emp = cur.fetchone()["n"]
            cur.execute("select count(*) as n from positions")
            n_pos = cur.fetchone()["n"]
            cur.execute("select count(*) as n from qualifications where can_open")
            n_open = cur.fetchone()["n"]
            cur.execute("select count(*) as n from qualifications where can_close")
            n_close = cur.fetchone()["n"]

    print(
        f"seed complete: {n_emp} employees, {n_pos} positions, "
        f"{n_open} can_open, {n_close} can_close in '{LOCATION_NAME}'"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
