"""The scheduling engine: a pure function that turns scheduling inputs into a
weekly assignment using Google OR-Tools CP-SAT.

Design (see docs/DECISIONS.md D1):
- The *assignment* is done by a constraint solver, not an LLM. It guarantees every
  hard rule and is deterministic for the same inputs.
- This module is pure: inputs in, result out, no database calls. The DB adapter
  (scheduling/service.py) builds the inputs and persists the result.

Formulation: generate candidate shifts (boolean vars), enforce hard rules as
constraints, and minimize a weighted sum of soft penalties. Coverage shortfalls
and opener/closer gaps are *very-high-weight soft* terms, so the model is always
feasible and returns the best partial schedule plus a plain list of what it
could not cover — it never fails silently.

Hours and fairness are measured in slots (integers) for the solver; callers
convert to hours for display.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from ortools.sat.python import cp_model

WEEKEND_DAYS = {5, 6}  # Sat, Sun (0=Mon)

# Cap on the second attempt made when the normal time limit yields no solution.
FALLBACK_TIME_LIMIT_SECONDS = 60.0


# ---- inputs ----------------------------------------------------------------

@dataclass
class EmployeeInput:
    id: str
    name: str
    max_hours_per_week: float
    min_hours_per_week: Optional[float]
    can_open: bool
    can_close: bool
    position_ids: list                     # positions this employee can work
    availability: dict                     # {day_of_week: [(start_min, end_min, preference)]}
    hist_opens: int = 0
    hist_closes: int = 0
    hist_weekends: int = 0


@dataclass
class CoverageReq:
    day_of_week: int
    start_min: int
    end_min: int
    position_id: str
    min_staff: int
    ideal_staff: int


@dataclass
class OperatingDay:
    day_of_week: int
    open_min: int
    close_min: int


@dataclass
class ShiftRules:
    min_shift_hours: float = 3.0
    max_shift_hours: float = 8.0
    slot_minutes: int = 30
    max_days_per_week: int = 5
    min_rest_hours: float = 10.0


@dataclass
class LockedShift:
    employee_id: str
    position_id: Optional[str]
    day_of_week: int
    start_min: int
    end_min: int
    is_opener: bool = False
    is_closer: bool = False


@dataclass
class Weights:
    min_staff: int = 100000
    opener_closer: int = 100000
    ideal_staff: int = 1000
    fairness_hours: int = 300      # per slot of deviation
    overstaff: int = 100
    undesirable: int = 200
    preferred: int = 20            # bonus per preferred slot covered


@dataclass
class EngineInput:
    employees: list
    coverage: list
    operating: list
    rules: ShiftRules = field(default_factory=ShiftRules)
    locked: list = field(default_factory=list)
    weights: Weights = field(default_factory=Weights)
    time_limit_seconds: float = 8.0
    random_seed: int = 42


# ---- outputs ---------------------------------------------------------------

@dataclass
class OutShift:
    employee_id: str
    position_id: Optional[str]
    day_of_week: int
    start_min: int
    end_min: int
    is_opener: bool
    is_closer: bool
    locked: bool
    source: str


@dataclass
class Unfilled:
    day_of_week: int
    start_min: int
    end_min: int
    position_id: Optional[str]
    needed: int
    got: int
    reason: str


@dataclass
class EngineResult:
    shifts: list
    status: str
    unfilled: list
    fairness: dict


# ---- candidate generation --------------------------------------------------

@dataclass
class _Cand:
    idx: int
    emp: EmployeeInput
    position_id: str
    day: int
    start_min: int
    end_min: int
    dur_slots: int
    covers: list            # list of slot indices within the day
    pref_slots: int
    is_opener: bool
    is_closer: bool
    is_weekend: bool


def _windows_for(emp, day):
    return emp.availability.get(day, [])


def _fits_window(start, end, windows):
    for ws, we, _pref in windows:
        if start >= ws and end <= we:
            return True
    return False


def _pref_slot_count(start, end, slot, windows):
    """How many of the shift's slots fall in a 'preferred' window."""
    count = 0
    s = start
    while s < end:
        for ws, we, pref in windows:
            if pref == "preferred" and s >= ws and s + slot <= we:
                count += 1
                break
        s += slot
    return count


