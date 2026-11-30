"""Likely parts: a customer books "brake noise" — which repair (and part) will it be?

Model: counting with smoothing (a Bayesian frequency model). From past
diagnosis repair orders we count what was actually fixed for each symptom,
split by mileage band (older cars need bigger repairs). Small groups are pulled
towards the symptom-wide average so a handful of cases can't swing the odds:

    P(job | symptom, band) = (count in band + K * P(job | symptom)) / (band total + K)

K = how many "pretend" cases the symptom-wide average is worth. It's simple,
fast, explainable to a service manager, and it improves as history grows.

We also test a finer split (adding the car make). It only stays if it
predicts held-out cases better; otherwise the simpler model wins.

Honest note on the mileage split: the overall score (log loss) barely moves,
because single repairs are random. But on cars over 100k miles the band
model's odds are about twice as close to the true odds (we can check this on
synthetic data, where the truth is known). Mileage is a documented driver of
bigger repairs (CarMD), so the band stays; make shows no gain, so it goes.
"""
from __future__ import annotations

from collections import Counter, defaultdict

import numpy as np
import pandas as pd

from ..config import (LIKELY_PARTS_CHEAP_PART_USD, LIKELY_PARTS_HOLD_CONFIDENCE,
                      LIKELY_PARTS_ORDER_CONFIDENCE)
from ..data.catalog import JOBS, PARTS
from ..data.generator import _band, cause_probabilities, repair_history

K = 20


class LikelyParts:
    def __init__(self, seed: int = 5):
        self.seed = seed
        self.report = {}

    def fit(self, history: pd.DataFrame | None = None) -> "LikelyParts":
        df = repair_history() if history is None else history
        test = np.random.default_rng(self.seed).random(len(df)) < 0.25
        self._train(df[~test])
        self.report = self._grade(df[test])
        self.use_make = self.report["logloss_band_make"] < self.report["logloss_band"]
        self._train(df)                                     # final model uses all history
        return self

    def _train(self, df: pd.DataFrame) -> None:
        self.sym = defaultdict(Counter)
        self.band = defaultdict(Counter)
        self.make = defaultdict(Counter)
        for s, b, m, j in zip(df["symptom"], df["mileage_band"], df["make"], df["job"].astype(str)):
            self.sym[s][j] += 1
            self.band[(s, b)][j] += 1
            self.make[(s, b, m)][j] += 1

    @staticmethod
    def _smooth(counts: Counter, prior: dict) -> dict:
        n = sum(counts.values())
        return {j: (counts.get(j, 0) + K * p) / (n + K) for j, p in prior.items()}

    def _dist(self, symptom: str, band: str, make: str | None = None, use_make: bool | None = None) -> dict:
        tot = sum(self.sym[symptom].values())
        base = {j: c / tot for j, c in self.sym[symptom].items()}
        d = self._smooth(self.band[(symptom, band)], base)
        if (self.use_make if use_make is None else use_make) and make:
            d = self._smooth(self.make[(symptom, band, make)], d)
        return d

    def _grade(self, test: pd.DataFrame) -> dict:
        def logloss(fn):
            return float(np.mean([-np.log(max(fn(r).get(r.job, 1e-6), 1e-6)) for r in test.itertuples()]))
        sym_only = lambda r: {j: c / sum(self.sym[r.symptom].values()) for j, c in self.sym[r.symptom].items()}
        band = lambda r: self._dist(r.symptom, r.mileage_band, use_make=False)
        make = lambda r: self._dist(r.symptom, r.mileage_band, r.make, use_make=True)
        old = test[test["mileage_band"] == ">100k"]                 # where mileage should matter
        old_sym = float(np.mean([-np.log(max(sym_only(r).get(r.job, 1e-6), 1e-6)) for r in old.itertuples()]))
        old_band = float(np.mean([-np.log(max(band(r).get(r.job, 1e-6), 1e-6)) for r in old.itertuples()]))
        truth_err = lambda fn, rows: float(np.mean([abs(fn(r).get(j, 0) - p) for r in rows.head(300).itertuples()
                                                    for j, p in cause_probabilities(r.symptom, r.mileage).items()]))
        top1 = np.mean([max(band(r), key=band(r).get) == r.job for r in test.itertuples()])
        # On synthetic data we know the true odds, so we can check we recovered them.
        err = np.mean([abs(band(r).get(j, 0) - p) for r in test.head(300).itertuples()
                       for j, p in cause_probabilities(r.symptom, r.mileage).items()])
        return {"test_cases": int(len(test)), "logloss_symptom_only": round(logloss(sym_only), 4),
                "logloss_band": round(logloss(band), 4), "logloss_band_make": round(logloss(make), 4),
                "logloss_over100k_symptom_only": round(old_sym, 4), "logloss_over100k_band": round(old_band, 4),
                "truth_error_over100k_symptom_only": round(truth_err(sym_only, old), 4),
                "truth_error_over100k_band": round(truth_err(band, old), 4),
                "top1_accuracy": round(float(top1), 3), "mean_abs_error_vs_truth": round(float(err), 3)}

    # --- what the rest of the system calls ------------------------------------
    def predict(self, symptom: str, mileage: int, make: str | None = None) -> list[dict]:
        """Ranked repairs with probability, the parts they need, and what to do now."""
        d = self._dist(symptom, _band(mileage), make)
        out = []
        for job, p in sorted(d.items(), key=lambda x: -x[1]):
            parts = JOBS[job]["parts"]
            cost = sum(PARTS[pt]["price"] for pt in parts)
            out.append({"job": job, "name": JOBS[job]["name"], "probability": round(p, 3), "parts": parts,
                        "parts_cost": cost, "action": action_for(p, cost)})
        return out


def action_for(p: float, parts_cost: float) -> str:
    """Act on a prediction by how sure we are AND how much being wrong costs."""
    if p >= LIKELY_PARTS_ORDER_CONFIDENCE and parts_cost <= LIKELY_PARTS_CHEAP_PART_USD:
        return "reserve"          # likely and cheap: reserve from stock or order now
    if p >= LIKELY_PARTS_HOLD_CONFIDENCE:
        return "soft_hold"        # likely but uncertain or expensive: check stock, hold, don't buy
    return "none"                 # unlikely: wait for the diagnosis
