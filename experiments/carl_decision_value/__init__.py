"""IF-CARL-DECISION-VALUE-01: Commitment-Aware Recovery Learning package."""

from __future__ import annotations

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CARL_OUT_DIR = ROOT / "out" / "carl_decision_value"
FORBIDDEN_BLIND_SEEDS: frozenset[int] = frozenset(range(8001, 8011))


def assert_carl_non_blind(seed: int) -> int:
    """Strictly forbid touching blind holdout seeds 8001-8010."""
    sd = int(seed)
    if sd in FORBIDDEN_BLIND_SEEDS:
        raise PermissionError(f"Blind seed {sd} (8001-8010) is sealed under Gate RL.")
    return sd
