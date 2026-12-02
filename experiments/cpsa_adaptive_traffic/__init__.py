"""Shared utilities, deterministic hashing, and immutable foundation guards for `IF-CPSA-CARE-ADAPTIVE-TRAFFIC-01`."""

from __future__ import annotations

import ctypes
import pathlib
import sys
import zlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.cpsa_scientific_attribution.foundation_manifest import (
    assert_non_blind_seed,
    verify_manifest_unchanged,
)

ADAPTIVE_OUT_DIR: pathlib.Path = ROOT / "out" / "cpsa_adaptive_traffic"
FORBIDDEN_BLIND_SEEDS: frozenset[int] = frozenset(range(8001, 8011))


def assert_adaptive_non_blind(seed: int) -> int:
    """Reject any attempt to read or evaluate sealed blind holdout seeds `8001..8010`."""
    return assert_non_blind_seed(int(seed))


def stable_str_seed(tag: str) -> int:
    """Process- and PYTHONHASHSEED-invariant 31-bit deterministic hash using CRC32."""
    return int(zlib.crc32(tag.encode("utf-8")) & 0x7FFFFFFF)


def assert_frozen_foundations() -> None:
    """Fail loudly if any frozen Task 0 foundation artifact was altered."""
    ok, drifted = verify_manifest_unchanged()
    if not ok:
        raise RuntimeError(f"Frozen Task 0 manifest drifted: {drifted}")


def get_peak_rss_mb() -> float:
    """Return accurate current/peak process WorkingSet in MB on 64-bit Windows/POSIX."""
    if sys.platform == "win32":
        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_uint32),
                ("PageFaultCount", ctypes.c_uint32),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        pmc = PROCESS_MEMORY_COUNTERS()
        pmc.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        h_proc = k32.GetCurrentProcess()
        fn = getattr(k32, "K32GetProcessMemoryInfo", None) or ctypes.windll.psapi.GetProcessMemoryInfo
        fn.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32]
        fn.restype = ctypes.c_int
        if fn(h_proc, ctypes.byref(pmc), pmc.cb):
            return round(float(pmc.PeakWorkingSetSize) / (1024.0 * 1024.0), 2)
    try:
        import resource

        raw = float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        return round(raw / 1024.0, 2)
    except Exception:
        return 0.0
