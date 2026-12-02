"""IF-CARE-RL-PHYSICAL-SCALE-01: Learning-Assisted Local Spatiotemporal Incremental Repair."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CARE_OUT_DIR = ROOT / "out" / "care_rl_scale"
FORBIDDEN_BLIND_SEEDS: frozenset[int] = frozenset(range(8001, 8011))


def assert_care_non_blind(seed: int) -> int:
    """Strictly forbid touching sealed blind holdout seeds 8001-8010."""
    sd = int(seed)
    if sd in FORBIDDEN_BLIND_SEEDS:
        raise PermissionError(f"Blind seed {sd} (8001-8010) is sealed under Gate Confirm.")
    return sd


class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def get_peak_rss_mb() -> float:
    """Return process peak working set memory in MB (64-bit Windows K32GetProcessMemoryInfo safe)."""
    try:
        pmc = _PROCESS_MEMORY_COUNTERS()
        pmc.cb = ctypes.sizeof(_PROCESS_MEMORY_COUNTERS)
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        h = k32.GetCurrentProcess()
        fn = getattr(k32, "K32GetProcessMemoryInfo", None)
        if fn is None:
            fn = ctypes.windll.psapi.GetProcessMemoryInfo
        fn.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESS_MEMORY_COUNTERS), wintypes.DWORD]
        fn.restype = wintypes.BOOL
        if fn(h, ctypes.byref(pmc), pmc.cb):
            return round(float(pmc.PeakWorkingSetSize) / (1024.0 * 1024.0), 1)
    except Exception:
        pass
    try:
        import resource  # type: ignore
        return round(float(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) / 1024.0, 1)
    except Exception:
        return 0.0