def _generate_candidates(inp: EngineInput):
    rules = inp.rules
    slot = rules.slot_minutes
    min_dur = max(1, round(rules.min_shift_hours * 60 / slot))
    max_dur = max(min_dur, round(rules.max_shift_hours * 60 / slot))
    op = {o.day_of_week: o for o in inp.operating}

    cands = []
    idx = 0
    # Deterministic order: employees, days, positions, start, duration.
    for emp in sorted(inp.employees, key=lambda e: str(e.id)):
        for day in sorted(op):
            o = op[day]
            windows = _windows_for(emp, day)
            if not windows:
                continue
            n_slots = (o.close_min - o.open_min) // slot
            for position_id in sorted(emp.position_ids, key=str):
                for start_slot in range(0, n_slots):
                    start_min = o.open_min + start_slot * slot
                    for dur in range(min_dur, max_dur + 1):
                        end_min = start_min + dur * slot
                        if end_min > o.close_min:
                            break
                        if not _fits_window(start_min, end_min, windows):
                            continue
                        covers = list(range(start_slot, start_slot + dur))
                        cands.append(_Cand(
                            idx=idx, emp=emp, position_id=position_id, day=day,
                            start_min=start_min, end_min=end_min, dur_slots=dur,
                            covers=covers,
                            pref_slots=_pref_slot_count(start_min, end_min, slot, windows),
                            is_opener=(start_min == o.open_min and emp.can_open),
                            is_closer=(end_min == o.close_min and emp.can_close),
                            is_weekend=(day in WEEKEND_DAYS),
                        ))
                        idx += 1
    return cands


# ---- the solve -------------------------------------------------------------

def _fair_share_targets(inp: EngineInput, slot):
    """Fair-share target per employee in slots: total required slots / active
    staff, capped by availability and max hours, leftover redistributed."""
    total_required = 0
    for c in inp.coverage:
        slots = (c.end_min - c.start_min) // slot
        total_required += c.min_staff * slots

    caps = {}
    for e in inp.employees:
        avail_slots = 0
        for day, windows in e.availability.items():
            for ws, we, _p in windows:
                avail_slots += (we - ws) // slot
        max_slots = int(e.max_hours_per_week * 60 / slot)
        caps[e.id] = min(avail_slots, max_slots)

    targets = {e.id: 0 for e in inp.employees}
    remaining = total_required
    pool = [e.id for e in inp.employees]
    # Iteratively give each uncapped person an equal share.
    while remaining > 0 and pool:
        share = remaining // len(pool)
        if share == 0:
            break
        progressed = False
        for eid in list(pool):
            give = min(share, caps[eid] - targets[eid])
            if give > 0:
                targets[eid] += give
                remaining -= give
                progressed = True
            if targets[eid] >= caps[eid]:
                pool.remove(eid)
        if not progressed:
            break
    return targets


