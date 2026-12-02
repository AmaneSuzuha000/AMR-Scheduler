"""CPS-A* Physical & Operational Adaptation Research Package (`WP1`–`WP3`).

Strictly isolated from frozen blind seeds `8001–8010` and frozen Track A1 Rust/RL kernels.
"""

from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
WP_OUT_DIR = ROOT / "out" / "cpsa_physical_adaptation"
WP_RESULTS_DIR = ROOT / "results" / "cpsa_physical_adaptation"
