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
import random
import sys
import uuid
from datetime import datetime, timedelta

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


# ---------------------------------------------------------------------------
# Inventory + sales sample data (menu, ingredients, recipes, 8 weeks of orders).
# Sample only — replace with Luxor's real menu, recipes, and suppliers.
# ---------------------------------------------------------------------------

# name, unit, unit_cost ($/unit), par_level, reorder_point, supplier, storage_area
INGREDIENTS = [
    ("Espresso Beans", "oz", 0.55, 640, 240, "Counter Culture", "Dry Storage"),
    ("Drip Coffee Grounds", "oz", 0.35, 480, 160, "Counter Culture", "Dry Storage"),
    ("Whole Milk", "oz", 0.045, 2560, 1024, "Local Dairy", "Walk-in"),
    ("Oat Milk", "oz", 0.09, 1280, 512, "Oatly", "Walk-in"),
    ("Almond Milk", "oz", 0.08, 640, 256, "Califia", "Walk-in"),
    ("Heavy Cream", "oz", 0.10, 320, 128, "Local Dairy", "Walk-in"),
    ("Matcha Powder", "g", 0.20, 500, 200, "Ippodo", "Dry Storage"),
    ("Chai Concentrate", "oz", 0.12, 320, 128, "Oregon Chai", "Walk-in"),
    ("Cocoa Powder", "g", 0.03, 2000, 800, "Ghirardelli", "Dry Storage"),
    ("Vanilla Syrup", "oz", 0.08, 320, 128, "Monin", "Dry Storage"),
    ("Caramel Syrup", "oz", 0.08, 320, 128, "Monin", "Dry Storage"),
    ("Hazelnut Syrup", "oz", 0.08, 160, 64, "Monin", "Dry Storage"),
    ("Loose Tea", "g", 0.10, 500, 200, "Rishi", "Dry Storage"),
    ("Sugar", "g", 0.002, 10000, 4000, "Domino", "Dry Storage"),
    ("Ice", "oz", 0.005, 5000, 2000, "In-house", "Walk-in"),
    ("Croissants", "each", 0.85, 120, 40, "Iggy's", "Pastry Case"),
    ("Pain au Chocolat", "each", 0.95, 80, 30, "Iggy's", "Pastry Case"),
    ("Almond Croissants", "each", 1.10, 60, 24, "Iggy's", "Pastry Case"),
    ("Muffins", "each", 0.70, 100, 36, "Iggy's", "Pastry Case"),
    ("Scones", "each", 0.75, 60, 24, "Iggy's", "Pastry Case"),
    ("Cookies", "each", 0.40, 150, 60, "In-house", "Pastry Case"),
    ("Brownies", "each", 0.60, 80, 30, "In-house", "Pastry Case"),
    ("Bagels", "each", 0.45, 120, 48, "Bagel Co", "Freezer"),
    ("Cream Cheese", "oz", 0.09, 320, 128, "Local Dairy", "Walk-in"),
    ("Bread Slices", "each", 0.20, 400, 160, "When Pigs Fly", "Freezer"),
    ("Avocado", "each", 0.80, 80, 30, "Produce Co", "Walk-in"),
    ("Eggs", "each", 0.25, 360, 144, "Local Farm", "Walk-in"),
    ("Turkey Slices", "oz", 0.30, 320, 128, "Boar's Head", "Walk-in"),
    ("Cheese Slices", "each", 0.15, 400, 160, "Local Dairy", "Walk-in"),
    ("Greek Yogurt", "oz", 0.07, 480, 192, "Fage", "Walk-in"),
    ("Granola", "oz", 0.10, 320, 128, "In-house", "Dry Storage"),
    ("Mixed Berries", "oz", 0.25, 240, 96, "Produce Co", "Walk-in"),
    ("Bottled Water", "each", 0.30, 200, 80, "Poland Spring", "Dry Storage"),
]

