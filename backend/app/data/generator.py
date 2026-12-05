"""Synthetic dealership: today's repair orders, stock, open orders, bookings,
and the history the ML models learn from.

Shaped like dealer-management-system (DMS) records so a real data adapter
could replace this file later. Everything is seeded, so runs are repeatable.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .catalog import (HIGH_MILEAGE_SHIFT, JOBS, MAKES, PARTS, STORES, SUPPLIERS, SYMPTOMS,
                      part_category, quoted_days)


@dataclass
class RepairOrder:
    id: str
    customer: str
    vehicle: str
    year: int
    mileage: int
    job: str
    arrival: int                  # minutes after opening when the car is available
    promised: int                 # promised pickup time
    waiter: bool = False          # customer waiting in the lobby -> speed matters more
    pay: str = "customer"         # "customer" or "warranty"
    walk_in: bool = False
    extra_minutes: int = 0        # other approved work on the same RO (inspection, add-ons)
    diagnosed_from: str | None = None
    status: str = "scheduled"     # scheduled | in_progress | waiting_parts | done | rescheduled
    done_minutes: int = 0
    needs_loaner: bool = True
    phone: str = "+1-555-0100"

    @property
    def minutes(self) -> int:
        return JOBS[self.job]["minutes"] + self.extra_minutes

    @property
    def remaining(self) -> int:
        return max(self.minutes - self.done_minutes, 0)

    @property
    def skill(self) -> str:
        return JOBS[self.job]["skill"]

    @property
    def parts(self) -> list[str]:
        return JOBS[self.job]["parts"]

    @property
    def revenue(self) -> int:
        return JOBS[self.job]["revenue"]

    @property
    def safety(self) -> bool:
        return JOBS[self.job]["safety"]

    @property
    def oem_only(self) -> bool:
        return self.safety or self.pay == "warranty"

    def to_dict(self) -> dict:
        d = {k: v for k, v in self.__dict__.items()}
        d.update(job_name=JOBS[self.job]["name"], minutes=self.minutes, remaining=self.remaining,
                 skill=self.skill, parts=self.parts, safety=self.safety, oem_only=self.oem_only)
        return d


@dataclass
class Dealership:
    ros: dict[str, RepairOrder]
    inventory: dict[str, dict[str, int]]          # store -> part -> qty on hand
    open_orders: list[dict]                       # purchase orders not yet fitted
    bookings: list[dict]                          # future appointments
    scenarios: list[dict]                         # the five demo disruptions
    pinned: dict[str, dict] = field(default_factory=dict)   # work already under way


# --------------------------------------------------------------------------
# Today's service drive
# --------------------------------------------------------------------------
# (id, customer, vehicle, year, mileage, job, arrival, promised, waiter, pay)
# Arrival/promised are minutes after 7:00 AM. Drop-offs arrive early and are
# promised late afternoon; waiters are promised arrival + job + buffer.
_TODAY = [
    ("RO-1043", "Sarah K.",  "Honda Civic",    2019,  61_000, "BRAKE_PADS", 30,  600, False, "customer"),
    ("RO-1031", "Daniel R.", "Ford F-150",     2018, 112_000, "BRAKE_PR",   0,   480, False, "customer"),
    ("RO-1032", "Olivia M.", "Toyota RAV4",    2021,  34_000, "OIL",        15,  75,  True,  "customer"),
    ("RO-1033", "Marcus J.", "Hyundai Tucson", 2020,  58_000, "AC_LEAK",    10,  540, False, "customer"),
    ("RO-1034", "Emily W.",  "Nissan Altima",  2017, 121_000, "CAT",        0,   600, False, "customer"),
    ("RO-1035", "Raj P.",    "Kia Sorento",    2022,  22_000, "TIRE_ROT",   30,  90,  True,  "customer"),
    ("RO-1036", "Hannah B.", "Chevy Malibu",   2016, 134_000, "ALTERNATOR", 20,  540, False, "customer"),
    ("RO-1037", "Luis G.",   "Subaru Outback", 2020,  47_000, "BATTERY",    60,  150, True,  "customer"),
    ("RO-1038", "Grace L.",  "Toyota Camry",   2023,  12_000, "AIRBAG",     45,  420, False, "warranty"),
    ("RO-1039", "Kevin T.",  "Jeep Cherokee",  2019,  88_000, "O2",         15,  480, False, "customer"),
    ("RO-1040", "Nina S.",   "Honda CR-V",     2021,  41_000, "OIL",        90,  150, True,  "customer"),
    ("RO-1041", "Owen D.",   "Mazda CX-5",     2018,  97_000, "COILS_PLUGS", 30, 540, False, "customer"),
    ("RO-1042", "Zara A.",   "Honda Civic",    2022,  18_000, "WIPERS",     100, 140, True,  "customer"),
    ("RO-1044", "Victor H.", "Ford F-150",     2017, 140_000, "MAF",        120, 480, False, "customer"),
    ("RO-1045", "Chloe N.",  "Toyota RAV4",    2020,  52_000, "AC_COMP",    0,   660, False, "customer"),
    ("RO-1046", "Sam O.",    "Nissan Altima",  2019,  77_000, "THERMO",     60,  540, False, "customer"),
    ("RO-1047", "Ava C.",    "Hyundai Tucson", 2018,  99_000, "DIAG",       60,  300, False, "customer"),
    ("RO-1048", "Leo F.",    "Subaru Outback", 2021,  30_000, "OIL",        150, 210, True,  "customer"),
    ("RO-1049", "Mia R.",    "Kia Sorento",    2019,  69_000, "CALIPER",    90,  540, False, "customer"),
    ("RO-1050", "Ethan B.",  "Toyota Camry",   2016, 152_000, "STARTER",    45,  540, False, "customer"),
    ("RO-1051", "Isla K.",   "Chevy Malibu",   2020,  44_000, "TIRE_ROT",   180, 240, True,  "customer"),
    ("RO-1053", "Noah P.",   "Honda CR-V",     2017, 118_000, "INJECTOR",   120, 600, False, "customer"),
    ("RO-1054", "Lily W.",   "Jeep Cherokee",  2021,  27_000, "BATTERY",    240, 300, True,  "customer"),
    ("RO-1055", "Jack M.",   "Honda Civic",    2018, 105_000, "EVAP",       180, 480, False, "customer"),
    ("RO-1056", "Ruby S.",   "Ford F-150",     2022,  15_000, "OIL",        300, 360, True,  "customer"),
    ("RO-1057", "Henry Z.",  "Mazda CX-5",     2020,  63_000, "AC_RELAY",   240, 420, False, "customer"),
    ("RO-1058", "Ella T.",   "Toyota RAV4",    2019,  81_000, "BRAKE_PADS", 270, 600, False, "customer"),
    ("RO-1059", "Finn A.",   "Nissan Altima",  2021,  39_000, "DIAG",       300, 480, False, "customer"),
]
# Walk-ins without appointments: flexible work that can backfill an idle bay.
_WALK_INS = [("WI-1061", "Omar T.", "OIL", 120), ("WI-1062", "Bea L.", "TIRE_ROT", 130),
             ("WI-1063", "Ken W.", "BATTERY", 150), ("WI-1064", "Dina P.", "WIPERS", 160),
             ("WI-1065", "Yusuf A.", "OIL", 200)]


def build_demo_day(seed: int = 42) -> Dealership:
    rng = random.Random(seed)
    ros: dict[str, RepairOrder] = {}
    for i, (rid, cust, veh, yr, mi, job, arr, prom, waiter, pay) in enumerate(_TODAY):
        # Drop-off ROs carry other approved work too: inspection and add-on
        # services (industry benchmark: ~2.5 hours sold per RO).
        extra = 0 if waiter else rng.choice([45, 60, 90, 90, 120, 150])
        ros[rid] = RepairOrder(rid, cust, veh, yr, mi, job, arr, prom, waiter, pay,
                               extra_minutes=extra, needs_loaner=not waiter, phone=f"+1-555-01{i:02d}")
    ros["RO-1043"].diagnosed_from = "brake_noise"
    ros["RO-1043"].extra_minutes = 0
    for wid, cust, job, arr in _WALK_INS:
        ros[wid] = RepairOrder(wid, f"Walk-in: {cust}", rng.choice(MAKES), 2020, 40_000, job, arr,
                               arr + JOBS[job]["minutes"] + 120, waiter=True, walk_in=True, needs_loaner=False)

    # Stock on hand. Demo-relevant gaps are deliberate; everything else is stocked.
    inventory = {s["id"]: {p: 0 for p in _all_part_numbers()} for s in STORES}
    for p in _all_part_numbers():
        inventory["MAIN"][p] = 6
        inventory["STORE_B"][p] = 3
        inventory["STORE_C"][p] = 2
    gaps = {
        # Scenario 1: only 2 front-pad sets on the shelf, already reserved for Daniel
        # (7:00 AM) and Ella (11:30 AM). Sarah's diagnosis at 9:05 finds none free.
        "BP-220": {"MAIN": 2, "STORE_B": 2, "STORE_C": 1}, "BP-220S": {"MAIN": 0, "STORE_B": 0, "STORE_C": 1},
        # Scenario 2: O2 sensor delivered this morning was the wrong part number
        "OS-710": {"MAIN": 0, "STORE_B": 0, "STORE_C": 1}, "OS-710B": {"MAIN": 0, "STORE_B": 1, "STORE_C": 0},
        # Scenario 3: thermostat never ordered, none on the shelf
        "TS-760": {"MAIN": 0, "STORE_B": 1, "STORE_C": 0},
        # Scenario 4: recall airbag module is on OEM backorder everywhere
        "AB-900": {"MAIN": 0, "STORE_B": 0, "STORE_C": 0},
        # Big parts already on order for today's jobs
        "CC-700": {"MAIN": 0, "STORE_B": 0, "STORE_C": 1}, "AC-410": {"MAIN": 0, "STORE_B": 0, "STORE_C": 0},
    }
    for part, qty in gaps.items():
        for store, q in qty.items():
            inventory[store][part] = q

    open_orders = [
        {"po": "PO-5501", "ro": "RO-1039", "part": "OS-710", "supplier": "QS", "status": "received_wrong",
         "received_part": "OS-711", "eta": 0, "note": "Delivered 8:30 AM: wrong part number for this VIN"},
        {"po": "PO-5502", "ro": "RO-1038", "part": "AB-900", "supplier": "OEM", "status": "backordered",
         "eta": 21 * 1440 + 60, "note": "OEM national backorder, ~3 weeks"},
        {"po": "PO-5503", "ro": "RO-1034", "part": "CC-700", "supplier": "OEM", "status": "in_transit",
         "eta": 210, "note": "Morning OEM delivery"},
        {"po": "PO-5504", "ro": "RO-1045", "part": "AC-410", "supplier": "APD", "status": "in_transit",
         "eta": 300, "note": "Aftermarket courier"},
        # RO-1046 (thermostat) deliberately has NO purchase order: the silent stall.
    ]
    pinned = {"RO-1043": {"bay": "B3", "tech": "T3", "start": 125}}   # diagnosed 9:05, repair starts now
    return Dealership(ros=ros, inventory=inventory, open_orders=open_orders,
                      bookings=build_bookings(), scenarios=SCENARIOS, pinned=pinned)


def _all_part_numbers() -> list[str]:
    nums = set(PARTS)
    for p in PARTS.values():
        nums.update(p["alternates"])
    nums.add("OS-711")
    return sorted(nums)


# --------------------------------------------------------------------------
# The five disruptions, each based on a real customer complaint pattern
# --------------------------------------------------------------------------
SCENARIOS = [
    {"id": "OUT_OF_STOCK", "ro": "RO-1043", "title": "Part out of stock after diagnosis",
     "story": "Sarah's Civic was diagnosed at 9:05 AM with worn front pads. None on the shelf.",
     "real_world": "Customers report waiting hours, then being told to reschedule because parts weren't in."},
    {"id": "WRONG_PART", "ro": "RO-1039", "title": "Wrong part delivered",
     "story": "The O2 sensor for Kevin's Cherokee arrived, but it's the wrong part number for his VIN.",
     "real_world": "Reviews describe repeated wrong-part orders and look-alike parts slipping through."},
    {"id": "SILENT_STALL", "ro": "RO-1046", "title": "Part never ordered",
     "story": "Sam's thermostat job is planned for this afternoon, but no part is on the shelf or on order.",
     "real_world": "Reviews describe cars sitting for weeks because nobody actually ordered the part."},
    {"id": "SAFETY_BACKORDER", "ro": "RO-1038", "title": "Safety recall part backordered",
     "story": "Grace's airbag recall part is on a 3-week OEM backorder. The car can't safely leave.",
     "real_world": "Shops can't release cars with open safety repairs; owners pay for rentals meanwhile."},
    {"id": "RISKY_BOOKING", "ro": None, "title": "Risky bookings this week",
     "story": "Upcoming appointments whose parts may not arrive in time.",
     "real_world": "Customers book weeks ahead, arrive, and learn the parts never came."},
]


# --------------------------------------------------------------------------
# Upcoming bookings (for parts-aware booking)
# --------------------------------------------------------------------------
def build_bookings() -> list[dict]:
    # kind "known": parts known at booking | kind "diagnosis": symptom only
    specs = [
        ("BK-2001", "Tue", 1, "known",     "BRAKE_PADS", None,           "Honda Accord",  2018,  92_000, "OEM"),
        ("BK-2002", "Tue", 1, "known",     "OIL",        None,           "Kia Soul",      2021,  28_000, "APD"),
        ("BK-2003", "Wed", 2, "diagnosis", None,         "check_engine", "Toyota Camry",  2015, 142_000, "OEM"),
        ("BK-2004", "Wed", 2, "diagnosis", None,         "ac_warm",      "Hyundai Elantra", 2019, 66_000, "QS"),
        ("BK-2005", "Thu", 3, "diagnosis", None,         "brake_noise",  "Honda Civic",   2020,  48_000, "OEM"),
        ("BK-2006", "Thu", 3, "known",     "AC_COMP",    None,           "Ford Escape",   2017, 118_000, "OEM"),
        ("BK-2007", "Fri", 4, "diagnosis", None,         "no_start",     "Ford Fusion",   2016, 128_000, "QS"),
        ("BK-2008", "Fri", 4, "known",     "BATTERY",    None,           "Subaru Forester", 2019, 71_000, "APD"),
    ]
    rng = random.Random(11)
    names = ["Priya N.", "Tom B.", "Alex R.", "Maya S.", "Jon D.", "Ana L.", "Carl W.", "Fatima K."]
    out = []
    for (bid, day, ahead, kind, job, symptom, veh, yr, mi, sup), name in zip(specs, names):
        out.append({"id": bid, "customer": name, "vehicle": veh, "year": yr, "mileage": mi,
                    "day_label": f"{day} 8:00 AM", "days_ahead": ahead, "kind": kind,
                    "job": job, "symptom": symptom, "supplier": sup, "secured": False,
                    "phone": f"+1-555-02{rng.randint(10, 99)}"})
    return out


# --------------------------------------------------------------------------
# History the models learn from
# --------------------------------------------------------------------------
def sample_delivery_days(rng, supplier: dict, cat: str, dow: int, qty: int) -> tuple[float, bool]:
    """The TRUE delivery time of one order. The history the ML model learns from and
    the simulation both draw from this one rule, so they describe the same world."""
    promised = quoted_days(supplier, cat)
    slip = supplier["true_ratio"] * (1 + 0.12 * (dow == 4) + 0.03 * (qty - 1))   # Fridays + big orders slip
    actual = max(0.5, rng.normal(promised * slip, supplier["noise"] * promised))
    backordered = rng.random() < supplier["backorder_rate"] * (3 if cat == "safety" else 1)
    if backordered:
        actual += rng.uniform(7, 28)                    # long-tail backorders (weeks)
    return round(actual, 2), bool(backordered)


def supplier_history(n: int = 3000, seed: int = 7) -> pd.DataFrame:
    """Past purchase orders: what each supplier promised vs. what happened."""
    rng = np.random.default_rng(seed)
    cats = sorted({part_category(p) for p in PARTS})
    rows = []
    for _ in range(n):
        s = SUPPLIERS[rng.integers(len(SUPPLIERS))]
        cat = cats[rng.integers(len(cats))]
        if s["kind"] == "AFTERMARKET" and cat == "safety":
            continue                                    # no aftermarket airbags
        dow, qty = int(rng.integers(0, 5)), int(rng.integers(1, 5))
        promised = quoted_days(s, cat)
        actual, backordered = sample_delivery_days(rng, s, cat, dow, qty)
        rows.append({"supplier": s["id"], "category": cat, "dow": dow, "qty": qty,
                     "promised_days": promised, "actual_days": actual, "backordered": backordered})
    return pd.DataFrame(rows)


def cause_probabilities(symptom: str, mileage: int) -> dict[str, float]:
    """Ground-truth cause mix for a symptom (used ONLY to generate history)."""
    causes = dict(SYMPTOMS[symptom]["causes"])
    if mileage > 100_000:
        causes = {j: p * HIGH_MILEAGE_SHIFT.get(j, 1.0) for j, p in causes.items()}
    total = sum(causes.values())
    return {j: p / total for j, p in causes.items()}


def repair_history(n: int = 6000, seed: int = 5) -> pd.DataFrame:
    """Past diagnosis ROs: reported symptom + vehicle -> what was actually fixed."""
    rng = np.random.default_rng(seed)
    symptoms = list(SYMPTOMS)
    rows = []
    for _ in range(n):
        sym = symptoms[rng.integers(len(symptoms))]
        make = MAKES[rng.integers(len(MAKES))]
        age = int(rng.integers(1, 15))
        mileage = int(max(3_000, rng.normal(age * 12_000, 15_000)))
        probs = cause_probabilities(sym, mileage)
        job = rng.choice(list(probs), p=list(probs.values()))
        rows.append({"symptom": sym, "make": make, "age": age, "mileage": mileage,
                     "mileage_band": _band(mileage), "job": job})
    return pd.DataFrame(rows)


def _band(mileage: int) -> str:
    return "<50k" if mileage < 50_000 else "50-100k" if mileage <= 100_000 else ">100k"
