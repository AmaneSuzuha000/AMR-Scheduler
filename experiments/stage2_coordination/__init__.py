"""Stage 2 Physical & Operational Coordination package (`IF-CPSA-PHYSICAL-OPERATIONAL-COORDINATION-STAGE2-01` + `WP-Motion`)."""

from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
S2_OUT_DIR = ROOT / "out" / "stage2_coordination"
S2_RESULTS_DIR = ROOT / "results" / "stage2_coordination"

# Preregistered Stage 2 blind holdout range (strictly disjoint from frozen 8001..8010)
STAGE2_DEV_SEEDS: tuple[int, ...] = (6401, 6402, 6403)
STAGE2_BLIND_SEEDS: tuple[int, ...] = tuple(range(9001, 9011))


def assert_stage2_dev_seed(seed: int) -> int:
    """Reject both frozen Track A1 (8001..8010) and Stage 2 blind (9001..9010) seeds during DEV."""
    s = int(seed)
    if 8001 <= s <= 8010:
        raise PermissionError(f"Frozen Track A1 blind seed {s} in 8001..8010 must remain untouched.")
    if 9001 <= s <= 9010:
        raise PermissionError(f"Stage 2 preregistered blind seed {s} in 9001..9010 is sealed until WP5.")
    return s
