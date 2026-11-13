#!/usr/bin/env python3
"""Seed the database with Luxor Cafe data.

The roster below is the real Luxor team (names, emails, phones, positions, and
the owner), imported from the Sling export. Fields the export does NOT contain —
who can open/close, weekly hour caps, and availability — are PLACEHOLDERS the
owner should correct on the Staff screen and as staff submit availability. They
exist so the scheduler produces a realistic demo out of the box.

Idempotent: core rows upsert; sample availability / coverage / time-off are
inserted only when their table is empty. Use --reset to wipe first.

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

# name, email, phone, role, hourly_rate*, max_hours_per_week*, min_hours_per_week*
#   * placeholder — not in the Sling export; owner to set real values.
STAFF = [
    ("Abdel Hassan",       "investments.luxor@gmail.com", "+16176152701", "owner", 0.00, 40, None),
    ("Adam El Harouchi",   "adamelharouchi5@gmail.com",   "+18572850723", "staff", 16.00, 20, None),
    ("Andrew Orlik",       "orlikandrew2009@gmail.com",   "+16176421946", "staff", 16.00, 20, None),
    ("Antonio Escobar",    "frejuego42@gmail.com",        "+18574274061", "staff", 16.00, 20, None),
    ("Channing Grace",     "channing3616@icloud.com",     "+18577012900", "staff", 16.00, 20, None),
    ("Demetrios Mallakis", "mallakis.business@gmail.com", "+16174015280", "staff", 16.00, 20, None),
    ("Ella Jaro",          "ellajaro@icloud.com",         "+15086317411", "staff", 16.00, 20, None),
    ("Emilie Gray",        "emgray4342@gmail.com",        "+18059144306", "staff", 16.00, 20, None),
    ("Eshan Islam",        "eshanislam741@gmail.com",     "+16178660992", "staff", 16.00, 20, None),
    ("Jenna Zgheib",       "jzgheibnyc@gmail.com",        "+19176486766", "staff", 16.00, 20, None),
    ("Kavi Kumar-Warikoo", "kavikumar0128@gmail.com",     "+16172299077", "staff", 16.00, 20, None),
    ("Malak Elsawy",       "malak.elsawy@outlook.com",    "+18573166535", "staff", 16.00, 20, None),
    ("Malak Haida",        "malakhaida01@gmail.com",      "+18579711289", "staff", 16.00, 20, None),
    ("Moises M",           "miuses13@gmail.com",          "+16172974807", "staff", 16.00, 20, None),
    ("Nina Borg",          "ninaborg118@gmail.com",       "+19084166185", "staff", 16.00, 20, None),
    ("Noor Hassan",        "noor.m.hassan2004@gmail.com", "+16179097720", "staff", 16.00, 20, None),
    ("Omer Bashir",        "omar.fadl.c04@gmail.com",     "+16179391239", "staff", 16.00, 20, None),
    ("Othmane Adarrab",    "othmaneadarrab9@gmail.com",   "+16462819563", "staff", 16.00, 20, None),
    ("Rafeea Akbar",       "rafeeaakbar07@gmail.com",     "+12409389769", "staff", 16.00, 20, None),
    ("Riean Hawlader",     "rieanhawlader@gmail.com",     "+16172564082", "staff", 16.00, 20, None),
    ("Tibor T",            "tibor.occupation@gmail.com",  "+16179550148", "staff", 16.00, 20, None),
    ("Tina Ye",            "ty832796@gmail.com",          "+19176159177", "staff", 16.00, 20, None),
    ("Zoya Kumar",         "zoya.kumar@tufts.edu",        "+16178184024", "staff", 16.00, 20, None),
]

POSITIONS = ["Barista", "Kitchen Staff"]

POSITION_ASSIGNMENTS = {
    "investments.luxor@gmail.com": [],
    "adamelharouchi5@gmail.com": ["Barista", "Kitchen Staff"],
    "orlikandrew2009@gmail.com": ["Kitchen Staff"],
    "frejuego42@gmail.com": ["Kitchen Staff"],
    "channing3616@icloud.com": ["Barista"],
    "mallakis.business@gmail.com": ["Kitchen Staff"],
    "ellajaro@icloud.com": ["Barista"],
    "emgray4342@gmail.com": ["Barista"],
    "eshanislam741@gmail.com": ["Barista"],
    "jzgheibnyc@gmail.com": ["Barista"],
    "kavikumar0128@gmail.com": ["Barista", "Kitchen Staff"],
    "malak.elsawy@outlook.com": ["Barista"],
    "malakhaida01@gmail.com": ["Barista"],
    "miuses13@gmail.com": ["Kitchen Staff"],
    "ninaborg118@gmail.com": ["Barista"],
    "noor.m.hassan2004@gmail.com": ["Barista", "Kitchen Staff"],
    "omar.fadl.c04@gmail.com": ["Barista"],
    "othmaneadarrab9@gmail.com": ["Kitchen Staff"],
    "rafeeaakbar07@gmail.com": ["Barista"],
    "rieanhawlader@gmail.com": ["Kitchen Staff"],
    "tibor.occupation@gmail.com": ["Barista", "Kitchen Staff"],
    "ty832796@gmail.com": ["Barista"],
    "zoya.kumar@tufts.edu": ["Barista"],
}

# Placeholder availability patterns (dow 0=Mon..6=Sun). Rotated across staff so
# the scheduler has openers, closers, and coverage to work with for the demo.
PATTERNS = [
    {"can_open": True, "can_close": False, "blocks": [
        (0, "07:00", "13:00", "preferred"), (1, "07:00", "13:00", "preferred"),
        (2, "07:00", "13:00", "preferred"), (3, "07:00", "13:00", "available"),
        (4, "07:00", "13:00", "available")]},
    {"can_open": False, "can_close": True, "blocks": [
        (0, "13:00", "19:00", "available"), (1, "13:00", "19:00", "available"),
        (2, "13:00", "19:00", "preferred"), (3, "13:00", "19:00", "preferred"),
        (4, "13:00", "19:00", "available")]},
    {"can_open": False, "can_close": False, "blocks": [
        (0, "09:00", "15:00", "preferred"), (2, "09:00", "15:00", "preferred"),
        (4, "09:00", "15:00", "available"), (1, "10:00", "16:00", "available")]},
    {"can_open": True, "can_close": True, "blocks": [
        (5, "08:00", "17:00", "preferred"), (6, "08:00", "17:00", "preferred"),
        (3, "15:00", "19:00", "available"), (4, "15:00", "19:00", "available")]},
    {"can_open": True, "can_close": False, "blocks": [
        (1, "07:00", "12:00", "preferred"), (3, "07:00", "12:00", "preferred"),
        (0, "07:00", "11:00", "available")]},
    {"can_open": False, "can_close": True, "blocks": [
        (0, "16:00", "19:00", "available"), (1, "16:00", "19:00", "available"),
        (2, "16:00", "19:00", "available"), (4, "14:00", "19:00", "preferred")]},
    {"can_open": False, "can_close": False, "blocks": [
        (2, "10:00", "16:00", "available"), (4, "10:00", "16:00", "available"),
        (5, "10:00", "17:00", "preferred"), (6, "10:00", "17:00", "available")]},
]

# email -> assigned pattern (owner excluded from scheduling)
_STAFF_EMAILS = [s[1] for s in STAFF if s[3] == "staff"]
EMP_PATTERN = {email: PATTERNS[i % len(PATTERNS)] for i, email in enumerate(_STAFF_EMAILS)}

OPERATING_HOURS = {
    0: ("07:00", "19:00"), 1: ("07:00", "19:00"), 2: ("07:00", "19:00"),
    3: ("07:00", "19:00"), 4: ("07:00", "19:00"),
    5: ("08:00", "17:00"), 6: ("08:00", "17:00"),
}

# Barista coverage: (start, end, min, ideal)
WEEKDAY_COVERAGE = [
    ("07:00", "09:30", 2, 3), ("09:30", "11:30", 1, 2),
    ("11:30", "13:30", 2, 2), ("13:30", "19:00", 1, 2),
]
WEEKEND_COVERAGE = [("08:00", "11:00", 1, 2), ("11:00", "17:00", 1, 2)]
# Kitchen Staff coverage (weekdays, lunch prep/service)
KITCHEN_COVERAGE = [("10:00", "14:00", 1, 1)]

SEMESTER_START, SEMESTER_END = "2026-08-25", "2026-12-15"
DEADLINE_DOW, DEADLINE_TIME = 3, "23:59"

TIME_OFF = [
    ("zoya.kumar@tufts.edu", "2026-11-20 00:00", "2026-11-20 23:59", "Exam", "requested"),
]


def database_url() -> str:
    load_dotenv(PROJECT_ROOT / ".env")
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        sys.exit("DATABASE_URL is not set. Copy .env.example to .env and fill it in.")
    return url


def reset(cur) -> None:
    for table in (
        "ai_logs", "shifts", "schedules",
        "time_off", "availability_blocks", "availability_sets",
        "coverage_requirements", "app_settings", "operating_hours", "shift_rules",
        "employee_positions", "qualifications", "positions", "employees", "locations",
    ):
        cur.execute(f"delete from {table}")


def _count(cur, table: str) -> int:
    cur.execute(f"select count(*) as n from {table}")
    return cur.fetchone()["n"]


def seed(cur) -> None:
    cur.execute("insert into locations (name) values (%s) on conflict (name) do nothing", (LOCATION_NAME,))
    cur.execute("select id from locations where name = %s", (LOCATION_NAME,))
    location_id = cur.fetchone()["id"]

    position_ids: dict = {}
    for name in POSITIONS:
        cur.execute(
            "insert into positions (location_id, name) values (%s, %s) on conflict (location_id, name) do nothing",
            (location_id, name))
        cur.execute("select id from positions where location_id = %s and name = %s", (location_id, name))
        position_ids[name] = cur.fetchone()["id"]

    emp_ids: dict = {}
    for name, email, phone, role, rate, max_h, min_h in STAFF:
        cur.execute(
            """
            insert into employees
                (location_id, name, email, phone, role, hourly_rate, max_hours_per_week, min_hours_per_week)
            values (%s, %s, %s, %s, %s, %s, %s, %s)
            on conflict (email) do update set
                location_id=excluded.location_id, name=excluded.name, phone=excluded.phone,
                role=excluded.role, hourly_rate=excluded.hourly_rate,
                max_hours_per_week=excluded.max_hours_per_week, min_hours_per_week=excluded.min_hours_per_week
            returning id
            """,
            (location_id, name, email, phone, role, rate, max_h, min_h))
        emp_id = cur.fetchone()["id"]
        emp_ids[email] = emp_id

        for pos_name in POSITION_ASSIGNMENTS.get(email, []):
            cur.execute(
                "insert into employee_positions (employee_id, position_id) values (%s, %s) on conflict do nothing",
                (emp_id, position_ids[pos_name]))

        if role == "owner":
            can_open, can_close = True, True
        else:
            pat = EMP_PATTERN.get(email, {})
            can_open, can_close = pat.get("can_open", False), pat.get("can_close", False)
        cur.execute(
            """
            insert into qualifications (employee_id, can_open, can_close) values (%s, %s, %s)
            on conflict (employee_id) do update set can_open=excluded.can_open, can_close=excluded.can_close
            """,
            (emp_id, can_open, can_close))

    # Operating hours (upsert)
    for dow, (o, c) in OPERATING_HOURS.items():
        cur.execute(
            """
            insert into operating_hours (location_id, day_of_week, open_time, close_time)
            values (%s, %s, %s::time, %s::time)
            on conflict (location_id, day_of_week) do update set
                open_time=excluded.open_time, close_time=excluded.close_time
            """,
            (location_id, dow, o, c))

    cur.execute("insert into shift_rules (location_id) values (%s) on conflict (location_id) do nothing",
                (location_id,))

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
        (location_id, SEMESTER_START, SEMESTER_END, DEADLINE_DOW, DEADLINE_TIME))

    if _count(cur, "coverage_requirements") == 0:
        barista, kitchen = position_ids["Barista"], position_ids["Kitchen Staff"]
        for dow in range(0, 5):
            for start, end, mn, ideal in WEEKDAY_COVERAGE:
                cur.execute(
                    "insert into coverage_requirements (location_id, day_of_week, start_time, end_time, position_id, min_staff, ideal_staff)"
                    " values (%s, %s, %s::time, %s::time, %s, %s, %s)",
                    (location_id, dow, start, end, barista, mn, ideal))
            for start, end, mn, ideal in KITCHEN_COVERAGE:
                cur.execute(
                    "insert into coverage_requirements (location_id, day_of_week, start_time, end_time, position_id, min_staff, ideal_staff)"
                    " values (%s, %s, %s::time, %s::time, %s, %s, %s)",
                    (location_id, dow, start, end, kitchen, mn, ideal))
        for dow in (5, 6):
            for start, end, mn, ideal in WEEKEND_COVERAGE:
                cur.execute(
                    "insert into coverage_requirements (location_id, day_of_week, start_time, end_time, position_id, min_staff, ideal_staff)"
                    " values (%s, %s, %s::time, %s::time, %s, %s, %s)",
                    (location_id, dow, start, end, barista, mn, ideal))

    if _count(cur, "availability_sets") == 0:
        for email, pat in EMP_PATTERN.items():
            cur.execute(
                """
                insert into availability_sets (employee_id, period_type, effective_from, effective_to, note, status)
                values (%s, 'semester', %s::date, %s::date, %s, 'active') returning id
                """,
                (emp_ids[email], SEMESTER_START, SEMESTER_END, "Sample availability (placeholder)"))
            set_id = cur.fetchone()["id"]
            for dow, start, end, pref in pat["blocks"]:
                cur.execute(
                    "insert into availability_blocks (availability_set_id, day_of_week, start_time, end_time, preference)"
                    " values (%s, %s, %s::time, %s::time, %s)",
                    (set_id, dow, start, end, pref))

    if _count(cur, "time_off") == 0:
        for email, start, end, reason, status in TIME_OFF:
            cur.execute(
                "insert into time_off (employee_id, start_datetime, end_datetime, reason, status)"
                " values (%s, %s::timestamptz, %s::timestamptz, %s, %s)",
                (emp_ids[email], start, end, reason, status))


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
                      ("employees", "positions", "coverage_requirements", "availability_sets", "time_off")}
    print("seed complete:", ", ".join(f"{n} {t}" for t, n in counts.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
