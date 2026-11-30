"""The prediction models: honest, consistent, and acted on sensibly.

Run from the backend folder:  python -m pytest tests -q
"""
import numpy as np
import pytest

from app.data.generator import build_demo_day
from app.engine.jobs import allocate
from app.ml import get_models
from app.ml.eta import EtaModel
from app.ml.likely_parts import action_for
from app.ml.readiness import check_bookings

ETA, LIKELY = get_models()
DAY = build_demo_day()


# --- Honest ETA ---------------------------------------------------------------
def test_p80_is_honest_on_unseen_orders():
    r = ETA.report
    assert 0.75 <= r["p80_coverage_trees"] <= 0.85        # promise "4 in 5" and actually deliver 4 in 5
    assert r["quote_kept"] < 0.3                          # supplier quotes alone are badly optimistic


def test_trees_beat_or_match_the_lookup_baseline():
    assert ETA.report["trees_pinball"] <= ETA.report["lookup_pinball"]


def test_fridays_run_later():
    assert ETA.honest_days("OEM", "BP-220", dow=4) > ETA.honest_days("OEM", "BP-220", dow=0)


def test_quantiles_never_cross_and_chance_grows_with_time():
    q = list(ETA.quantiles("APD", "CC-700").values())
    assert q == sorted(q)
    chances = [ETA.prob_within("APD", "CC-700", d) for d in (0.5, 1, 2, 3, 5, 10)]
    assert chances == sorted(chances) and chances[-1] <= 0.95


def test_training_is_repeatable():
    again = EtaModel().fit()
    assert again.honest_days("QS", "OS-710") == ETA.honest_days("QS", "OS-710")


# --- Likely parts ----------------------------------------------------------------
def test_probabilities_sum_to_one():
    for s in ("brake_noise", "check_engine", "ac_warm", "no_start"):
        assert sum(x["probability"] for x in LIKELY.predict(s, 60_000)) == pytest.approx(1, abs=0.01)


def test_brake_noise_reserves_pads_but_check_engine_waits_for_diagnosis():
    assert LIKELY.predict("brake_noise", 48_000)[0]["action"] == "reserve"
    assert all(x["action"] == "none" for x in LIKELY.predict("check_engine", 142_000))


def test_high_mileage_shifts_odds_towards_bigger_repairs():
    cat = lambda mi: next(x["probability"] for x in LIKELY.predict("check_engine", mi) if x["job"] == "CAT")
    assert cat(142_000) > cat(30_000)


def test_model_recovers_the_true_odds():
    assert LIKELY.report["mean_abs_error_vs_truth"] < 0.03


def test_actions_weigh_confidence_against_cost():
    assert action_for(0.8, 90) == "reserve"
    assert action_for(0.8, 1190) == "soft_hold"           # likely, but too expensive to be wrong
    assert action_for(0.5, 90) == "soft_hold"
    assert action_for(0.2, 90) == "none"


# --- Risky bookings ------------------------------------------------------------
@pytest.fixture(scope="module")
def checks():
    _, _, reserved = allocate(DAY)
    return {c["booking"]: c for c in check_bookings(DAY.bookings, ETA, LIKELY, DAY.inventory, reserved,
                                                     committed=[("STORE_B", "BP-220")])}


def test_one_spare_part_is_never_promised_twice(checks):
    a = checks["BK-2001"]["candidates"][0]["parts_ready"][0]["source"]
    b = checks["BK-2005"]["candidates"][0]["parts_ready"][0]["source"]
    assert {a, b} == {"STORE_B", "STORE_C"}               # Store B had only one left after Sarah's backfill


def test_compressor_booking_is_flagged_with_a_fix(checks):
    c = checks["BK-2006"]
    assert c["at_risk"] and any("Switch AC-410 to QS" in a for a in c["actions"])


def test_safety_part_is_never_sourced_aftermarket():
    bk = {"id": "X", "customer": "T", "vehicle": "Honda Civic", "year": 2020, "mileage": 40_000,
          "day_label": "Tue", "days_ahead": 1, "kind": "known", "job": "BRAKE_PADS", "symptom": None,
          "supplier": "QS"}
    empty = {st: {} for st in DAY.inventory}
    c = check_bookings([bk], ETA, LIKELY, empty, {})[0]
    assert c["candidates"][0]["parts_ready"][0]["supplier"] == "OEM"
