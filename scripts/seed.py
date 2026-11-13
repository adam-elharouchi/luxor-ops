#!/usr/bin/env python3
"""Seed the database with sample data.

Phase 0: location + staff. Phase 1: positions, assignments, qualifications.
Phase 2: operating hours, shift rules, coverage requirements, app settings,
sample availability sets, and time-off. Later phases add menu items, recipes,
Clover-shaped orders, Sling timesheets, and stock counts.

Idempotent: core rows upsert; Phase 2 sample data (coverage / availability /
time-off) is inserted only when its table is empty, so re-running never
duplicates or clobbers real submissions. Use --reset to wipe first.

Usage:
    python scripts/seed.py            # idempotent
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

CAN_OPEN = {"diego@luxorcafe.test", "carla@luxorcafe.test", "gabe@luxorcafe.test"}
CAN_CLOSE = {"carla@luxorcafe.test", "gabe@luxorcafe.test",
             "aisha@luxorcafe.test", "farah@luxorcafe.test"}

# day_of_week 0=Mon .. 6=Sun -> (open, close); None = closed
OPERATING_HOURS = {
    0: ("07:00", "19:00"), 1: ("07:00", "19:00"), 2: ("07:00", "19:00"),
    3: ("07:00", "19:00"), 4: ("07:00", "19:00"),
    5: ("08:00", "17:00"), 6: ("08:00", "17:00"),
}

# Barista coverage bands: (start, end, min_staff, ideal_staff)
WEEKDAY_COVERAGE = [
    ("07:00", "09:30", 2, 3),
    ("09:30", "11:30", 1, 2),
    ("11:30", "13:30", 2, 2),
    ("13:30", "19:00", 1, 2),
]
WEEKEND_COVERAGE = [
    ("08:00", "11:00", 1, 2),
    ("11:00", "17:00", 1, 2),
]

SEMESTER_START = "2026-08-25"
SEMESTER_END = "2026-12-15"
DEADLINE_DOW = 3          # Thursday
DEADLINE_TIME = "23:59"

# email -> [(day_of_week, start, end, preference)]
AVAILABILITY = {
    "aisha@luxorcafe.test": [(0, "08:00", "14:00", "preferred"), (2, "08:00", "14:00", "preferred"),
                             (4, "08:00", "14:00", "preferred"), (1, "12:00", "18:00", "available"),
                             (3, "12:00", "18:00", "available")],
    "ben@luxorcafe.test":   [(0, "16:00", "19:00", "available"), (1, "16:00", "19:00", "available"),
                             (2, "16:00", "19:00", "available"), (5, "08:00", "17:00", "available"),
                             (6, "08:00", "17:00", "available")],
    "carla@luxorcafe.test": [(0, "07:00", "13:00", "preferred"), (1, "07:00", "13:00", "preferred"),
                             (2, "07:00", "13:00", "preferred"), (3, "07:00", "13:00", "preferred"),
                             (4, "07:00", "13:00", "preferred")],
    "diego@luxorcafe.test": [(0, "07:00", "12:00", "preferred"), (2, "07:00", "12:00", "preferred"),
                             (4, "07:00", "12:00", "preferred"), (5, "08:00", "13:00", "available")],
    "gabe@luxorcafe.test":  [(0, "09:00", "19:00", "available"), (1, "09:00", "19:00", "available"),
                             (2, "09:00", "19:00", "available"), (3, "09:00", "19:00", "available"),
                             (4, "09:00", "19:00", "available")],
    "farah@luxorcafe.test": [(4, "15:00", "19:00", "available"), (5, "08:00", "17:00", "preferred"),
                             (6, "08:00", "17:00", "preferred")],
}
# emma + hana intentionally have no availability (so the dashboard shows gaps).

# email, start, end, reason, status
TIME_OFF = [
    ("gabe@luxorcafe.test", "2026-11-26 00:00", "2026-11-28 23:59", "Holiday", "approved"),
    ("carla@luxorcafe.test", "2026-11-20 00:00", "2026-11-20 23:59", "Appointment", "requested"),
]


def database_url() -> str:
    load_dotenv(PROJECT_ROOT / ".env")
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        sys.exit("DATABASE_URL is not set. Copy .env.example to .env and fill it in.")
    return url


def reset(cur) -> None:
    for table in (
        "time_off", "availability_blocks", "availability_sets",
        "coverage_requirements", "app_settings", "operating_hours", "shift_rules",
        "employee_positions", "qualifications", "positions", "employees", "locations",
    ):
        cur.execute(f"delete from {table}")


def _count(cur, table: str) -> int:
    cur.execute(f"select count(*) as n from {table}")
    return cur.fetchone()["n"]


def seed(cur) -> None:
    # Location
    cur.execute("insert into locations (name) values (%s) on conflict (name) do nothing", (LOCATION_NAME,))
    cur.execute("select id from locations where name = %s", (LOCATION_NAME,))
    location_id = cur.fetchone()["id"]

    # Positions
    position_ids: dict = {}
    for name in POSITIONS:
        cur.execute(
            "insert into positions (location_id, name) values (%s, %s) on conflict (location_id, name) do nothing",
            (location_id, name),
        )
        cur.execute("select id from positions where location_id = %s and name = %s", (location_id, name))
        position_ids[name] = cur.fetchone()["id"]

    # Employees (+ positions + qualifications)
    emp_ids: dict = {}
    for name, email, role, rate, max_h, min_h in STAFF:
        cur.execute(
            """
            insert into employees
                (location_id, name, email, role, hourly_rate, max_hours_per_week, min_hours_per_week)
            values (%s, %s, %s, %s, %s, %s, %s)
            on conflict (email) do update set
                location_id=excluded.location_id, name=excluded.name, role=excluded.role,
                hourly_rate=excluded.hourly_rate, max_hours_per_week=excluded.max_hours_per_week,
                min_hours_per_week=excluded.min_hours_per_week
            returning id
            """,
            (location_id, name, email, role, rate, max_h, min_h),
        )
        emp_id = cur.fetchone()["id"]
        emp_ids[email] = emp_id
        for pos_name in POSITION_ASSIGNMENTS.get(email, []):
            cur.execute(
                "insert into employee_positions (employee_id, position_id) values (%s, %s) on conflict do nothing",
                (emp_id, position_ids[pos_name]),
            )
        cur.execute(
            """
            insert into qualifications (employee_id, can_open, can_close) values (%s, %s, %s)
            on conflict (employee_id) do update set can_open=excluded.can_open, can_close=excluded.can_close
            """,
            (emp_id, email in CAN_OPEN, email in CAN_CLOSE),
        )

    # Operating hours (upsert)
    for dow, hours in OPERATING_HOURS.items():
        o, c = hours
        cur.execute(
            """
            insert into operating_hours (location_id, day_of_week, open_time, close_time)
            values (%s, %s, %s::time, %s::time)
            on conflict (location_id, day_of_week) do update set
                open_time=excluded.open_time, close_time=excluded.close_time
            """,
            (location_id, dow, o, c),
        )

    # Shift rules (upsert)
    cur.execute(
        """
        insert into shift_rules (location_id) values (%s)
        on conflict (location_id) do nothing
        """,
        (location_id,),
    )

    # App settings (upsert)
    cur.execute(
        """
        insert into app_settings
            (location_id, semester_start, semester_end, submission_deadline_dow, submission_deadline_time)
        values (%s, %s::date, %s::date, %s, %s::time)
        on conflict (location_id) do update set
            semester_start=excluded.semester_start, semester_end=excluded.semester_end,
            submission_deadline_dow=excluded.submission_deadline_dow,
            submission_deadline_time=excluded.submission_deadline_time
        """,
        (location_id, SEMESTER_START, SEMESTER_END, DEADLINE_DOW, DEADLINE_TIME),
    )

    # Coverage requirements (only if empty)
    if _count(cur, "coverage_requirements") == 0:
        barista = position_ids["Barista"]
        for dow in range(0, 5):
            for start, end, mn, ideal in WEEKDAY_COVERAGE:
                cur.execute(
                    """
                    insert into coverage_requirements
                        (location_id, day_of_week, start_time, end_time, position_id, min_staff, ideal_staff)
                    values (%s, %s, %s::time, %s::time, %s, %s, %s)
                    """,
                    (location_id, dow, start, end, barista, mn, ideal),
                )
        for dow in (5, 6):
            for start, end, mn, ideal in WEEKEND_COVERAGE:
                cur.execute(
                    """
                    insert into coverage_requirements
                        (location_id, day_of_week, start_time, end_time, position_id, min_staff, ideal_staff)
                    values (%s, %s, %s::time, %s::time, %s, %s, %s)
                    """,
                    (location_id, dow, start, end, barista, mn, ideal),
                )

    # Availability sets + blocks (only if empty)
    if _count(cur, "availability_sets") == 0:
        for email, blocks in AVAILABILITY.items():
            cur.execute(
                """
                insert into availability_sets
                    (employee_id, period_type, effective_from, effective_to, note, status)
                values (%s, 'semester', %s::date, %s::date, %s, 'active')
                returning id
                """,
                (emp_ids[email], SEMESTER_START, SEMESTER_END, "Semester availability"),
            )
            set_id = cur.fetchone()["id"]
            for dow, start, end, pref in blocks:
                cur.execute(
                    """
                    insert into availability_blocks
                        (availability_set_id, day_of_week, start_time, end_time, preference)
                    values (%s, %s, %s::time, %s::time, %s)
                    """,
                    (set_id, dow, start, end, pref),
                )

    # Time off (only if empty)
    if _count(cur, "time_off") == 0:
        for email, start, end, reason, status in TIME_OFF:
            cur.execute(
                """
                insert into time_off (employee_id, start_datetime, end_datetime, reason, status)
                values (%s, %s::timestamptz, %s::timestamptz, %s, %s)
                """,
                (emp_ids[email], start, end, reason, status),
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
            counts = {t: _count(cur, t) for t in
                      ("employees", "positions", "coverage_requirements",
                       "availability_sets", "time_off")}

    print("seed complete:", ", ".join(f"{n} {t}" for t, n in counts.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