# name, clover_item_id, price_cents
MENU_ITEMS = [
    ("Espresso", "m-espresso", 325), ("Double Espresso", "m-dbl-espresso", 375),
    ("Americano", "m-americano", 375), ("Latte", "m-latte", 495),
    ("Cappuccino", "m-cappuccino", 475), ("Flat White", "m-flatwhite", 495),
    ("Cortado", "m-cortado", 425), ("Macchiato", "m-macchiato", 375),
    ("Mocha", "m-mocha", 545), ("Caramel Latte", "m-caramel-latte", 545),
    ("Vanilla Latte", "m-vanilla-latte", 545), ("Hazelnut Latte", "m-hazelnut-latte", 545),
    ("Cold Brew", "m-coldbrew", 475), ("Iced Latte", "m-iced-latte", 525),
    ("Drip Coffee", "m-drip", 295), ("Chai Latte", "m-chai", 495),
    ("Matcha Latte", "m-matcha", 525), ("Hot Chocolate", "m-hotchoc", 425),
    ("Hot Tea", "m-tea", 350), ("Iced Tea", "m-iced-tea", 375),
    ("Croissant", "m-croissant", 395), ("Pain au Chocolat", "m-pain-choc", 425),
    ("Almond Croissant", "m-almond-croissant", 495), ("Muffin", "m-muffin", 375),
    ("Scone", "m-scone", 375), ("Cookie", "m-cookie", 295),
    ("Brownie", "m-brownie", 350), ("Bagel with Cream Cheese", "m-bagel", 425),
    ("Avocado Toast", "m-avo-toast", 895), ("Breakfast Sandwich", "m-breakfast-sando", 795),
    ("Turkey Sandwich", "m-turkey-sando", 925), ("Yogurt Parfait", "m-parfait", 625),
    ("Bottled Water", "m-water", 250),
]

# clover_item_id -> [(ingredient_name, qty_per_unit)]
RECIPES = {
    "m-espresso": [("Espresso Beans", 0.33)],
    "m-dbl-espresso": [("Espresso Beans", 0.66)],
    "m-americano": [("Espresso Beans", 0.66)],
    "m-latte": [("Espresso Beans", 0.5), ("Whole Milk", 8)],
    "m-cappuccino": [("Espresso Beans", 0.5), ("Whole Milk", 5)],
    "m-flatwhite": [("Espresso Beans", 0.66), ("Whole Milk", 5)],
    "m-cortado": [("Espresso Beans", 0.5), ("Whole Milk", 2)],
    "m-macchiato": [("Espresso Beans", 0.5), ("Whole Milk", 1)],
    "m-mocha": [("Espresso Beans", 0.5), ("Whole Milk", 8), ("Cocoa Powder", 15)],
    "m-caramel-latte": [("Espresso Beans", 0.5), ("Whole Milk", 8), ("Caramel Syrup", 1)],
    "m-vanilla-latte": [("Espresso Beans", 0.5), ("Whole Milk", 8), ("Vanilla Syrup", 1)],
    "m-hazelnut-latte": [("Espresso Beans", 0.5), ("Whole Milk", 8), ("Hazelnut Syrup", 1)],
    "m-coldbrew": [("Drip Coffee Grounds", 1.5), ("Ice", 8)],
    "m-iced-latte": [("Espresso Beans", 0.5), ("Whole Milk", 6), ("Ice", 6)],
    "m-drip": [("Drip Coffee Grounds", 0.8)],
    "m-chai": [("Chai Concentrate", 4), ("Whole Milk", 6)],
    "m-matcha": [("Matcha Powder", 4), ("Whole Milk", 8)],
    "m-hotchoc": [("Cocoa Powder", 20), ("Whole Milk", 10)],
    "m-tea": [("Loose Tea", 5)],
    "m-iced-tea": [("Loose Tea", 5), ("Ice", 8)],
    "m-croissant": [("Croissants", 1)],
    "m-pain-choc": [("Pain au Chocolat", 1)],
    "m-almond-croissant": [("Almond Croissants", 1)],
    "m-muffin": [("Muffins", 1)],
    "m-scone": [("Scones", 1)],
    "m-cookie": [("Cookies", 1)],
    "m-brownie": [("Brownies", 1)],
    "m-bagel": [("Bagels", 1), ("Cream Cheese", 2)],
    "m-avo-toast": [("Bread Slices", 2), ("Avocado", 1), ("Eggs", 1)],
    "m-breakfast-sando": [("Bagels", 1), ("Eggs", 2), ("Cheese Slices", 1)],
    "m-turkey-sando": [("Bread Slices", 2), ("Turkey Slices", 4), ("Cheese Slices", 1)],
    "m-parfait": [("Greek Yogurt", 8), ("Granola", 2), ("Mixed Berries", 3)],
    "m-water": [("Bottled Water", 1)],
}

