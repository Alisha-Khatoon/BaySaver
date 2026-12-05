"""The simulation is a fair test: same disruptions and same truth in every arm.

Run from the backend folder:  python -m pytest tests -q
"""
from app.sim import simulator as S


def test_one_day_is_fair_and_repeatable():
    a = S.make_scenario(1000)
    b = S.make_scenario(1000)
    assert [s["ro"] for s in a["stalls"]] == [s["ro"] for s in b["stalls"]]       # same seed, same day
    assert a["stalls"][0]["truth"] == b["stalls"][0]["truth"]
    r = S.run(days=1, verbose=False)
    assert r["today"]["stalls"] == r["baysaver"]["stalls"] == r["baysaver_with_7am_check"]["stalls"]


def test_rush_cannot_beat_a_stock_out():
    assert S._rush_arrival(1.5) == S._arrival_minute(1.0)                          # in stock: next morning
    assert S._rush_arrival(12.0) == S._arrival_minute(12.0)                        # backordered: no miracle
