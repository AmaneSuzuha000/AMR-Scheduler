"""Pre-Blind Closure Phase (`IF-EA-CPSIPP-PREBLIND-CLOSURE-01`) package & archive guards."""

from __future__ import annotations

import hashlib
import json
import pathlib
import sys
import time
from typing import Any

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.cpsa_adaptive_traffic import (
    ADAPTIVE_OUT_DIR,
    FORBIDDEN_BLIND_SEEDS,
    assert_adaptive_non_blind,
    assert_frozen_foundations,
    get_peak_rss_mb,
    stable_str_seed,
)

CLOSURE_OUT_DIR: pathlib.Path = ROOT / "out" / "ea_cpsipp_closure"


def freeze_r1_adaptive_archive() -> pathlib.Path:
    """Seal SHA-256 digests of Round-1 `out/cpsa_adaptive_traffic/` outputs read-only before closure runs."""
    CLOSURE_OUT_DIR.mkdir(parents=True, exist_ok=True)
    assert_frozen_foundations()
    files = {}
    if ADAPTIVE_OUT_DIR.exists():
        for p in sorted(ADAPTIVE_OUT_DIR.glob("*.json")) + sorted(ADAPTIVE_OUT_DIR.glob("*.md")):
            files[str(p.relative_to(ROOT)).replace("\\", "/")] = hashlib.sha256(p.read_bytes()).hexdigest()
    out = {
        "program": "IF-EA-CPSIPP-PREBLIND-CLOSURE-01",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "r1_archive_dir": "out/cpsa_adaptive_traffic",
        "r1_sealed_files": files,
        "blind_seeds": f"{min(FORBIDDEN_BLIND_SEEDS)}..{max(FORBIDDEN_BLIND_SEEDS)}",
    }
    p_out = CLOSURE_OUT_DIR / "r1_archive_manifest.json"
    p_out.write_text(json.dumps(out, indent=2), encoding="utf-8")
    return p_out