# Relative popularity for order generation.
POPULARITY = {
    "m-latte": 20, "m-drip": 16, "m-cappuccino": 12, "m-croissant": 12, "m-americano": 9,
    "m-iced-latte": 9, "m-cookie": 8, "m-muffin": 8, "m-cold-brew": 7, "m-coldbrew": 7,
    "m-mocha": 6, "m-vanilla-latte": 6, "m-caramel-latte": 6, "m-chai": 5, "m-matcha": 5,
    "m-flatwhite": 5, "m-bagel": 5, "m-espresso": 4, "m-cortado": 4, "m-pain-choc": 5,
    "m-almond-croissant": 4, "m-scone": 4, "m-brownie": 4, "m-hotchoc": 3, "m-tea": 3,
    "m-iced-tea": 3, "m-avo-toast": 4, "m-breakfast-sando": 4, "m-turkey-sando": 3,
    "m-parfait": 3, "m-water": 4, "m-macchiato": 2, "m-dbl-espresso": 3, "m-hazelnut-latte": 3,
}

WEEKDAY_HOURS = {7: 4, 8: 10, 9: 9, 10: 5, 11: 5, 12: 8, 13: 7, 14: 4, 15: 3, 16: 3, 17: 3, 18: 2}
WEEKEND_HOURS = {8: 5, 9: 8, 10: 10, 11: 9, 12: 7, 13: 5, 14: 4, 15: 4, 16: 3}
ORDERS_BASE = 2.0

# Ingredients the demo shows as over-used (bigger positive variance).
SHRINK_TARGETS = {"Whole Milk", "Oat Milk", "Croissants", "Muffins", "Cookies"}
# Ingredients the demo shows below reorder point (so the reorder list isn't empty).
LOW_STOCK = {"Oat Milk", "Almond Croissants", "Avocado", "Hazelnut Syrup", "Cream Cheese", "Granola"}


def seed_inventory(cur, location_id, emp_ids) -> None:
    if _count(cur, "ingredients") > 0:
        return  # already seeded

    ing: dict = {}  # name -> (id, par, unit_cost, reorder)
    for name, unit, cost, par, reorder, supplier, area in INGREDIENTS:
        cur.execute(
            "insert into ingredients (location_id, name, unit, unit_cost, par_level, reorder_point, supplier, storage_area)"
            " values (%s, %s, %s, %s, %s, %s, %s, %s) returning id",
            (location_id, name, unit, cost, par, reorder, supplier, area))
        ing[name] = (cur.fetchone()["id"], float(par), float(cost), float(reorder))

    mi: dict = {}  # clover_item_id -> id
    for name, cid, price in MENU_ITEMS:
        cur.execute(
            "insert into menu_items (location_id, name, clover_item_id, price_cents) values (%s, %s, %s, %s) returning id",
            (location_id, name, cid, price))
        mi[cid] = cur.fetchone()["id"]

    for cid, lines in RECIPES.items():
        for ing_name, qty in lines:
            if ing_name in ing:
                cur.execute(
                    "insert into recipes (menu_item_id, ingredient_id, quantity) values (%s, %s, %s)"
                    " on conflict do nothing",
                    (mi[cid], ing[ing_name][0], qty))

    # 8 weeks of Clover-shaped orders (deterministic).
    random.seed(42)
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    start_day = today - timedelta(days=56)
    menu_ids = [m[1] for m in MENU_ITEMS]
    prices = {m[1]: m[2] for m in MENU_ITEMS}
    names = {m[1]: m[0] for m in MENU_ITEMS}
    weights = [POPULARITY.get(cid, 3) for cid in menu_ids]

    orders, line_rows = [], []
    seq = 0
    for d in range(56):
        day = start_day + timedelta(days=d)
        hours = WEEKEND_HOURS if day.weekday() >= 5 else WEEKDAY_HOURS
        for hour, hw in hours.items():
            n = int(round(hw * ORDERS_BASE * random.uniform(0.7, 1.3)))
            for _ in range(n):
                seq += 1
                oid = uuid.uuid4()
                n_items = random.choices([1, 2, 3], weights=[0.5, 0.35, 0.15])[0]
                total = 0
                for cid in random.choices(menu_ids, weights=weights, k=n_items):
                    qty = 1 if random.random() > 0.1 else 2
                    total += prices[cid] * qty
                    line_rows.append((oid, cid, names[cid], prices[cid], qty))
                ordered_at = day + timedelta(hours=hour, minutes=random.randint(0, 59),
                                             seconds=random.randint(0, 59))
                orders.append((oid, location_id, f"seed-{seq}", ordered_at, total))

    cur.executemany(
        "insert into sales_orders (id, location_id, clover_order_id, ordered_at, total_cents)"
        " values (%s, %s, %s, %s, %s)", orders)
    cur.executemany(
        "insert into sales_line_items (order_id, clover_item_id, name, price_cents, quantity)"
        " values (%s, %s, %s, %s, %s)", line_rows)

    # Usage per ingredient over the whole window.
    cur.execute(
        """
        select r.ingredient_id, sum(sli.quantity * r.quantity) as usage
        from sales_line_items sli
        join menu_items mi on mi.clover_item_id = sli.clover_item_id
        join recipes r on r.menu_item_id = mi.id
        where mi.location_id = %s
        group by r.ingredient_id
        """,
        (location_id,))
    usage = {row["ingredient_id"]: float(row["usage"]) for row in cur.fetchall()}

    # Counts + deliveries so estimated stock, reorder, and variance are meaningful.
    # Model: full count 8 weeks ago, restocking deliveries in between, a recent
    # count today. Deliveries are chosen so the recent count lands at a realistic
    # current level; the gap between the count-math prediction and the recent
    # count is the variance (positive = over-use) for the SHRINK_TARGETS.
    now = datetime.now()
    t_initial, t_delivery, t_recent = now - timedelta(days=56), now - timedelta(days=28), now - timedelta(days=1)
    counts, dels = [], []
    for name, (ing_id, par, cost, reorder) in ing.items():
        u = usage.get(ing_id, 0.0)
        shrink = round(u * (0.08 if name in SHRINK_TARGETS else 0.01), 1)
        # recent (current) count: below reorder for the low set, healthy otherwise.
        if name in LOW_STOCK:
            recent = round(reorder * 0.7, 1)
        else:
            recent = round(par * (0.45 + 0.25 * random.random()), 1)
        # Pick the baseline + delivery so variance == shrink and delivery >= 0.
        initial = round(min(par, shrink + recent + u), 1)
        delivered = round(shrink + recent + u - initial, 2)
        counts.append((ing_id, initial, t_initial))
        counts.append((ing_id, recent, t_recent))
        if delivered > 0.001:
            dels.append((ing_id, delivered, cost, t_delivery))
    cur.executemany(
        "insert into stock_counts (ingredient_id, counted_qty, counted_at) values (%s, %s, %s)", counts)
    cur.executemany(
        "insert into deliveries (ingredient_id, qty, unit_cost, received_at) values (%s, %s, %s, %s)", dels)