def solve(inp: EngineInput) -> EngineResult:
    slot = inp.rules.slot_minutes
    w = inp.weights
    op = {o.day_of_week: o for o in inp.operating}
    cands = _generate_candidates(inp)

    model = cp_model.CpModel()
    x = {c.idx: model.NewBoolVar(f"x{c.idx}") for c in cands}

    by_emp_day: dict = {}
    by_emp: dict = {}
    for c in cands:
        by_emp_day.setdefault((c.emp.id, c.day), []).append(c)
        by_emp.setdefault(c.emp.id, []).append(c)

    # Locked shifts: fixed contributions, and the employee's locked days are off-limits.
    locked_by_emp: dict = {}
    for ls in inp.locked:
        locked_by_emp.setdefault(ls.employee_id, []).append(ls)

    emp_by_id = {e.id: e for e in inp.employees}
    obj_terms = []  # (coeff, var)

    # ---- hard constraints --------------------------------------------------
    for e in inp.employees:
        locked = locked_by_emp.get(e.id, [])
        locked_days = {ls.day_of_week for ls in locked}
        locked_slots = sum((ls.end_min - ls.start_min) // slot for ls in locked)

        # At most one shift per employee per day; none on a locked day.
        for day in op:
            day_cands = by_emp_day.get((e.id, day), [])
            if day in locked_days:
                for c in day_cands:
                    model.Add(x[c.idx] == 0)
            elif day_cands:
                model.Add(sum(x[c.idx] for c in day_cands) <= 1)

        emp_cands = [c for c in by_emp.get(e.id, []) if c.day not in locked_days]

        # Weekly hours cap (slots).
        max_slots = int(e.max_hours_per_week * 60 / slot)
        if emp_cands:
            model.Add(sum(c.dur_slots * x[c.idx] for c in emp_cands) <= max_slots - locked_slots)

        # Days worked cap.
        day_sums = []
        for day in op:
            if day in locked_days:
                continue
            dc = by_emp_day.get((e.id, day), [])
            if dc:
                day_sums.append(sum(x[c.idx] for c in dc))
        if day_sums:
            model.Add(sum(day_sums) <= inp.rules.max_days_per_week - len(locked_days))

    # Rest between consecutive days (only needed if the overnight gap can violate it).
    if op:
        min_overnight = (1440 - max(o.close_min for o in op.values())) + min(o.open_min for o in op.values())
        min_rest_min = int(inp.rules.min_rest_hours * 60)
        if min_rest_min > min_overnight:
            for e in inp.employees:
                for day in op:
                    nxt = day + 1
                    if nxt not in op:
                        continue
                    a_list = by_emp_day.get((e.id, day), [])
                    b_list = by_emp_day.get((e.id, nxt), [])
                    for a in a_list:
                        for b in b_list:
                            gap = (1440 - a.end_min) + b.start_min
                            if gap < min_rest_min:
                                model.Add(x[a.idx] + x[b.idx] <= 1)

    # ---- coverage (soft) ---------------------------------------------------
    # required[(day, slot_idx, position)] = (min_staff, ideal_staff)
    required: dict = {}
    for c in inp.coverage:
        if c.day_of_week not in op:
            continue
        o = op[c.day_of_week]
        s = max(c.start_min, o.open_min)
        e_ = min(c.end_min, o.close_min)
        si = (s - o.open_min) // slot
        ei = (e_ - o.open_min) // slot
        for k in range(si, ei):
            key = (c.day_of_week, k, c.position_id)
            mn, idl = required.get(key, (0, 0))
            required[key] = (max(mn, c.min_staff), max(idl, c.ideal_staff))

    # candidate coverage map
    cover_map: dict = {}
    for c in cands:
        for k in c.covers:
            cover_map.setdefault((c.day, k, c.position_id), []).append(c.idx)

    def locked_cover(day, k, pos):
        n = 0
        o = op[day]
        for ls in inp.locked:
            if ls.day_of_week != day or ls.position_id != pos:
                continue
            si = (ls.start_min - o.open_min) // slot
            ei = (ls.end_min - o.open_min) // slot
            if si <= k < ei:
                n += 1
        return n

    cover_info = {}  # key -> (expr, min, ideal)
    for key, (mn, idl) in required.items():
        day, k, pos = key
        ids = cover_map.get(key, [])
        expr = sum(x[i] for i in ids) + locked_cover(day, k, pos)
        cover_info[key] = (expr, mn, idl)

        under_min = model.NewIntVar(0, mn, f"um_{day}_{k}")
        model.Add(under_min >= mn - expr)
        obj_terms.append((w.min_staff, under_min))

        if idl > mn:
            under_ideal = model.NewIntVar(0, idl, f"ui_{day}_{k}")
            model.Add(under_ideal >= idl - expr)
            obj_terms.append((w.ideal_staff, under_ideal))

        over = model.NewIntVar(0, len(inp.employees), f"ov_{day}_{k}")
        model.Add(over >= expr - idl)
        obj_terms.append((w.overstaff, over))

    # ---- opener / closer (soft, very high weight where feasible) -----------
    opener_feasible = {}
    closer_feasible = {}
    for day, o in op.items():
        openers = [c.idx for c in cands if c.day == day and c.is_opener]
        closers = [c.idx for c in cands if c.day == day and c.is_closer]
        # also satisfied by a locked opener/closer
        locked_open = any(ls.day_of_week == day and ls.is_opener for ls in inp.locked)
        locked_close = any(ls.day_of_week == day and ls.is_closer for ls in inp.locked)
        opener_feasible[day] = bool(openers) or locked_open
        closer_feasible[day] = bool(closers) or locked_close
        if openers and not locked_open:
            ok = model.NewBoolVar(f"open_ok_{day}")
            model.Add(ok <= sum(x[i] for i in openers))
            miss = model.NewIntVar(0, 1, f"open_miss_{day}")
            model.Add(miss == 1 - ok)
            obj_terms.append((w.opener_closer, miss))
        if closers and not locked_close:
            ok = model.NewBoolVar(f"close_ok_{day}")
            model.Add(ok <= sum(x[i] for i in closers))
            miss = model.NewIntVar(0, 1, f"close_miss_{day}")
            model.Add(miss == 1 - ok)
            obj_terms.append((w.opener_closer, miss))

    # ---- fairness: hours vs fair-share target ------------------------------
    targets = _fair_share_targets(inp, slot)
    for e in inp.employees:
        locked = locked_by_emp.get(e.id, [])
        locked_days = {ls.day_of_week for ls in locked}
        locked_slots = sum((ls.end_min - ls.start_min) // slot for ls in locked)
        emp_cands = [c for c in by_emp.get(e.id, []) if c.day not in locked_days]
        assigned = sum(c.dur_slots * x[c.idx] for c in emp_cands) + locked_slots if emp_cands else locked_slots
        tgt = targets.get(e.id, 0)
        dev_pos = model.NewIntVar(0, 10000, f"dp_{e.id}")
        dev_neg = model.NewIntVar(0, 10000, f"dn_{e.id}")
        model.Add(assigned - tgt == dev_pos - dev_neg)
        obj_terms.append((w.fairness_hours, dev_pos))
        obj_terms.append((w.fairness_hours, dev_neg))

    # ---- undesirable-shift balancing (opens/closes/weekends) ---------------
    max_und = model.NewIntVar(0, 10000, "max_und")
    for e in inp.employees:
        locked = locked_by_emp.get(e.id, [])
        locked_days = {ls.day_of_week for ls in locked}
        emp_cands = [c for c in by_emp.get(e.id, []) if c.day not in locked_days]
        und_terms = []
        for c in emp_cands:
            weight = (1 if c.is_opener else 0) + (1 if c.is_closer else 0) + (1 if c.is_weekend else 0)
            if weight:
                und_terms.append(weight * x[c.idx])
        base = e.hist_opens + e.hist_closes + e.hist_weekends
        for ls in locked:
            base += (1 if ls.is_opener else 0) + (1 if ls.is_closer else 0) + (1 if ls.day_of_week in WEEKEND_DAYS else 0)
        model.Add(max_und >= base + (sum(und_terms) if und_terms else 0))
    obj_terms.append((w.undesirable, max_und))

    # ---- preferred-slot bonus ----------------------------------------------
    for c in cands:
        if c.pref_slots:
            obj_terms.append((-w.preferred * c.pref_slots, x[c.idx]))

    # ---- objective + solve -------------------------------------------------
    model.Minimize(sum(coeff * var for coeff, var in obj_terms))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = inp.time_limit_seconds
    solver.parameters.num_search_workers = 1          # deterministic
    solver.parameters.random_seed = inp.random_seed
    status = solver.Solve(model)
    if status == cp_model.UNKNOWN:
        # The time limit expired before the solver had any solution (a slow or
        # throttled CPU). Coverage is soft, so a solution always exists: take the
        # first one the search reaches instead of returning an empty schedule.
        solver.parameters.max_time_in_seconds = FALLBACK_TIME_LIMIT_SECONDS
        solver.parameters.stop_after_first_solution = True
        status = solver.Solve(model)
    status_name = solver.StatusName(status)

    shifts = []
    for ls in inp.locked:
        shifts.append(OutShift(ls.employee_id, ls.position_id, ls.day_of_week,
                               ls.start_min, ls.end_min, ls.is_opener, ls.is_closer,
                               locked=True, source="manual"))

    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        for c in cands:
            if solver.Value(x[c.idx]) == 1:
                shifts.append(OutShift(c.emp.id, c.position_id, c.day, c.start_min,
                                       c.end_min, c.is_opener, c.is_closer,
                                       locked=False, source="generated"))

    unfilled = _collect_unfilled(inp, op, cover_info, solver, status, opener_feasible, closer_feasible)
    fairness = _fairness_summary(inp, shifts, targets, slot)
    shifts.sort(key=lambda s: (s.day_of_week, s.start_min, str(s.employee_id)))
    return EngineResult(shifts=shifts, status=status_name, unfilled=unfilled, fairness=fairness)


def _collect_unfilled(inp, op, cover_info, solver, status, opener_feasible, closer_feasible):
    unfilled = []
    solved = status in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    for (day, k, pos), (expr, mn, idl) in sorted(cover_info.items()):
        got = int(solver.Value(expr)) if solved else 0
        if got < mn:
            o = op[day]
            s = o.open_min + k * inp.rules.slot_minutes
            unfilled.append(Unfilled(
                day_of_week=day, start_min=s, end_min=s + inp.rules.slot_minutes,
                position_id=pos, needed=mn, got=got,
                reason="not enough available/qualified staff",
            ))
    for day in op:
        if not opener_feasible.get(day, True):
            o = op[day]
            unfilled.append(Unfilled(day, o.open_min, o.open_min + inp.rules.slot_minutes,
                                     None, 1, 0, "no can_open employee is available to open"))
        if not closer_feasible.get(day, True):
            o = op[day]
            unfilled.append(Unfilled(day, o.close_min - inp.rules.slot_minutes, o.close_min,
                                     None, 1, 0, "no can_close employee is available to close"))
    return unfilled


def _fairness_summary(inp, shifts, targets, slot):
    rows = {}
    for e in inp.employees:
        rows[e.id] = {
            "name": e.name,
            "target_hours": round(targets.get(e.id, 0) * slot / 60, 1),
            "hours": 0.0, "opens": 0, "closes": 0, "weekends": 0,
        }
    for s in shifts:
        r = rows.get(s.employee_id)
        if not r:
            continue
        r["hours"] += round((s.end_min - s.start_min) / 60, 2)
        if s.is_opener:
            r["opens"] += 1
        if s.is_closer:
            r["closes"] += 1
        if s.day_of_week in WEEKEND_DAYS:
            r["weekends"] += 1
    for r in rows.values():
        r["hours"] = round(r["hours"], 1)
    return {"targets_slots": {str(k): v for k, v in targets.items()},
            "per_employee": {str(k): v for k, v in rows.items()}}
