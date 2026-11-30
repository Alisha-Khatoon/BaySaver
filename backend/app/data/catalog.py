"""Static reference data: jobs, parts, symptoms, staff, stores, suppliers.

This is the "world" BaySaver operates in. Durations, prices and symptom causes
are grounded in industry sources; anything invented is marked ASSUMPTION.
"""

# --- Job catalog (op codes) ------------------------------------------------
# minutes: billed labour time | skill: who can do it | parts: needed part numbers
# safety: car must not leave unrepaired | known_parts: parts knowable at booking
JOBS = {
    # Maintenance (express-lane eligible when short)
    "OIL":        {"name": "Oil & filter change",       "minutes": 30,  "skill": "maintenance", "parts": ["OF-100"], "safety": False, "revenue": 89},
    "TIRE_ROT":   {"name": "Tire rotation",             "minutes": 30,  "skill": "maintenance", "parts": [],         "safety": False, "revenue": 49},
    "WIPERS":     {"name": "Wiper blade replacement",   "minutes": 15,  "skill": "maintenance", "parts": ["WB-020"], "safety": False, "revenue": 59},
    "BATTERY":    {"name": "Battery replacement",       "minutes": 45,  "skill": "electrical",  "parts": ["BT-310"], "safety": False, "revenue": 239},
    # Brakes (safety-critical). Pads-only ~0.8-1.5 h per axle.
    "BRAKE_PADS": {"name": "Front brake pads",          "minutes": 75,  "skill": "brakes",      "parts": ["BP-220"], "safety": True,  "revenue": 360},
    "BRAKE_PR":   {"name": "Front pads + rotors",       "minutes": 120, "skill": "brakes",      "parts": ["BP-220", "BR-240"], "safety": True, "revenue": 640},
    "CALIPER":    {"name": "Brake caliper replacement", "minutes": 90,  "skill": "brakes",      "parts": ["BC-260"], "safety": True,  "revenue": 520},
    # Check-engine repairs (CarMD 2026 top-10 causes)
    "CAT":        {"name": "Catalytic converter",       "minutes": 150, "skill": "engine",      "parts": ["CC-700"], "safety": False, "revenue": 1511},
    "O2":         {"name": "Oxygen sensor",             "minutes": 60,  "skill": "engine",      "parts": ["OS-710"], "safety": False, "revenue": 287},
    "COILS_PLUGS":{"name": "Ignition coils + plugs",    "minutes": 90,  "skill": "engine",      "parts": ["IC-720", "SP-610"], "safety": False, "revenue": 480},
    "MAF":        {"name": "Mass air flow sensor",      "minutes": 45,  "skill": "engine",      "parts": ["MF-730"], "safety": False, "revenue": 346},
    "COIL":       {"name": "Ignition coil",             "minutes": 45,  "skill": "engine",      "parts": ["IC-720"], "safety": False, "revenue": 256},
    "EVAP":       {"name": "EVAP purge valve",          "minutes": 45,  "skill": "engine",      "parts": ["EV-740"], "safety": False, "revenue": 172},
    "INJECTOR":   {"name": "Fuel injector",             "minutes": 120, "skill": "engine",      "parts": ["FI-750"], "safety": False, "revenue": 572},
    "THERMO":     {"name": "Thermostat",                "minutes": 90,  "skill": "engine",      "parts": ["TS-760"], "safety": False, "revenue": 324},
    # A/C
    "AC_LEAK":    {"name": "A/C leak repair + recharge","minutes": 90,  "skill": "ac",          "parts": ["AL-400"], "safety": False, "revenue": 340},
    "AC_COMP":    {"name": "A/C compressor",            "minutes": 180, "skill": "ac",          "parts": ["AC-410"], "safety": False, "revenue": 1290},
    "AC_RELAY":   {"name": "A/C compressor relay",      "minutes": 30,  "skill": "electrical",  "parts": ["AR-420"], "safety": False, "revenue": 145},
    "AC_FAN":     {"name": "Condenser fan",             "minutes": 90,  "skill": "ac",          "parts": ["CF-430"], "safety": False, "revenue": 480},
    # No-start
    "STARTER":    {"name": "Starter motor",             "minutes": 90,  "skill": "electrical",  "parts": ["ST-320"], "safety": False, "revenue": 560},
    "ALTERNATOR": {"name": "Alternator",                "minutes": 120, "skill": "electrical",  "parts": ["AT-330"], "safety": False, "revenue": 720},
    # Recall / safety (OEM-only; long backorders are common)
    "AIRBAG":     {"name": "Airbag module (recall)",    "minutes": 90,  "skill": "electrical",  "parts": ["AB-900"], "safety": True,  "revenue": 0},
    # Diagnosis: parts unknown until a technician inspects
    "DIAG":       {"name": "Diagnosis",                 "minutes": 45,  "skill": "diagnostic",  "parts": [],         "safety": False, "revenue": 180},
}

