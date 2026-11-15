"""Parse a Sling timesheet CSV. Column names live in a map (the exact export
headers must be confirmed against a real Luxor export), so adapting to the real
file is a config change, not a code change. Pure (no DB)."""
from __future__ import annotations

import csv
import io
from datetime import datetime

# our field -> candidate header names (case-insensitive)
SLING_COLUMN_MAP = {
    "employee_name": ["Employee", "Name", "Employee Name", "Full Name"],
    "employee_email": ["Email", "Employee Email", "E-mail"],
    "clock_in": ["Clock In", "Start", "Shift Start", "Start Time", "Clock-in"],
    "clock_out": ["Clock Out", "End", "Shift End", "End Time", "Clock-out"],
    "break_minutes": ["Break", "Break (min)", "Unpaid Break", "Break Minutes"],
}

_DT_FORMATS = (
    "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S",
    "%m/%d/%Y %H:%M", "%m/%d/%Y %I:%M %p", "%m/%d/%y %H:%M", "%m/%d/%y %I:%M %p",
)


def _parse_dt(s):
    s = (s or "").strip()
    if not s:
        return None
    for fmt in _DT_FORMATS:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def _int(s):
    try:
        return int(float((s or "").strip()))
    except (TypeError, ValueError):
        return 0


def _find(header, candidates):
    low = {h.lower().strip(): h for h in header}
    for c in candidates:
        if c.lower() in low:
            return low[c.lower()]
    return None


def parse_sling_csv(text, column_map=None) -> dict:
    """Return {columns: {field: matched_header}, rows: [{employee_name, employee_email,
    clock_in, clock_out, break_minutes}]}."""
    column_map = column_map or SLING_COLUMN_MAP
    reader = csv.DictReader(io.StringIO(text))
    header = reader.fieldnames or []
    cols = {field: _find(header, cands) for field, cands in column_map.items()}
    rows = []
    for r in reader:
        def g(field):
            col = cols.get(field)
            return r.get(col) if col else None

        ci = _parse_dt(g("clock_in"))
        if not ci:
            continue
        rows.append({
            "employee_name": (g("employee_name") or "").strip(),
            "employee_email": (g("employee_email") or "").strip(),
            "clock_in": ci,
            "clock_out": _parse_dt(g("clock_out")),
            "break_minutes": _int(g("break_minutes")),
        })
    return {"columns": cols, "rows": rows}