SHIFT_TEMPLATES = {"weekday": [(7, 13), (10, 16), (13, 19)], "weekend": [(8, 13), (12, 17)]}


def seed_timesheets(cur, location_id, emp_ids) -> None:
    """8 weeks of Sling-shaped timesheets (staffing is roughly flat, so rush hours
    read as understaffed and slow hours as overstaffed against order volume)."""
    if _count(cur, "timesheets") > 0:
        return
    staff_emails = [s[1] for s in STAFF if s[3] == "staff"]
    random.seed(7)
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    start_day = today - timedelta(days=56)
    rows = []
    idx = 0
    for d in range(56):
        day = start_day + timedelta(days=d)
        tmpl = SHIFT_TEMPLATES["weekend" if day.weekday() >= 5 else "weekday"]
        for start_h, end_h in tmpl:
            email = staff_emails[idx % len(staff_emails)]
            idx += 1
            rows.append((emp_ids[email], day + timedelta(hours=start_h),
                         day + timedelta(hours=end_h), 30 if (end_h - start_h) >= 5 else 0, "sling_csv"))
    cur.executemany(
        "insert into timesheets (employee_id, clock_in, clock_out, break_minutes, source)"
        " values (%s, %s, %s, %s, %s)", rows)


def database_url() -> str:
    load_dotenv(PROJECT_ROOT / ".env")
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        sys.exit("DATABASE_URL is not set. Copy .env.example to .env and fill it in.")
    return url


def reset(cur) -> None:
    for table in (
        "ai_logs", "shifts", "schedules", "timesheets",
        "sales_line_items", "sales_orders",
        "deliveries", "stock_counts", "recipes", "menu_items", "ingredients",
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

    seed_inventory(cur, location_id, emp_ids)
    seed_timesheets(cur, location_id, emp_ids)


def main(argv: list) -> int:
    do_reset = "--reset" in argv
    # prepare_threshold=None disables server-side prepared statements so the
    # seeder works through a transaction-mode pooler (e.g. the Supabase pooler).
    with psycopg.connect(
        database_url(), row_factory=dict_row, prepare_threshold=None
    ) as conn:
        with conn.cursor() as cur:
            if do_reset:
                print("resetting seeded tables ...")
                reset(cur)
            seed(cur)
        conn.commit()
        with conn.cursor() as cur:
            counts = {t: _count(cur, t) for t in
                      ("employees", "positions", "availability_sets",
                       "ingredients", "menu_items", "recipes", "sales_orders")}
    print("seed complete:", ", ".join(f"{n} {t}" for t, n in counts.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