# --- Parts ------------------------------------------------------------------
# price: OEM price | aftermarket: price, or None if no aftermarket exists
# alternates: OEM-approved superseded part numbers that also fit
PARTS = {
    "OF-100": {"name": "Oil filter",               "price": 14,   "aftermarket": 9,    "alternates": []},
    "WB-020": {"name": "Wiper blades",             "price": 38,   "aftermarket": 24,   "alternates": []},
    "BT-310": {"name": "12V battery",              "price": 189,  "aftermarket": 155,  "alternates": []},
    "BP-220": {"name": "Front brake pads",         "price": 89,   "aftermarket": 58,   "alternates": ["BP-220S"]},
    "BR-240": {"name": "Front brake rotors",       "price": 150,  "aftermarket": 96,   "alternates": []},
    "BC-260": {"name": "Brake caliper",            "price": 210,  "aftermarket": 140,  "alternates": []},
    "CC-700": {"name": "Catalytic converter",      "price": 1190, "aftermarket": 690,  "alternates": []},
    "OS-710": {"name": "Oxygen sensor",            "price": 168,  "aftermarket": 92,   "alternates": ["OS-710B"]},
    "IC-720": {"name": "Ignition coil",            "price": 132,  "aftermarket": 74,   "alternates": []},
    "SP-610": {"name": "Spark plug set",           "price": 64,   "aftermarket": 38,   "alternates": ["SP-610N"]},
    "MF-730": {"name": "Mass air flow sensor",     "price": 246,  "aftermarket": 129,  "alternates": []},
    "EV-740": {"name": "EVAP purge valve",         "price": 88,   "aftermarket": 49,   "alternates": []},
    "FI-750": {"name": "Fuel injector",            "price": 310,  "aftermarket": 185,  "alternates": []},
    "TS-760": {"name": "Thermostat",               "price": 96,   "aftermarket": 52,   "alternates": []},
    "AL-400": {"name": "A/C seal kit + refrigerant", "price": 120, "aftermarket": 70,   "alternates": []},
    "AC-410": {"name": "A/C compressor",           "price": 820,  "aftermarket": 540,  "alternates": []},
    "AR-420": {"name": "A/C compressor relay",     "price": 42,   "aftermarket": 21,   "alternates": []},
    "CF-430": {"name": "Condenser fan assembly",   "price": 260,  "aftermarket": 160,  "alternates": []},
    "ST-320": {"name": "Starter motor",            "price": 340,  "aftermarket": 210,  "alternates": []},
    "AT-330": {"name": "Alternator",               "price": 460,  "aftermarket": 290,  "alternates": []},
    "AB-900": {"name": "Driver airbag module",     "price": 0,    "aftermarket": None, "alternates": []},
}

# Part category (used by the delivery-time model): prefix of the part number.
_CATEGORY = {"OF": "filters", "WB": "maintenance", "BT": "electrical", "BP": "brakes", "BR": "brakes",
             "BC": "brakes", "CC": "exhaust", "OS": "engine", "IC": "ignition", "SP": "ignition",
             "MF": "engine", "EV": "engine", "FI": "fuel", "TS": "cooling", "AL": "ac", "AC": "ac",
             "AR": "electrical", "CF": "ac", "ST": "electrical", "AT": "electrical", "AB": "safety"}


def part_category(part_no: str) -> str:
    return _CATEGORY[part_no[:2]]


CATEGORIES = sorted(set(_CATEGORY.values()))


def quoted_days(supplier: dict, category: str) -> int:
    """What a supplier quotes: its usual promise, +1 day for bulky or special parts."""
    return supplier["promise_days"] + (1 if category in ("ac", "exhaust", "safety") else 0)

# --- Symptom -> likely repair ----------------------------------------------
# Used to generate past repair history (training data for the likely-parts
# model). Orderings follow sources; exact weights are ASSUMPTIONS:
#  - brake noise: worn pads dominate, rotors next, sticking caliper least
#  - check engine: CarMD 2026 top-10 ranking, weights decay with rank
#  - A/C warm: refrigerant leak most common, then compressor/electrical/fan
#  - no start: battery first, then starter, alternator
SYMPTOMS = {
    "brake_noise":  {"label": "Brake noise / squeal",
                     "causes": {"BRAKE_PADS": 0.70, "BRAKE_PR": 0.22, "CALIPER": 0.08}},
    "check_engine": {"label": "Check-engine light on",
                     "causes": {"CAT": 0.22, "O2": 0.18, "COILS_PLUGS": 0.15, "MAF": 0.12,
                                "COIL": 0.10, "EVAP": 0.09, "INJECTOR": 0.08, "THERMO": 0.06}},
    "ac_warm":      {"label": "A/C blowing warm",
                     "causes": {"AC_LEAK": 0.55, "AC_COMP": 0.20, "AC_RELAY": 0.15, "AC_FAN": 0.10}},
    "no_start":     {"label": "Car won't start",
                     "causes": {"BATTERY": 0.60, "STARTER": 0.25, "ALTERNATOR": 0.15}},
}
# Older / high-mileage cars shift odds towards bigger repairs (CarMD: aging
# vehicles drive costlier repairs). ASSUMPTION multipliers when mileage > 100k.
HIGH_MILEAGE_SHIFT = {"CAT": 1.6, "O2": 1.3, "BRAKE_PR": 1.5, "AC_COMP": 1.4, "ALTERNATOR": 1.3}

