"""Honest delivery ETA: how long will this part REALLY take to arrive?

Suppliers quote a number of days; history shows they often run late (and on
Fridays and big orders, later still). We learn the real delivery-time
distribution from past purchase orders.

Model: gradient-boosted trees (XGBoost) with QUANTILE loss. Instead of one
"average" guess it predicts several points of the distribution at once:
  P50 = typical case, P80 = "4 out of 5 orders arrive by then" (our honest ETA),
  plus P10..P95 so we can answer "chance it arrives within N days?".
Why P80 and not the average: promising the average means breaking ~half of
your promises. P80 is the number a careful advisor would give.

Baseline we must beat: the same quantiles computed per supplier x category
straight from history (a simple lookup table). If the trees aren't better,
we say so and the lookup is used instead.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import xgboost as xgb

from ..config import ETA_QUANTILE
from ..data.catalog import CATEGORIES, SUPPLIERS, part_category, quoted_days
from ..data.generator import supplier_history

QUANTILES = np.array([0.1, 0.25, 0.5, 0.65, 0.8, 0.9, 0.95])
SUPPLIER_IDS = [s["id"] for s in SUPPLIERS]


def _features(df: pd.DataFrame) -> pd.DataFrame:
    """Numbers the trees can split on. One-hot for supplier and category."""
    X = pd.DataFrame({"dow": df["dow"], "qty": df["qty"], "promised_days": df["promised_days"],
                      "friday": (df["dow"] == 4).astype(int)})
    for s in SUPPLIER_IDS:
        X[f"sup_{s}"] = (df["supplier"] == s).astype(int)
    for c in CATEGORIES:
        X[f"cat_{c}"] = (df["category"] == c).astype(int)
    return X


class EtaModel:
    def __init__(self, seed: int = 7):
        self.seed = seed
        self.model = None
        self.lookup = None            # baseline: per supplier x category quantiles
        self.report = {}

    # --- training -------------------------------------------------------------
    def fit(self, history: pd.DataFrame | None = None) -> "EtaModel":
        df = supplier_history() if history is None else history
        rng = np.random.default_rng(self.seed)
        test = rng.random(len(df)) < 0.25                       # hold out 25% to grade ourselves
        train_df, test_df = df[~test], df[test]

        self.model = xgb.XGBRegressor(objective="reg:quantileerror", quantile_alpha=QUANTILES,
                                      n_estimators=300, learning_rate=0.05, max_depth=4,
                                      min_child_weight=10, random_state=self.seed, n_jobs=1)
        self.model.fit(_features(train_df), train_df["actual_days"])
        self.lookup = (train_df.groupby(["supplier", "category"])["actual_days"]
                       .quantile(QUANTILES.tolist()).unstack())
        self.report = self._grade(test_df)
        self.use_trees = self.report["trees_pinball"] <= self.report["lookup_pinball"]
        return self

    def _grade(self, test_df: pd.DataFrame) -> dict:
        """How honest is each method on orders it has never seen?"""
        y = test_df["actual_days"].to_numpy()
        q_tree = self._predict_trees(test_df)
        q_look = self._predict_lookup(test_df)
        i80 = int(np.where(QUANTILES == ETA_QUANTILE)[0][0])

        def pinball(q):                                          # standard quantile-loss score
            diff = y[:, None] - q
            return float(np.mean(np.maximum(QUANTILES * diff, (QUANTILES - 1) * diff)))

        return {
            "test_orders": int(len(y)),
            "quote_kept": round(float(np.mean(y <= test_df["promised_days"].to_numpy())), 3),
            "p80_coverage_trees": round(float(np.mean(y <= q_tree[:, i80])), 3),
            "p80_coverage_lookup": round(float(np.mean(y <= q_look[:, i80])), 3),
            "trees_pinball": round(pinball(q_tree), 4),
            "lookup_pinball": round(pinball(q_look), 4),
        }

    # --- prediction -------------------------------------------------------------
    def _predict_trees(self, df: pd.DataFrame) -> np.ndarray:
        q = self.model.predict(_features(df))
        return np.maximum.accumulate(np.maximum(q, 0.25), axis=1)   # quantiles must not cross

    def _predict_lookup(self, df: pd.DataFrame) -> np.ndarray:
        rows = [self.lookup.loc[(s, c)].to_numpy() if (s, c) in self.lookup.index
                else df["promised_days"].iloc[i] * np.ones(len(QUANTILES))
                for i, (s, c) in enumerate(zip(df["supplier"], df["category"]))]
        return np.vstack(rows)

    def quantiles(self, supplier: str, part: str, dow: int = 0, qty: int = 1) -> dict[float, float]:
        cat = part_category(part)
        sup = next(s for s in SUPPLIERS if s["id"] == supplier)
        row = pd.DataFrame([{"supplier": supplier, "category": cat, "dow": dow, "qty": qty,
                             "promised_days": quoted_days(sup, cat)}])
        q = (self._predict_trees(row) if self.use_trees else self._predict_lookup(row))[0]
        return dict(zip(QUANTILES.tolist(), q.tolist()))

    def honest_days(self, supplier: str, part: str, dow: int = 0, qty: int = 1) -> float:
        """The ETA we promise customers: the 80th percentile."""
        return round(self.quantiles(supplier, part, dow, qty)[ETA_QUANTILE], 2)

    def prob_within(self, supplier: str, part: str, days: float, dow: int = 0) -> float:
        """Chance the part arrives within `days`, read off the predicted quantiles."""
        q = self.quantiles(supplier, part, dow)
        xs, ps = np.array(list(q.values())), np.array(list(q.keys()))
        if days < xs[0]:
            return round(float(ps[0] * days / xs[0]), 3)                 # below P10: scale down to 0
        if days >= xs[-1]:
            return float(ps[-1])                                         # we never claim > 95%
        return round(float(np.interp(days, xs, ps)), 3)

    def explain(self, supplier: str, part: str, dow: int = 0) -> str:
        sup = next(s for s in SUPPLIERS if s["id"] == supplier)
        quoted = quoted_days(sup, part_category(part))
        q = self.quantiles(supplier, part, dow)
        return (f"{sup['name']} quotes {quoted}d; history says typically {q[0.5]:.1f}d, "
                f"and 4 in 5 orders arrive within {q[0.8]:.1f}d")
