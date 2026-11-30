"""The three prediction models, trained once on the seeded history and shared."""
from functools import lru_cache

from .eta import EtaModel
from .likely_parts import LikelyParts


@lru_cache(maxsize=1)
def get_models() -> tuple[EtaModel, LikelyParts]:
    return EtaModel().fit(), LikelyParts().fit()


def eta_fn(model: EtaModel, dow: int = 0):
    """Adapter for options.generate_options(eta_days=...): honest P80 days."""
    return lambda supplier, part: model.honest_days(supplier["id"], part, dow)