# --- People and places -----------------------------------------------------
# Technicians work 8.5-hour shifts (incl. a 30-min lunch), staggered to cover 7 AM-6 PM.
SHIFTS = {"EARLY": (0, 510), "MID": (60, 570), "LATE": (150, 660)}   # minutes after 7:00 AM
TECHS = [
    {"id": "T1",  "name": "Maria",  "skills": ["brakes", "maintenance"], "shift": SHIFTS["EARLY"]},
    {"id": "T2",  "name": "James",  "skills": ["engine", "electrical", "diagnostic"], "shift": SHIFTS["EARLY"]},
    {"id": "T3",  "name": "Priya",  "skills": ["brakes", "ac", "maintenance", "diagnostic"], "shift": SHIFTS["EARLY"]},
    {"id": "T4",  "name": "Diego",  "skills": ["engine", "diagnostic"], "shift": SHIFTS["EARLY"]},
    {"id": "T5",  "name": "Chen",   "skills": ["maintenance", "electrical"], "shift": SHIFTS["MID"]},
    {"id": "T6",  "name": "Aisha",  "skills": ["ac", "electrical", "diagnostic"], "shift": SHIFTS["MID"]},
    {"id": "T7",  "name": "Tom",    "skills": ["brakes", "maintenance"], "shift": SHIFTS["MID"]},
    {"id": "T8",  "name": "Lena",   "skills": ["maintenance", "engine"], "shift": SHIFTS["MID"]},
    {"id": "T9",  "name": "Marcus", "skills": ["engine", "brakes", "diagnostic"], "shift": SHIFTS["LATE"]},
    {"id": "T10", "name": "Sofia",  "skills": ["maintenance"], "shift": SHIFTS["LATE"]},
    {"id": "T11", "name": "Ravi",   "skills": ["electrical", "ac"], "shift": SHIFTS["LATE"]},
    {"id": "T12", "name": "Grace",  "skills": ["maintenance", "brakes"], "shift": SHIFTS["LATE"]},
]
# Lunch: 30 min each, staggered in pairs so every skill stays covered all day.
LUNCH_MINUTES = 30
_LUNCH_START = {"T1": 270, "T3": 270, "T2": 300, "T4": 300,      # 11:30 / 12:00
                "T5": 330, "T7": 330, "T6": 360, "T8": 360,      # 12:30 / 1:00
                "T9": 390, "T11": 390, "T10": 420, "T12": 420}   # 1:30 / 2:00
for _t in TECHS:
    _t["lunch"] = (_LUNCH_START[_t["id"]], _LUNCH_START[_t["id"]] + LUNCH_MINUTES)

BAYS = [{"id": f"B{i}", "type": "lift"} for i in range(1, 9)] + \
       [{"id": f"B{i}", "type": "express"} for i in (9, 10)]

STORES = [
    {"id": "MAIN",    "name": "This store",          "km": 0},
    {"id": "STORE_B", "name": "Store B (Eastside)",  "km": 18},
    {"id": "STORE_C", "name": "Store C (Airport)",   "km": 42},
]

# promise_days: what the supplier quotes | true_ratio: how late they really
# run on average | noise: spread | backorder_rate: chance of a long delay.
# Industry data: OEM deliveries average ~9 days in collision, aftermarket ~3;
# for mechanical stock orders OEM is faster but slips. Ratios are ASSUMPTIONS.
SUPPLIERS = [
    {"id": "OEM",  "name": "OEM Parts Center",      "kind": "OEM",         "promise_days": 2, "true_ratio": 1.45, "noise": 0.35, "backorder_rate": 0.08},
    {"id": "QS",   "name": "QuickSupply",           "kind": "AFTERMARKET", "promise_days": 1, "true_ratio": 1.30, "noise": 0.30, "backorder_rate": 0.02},
    {"id": "APD",  "name": "AutoParts Direct",      "kind": "AFTERMARKET", "promise_days": 3, "true_ratio": 1.05, "noise": 0.15, "backorder_rate": 0.01},
]

MAKES = ["Honda Civic", "Toyota RAV4", "Ford F-150", "Hyundai Tucson", "Nissan Altima", "Kia Sorento",
         "Chevy Malibu", "Subaru Outback", "Toyota Camry", "Jeep Cherokee", "Honda CR-V", "Mazda CX-5"]
