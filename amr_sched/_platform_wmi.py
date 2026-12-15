"""Fail-soft Windows WMI probe suppression for the `platform` module.

CPython 3.12 on Windows resolves OS/CPU metadata through `platform._wmi_query`,
which calls the native COM-based `_wmi` module. That COM call can deadlock on
some Windows hosts (including CI runners). Every caller inside `platform`
already catches `OSError` and falls back to the registry / environment, so the
safe fix is to rebind `platform._wmi_query` to a stub that raises `OSError`.

Clearing `platform._wmi = None` is *not* safe: `_wmi_query` still looks up the
module global `_wmi` and dereferences `.exec_query` on it, which raises
`AttributeError` instead of the caught `OSError`.
"""

from __future__ import annotations

import platform
import sys
import threading

_LOCK = threading.Lock()
_APPLIED = False


def _disabled_wmi_query(*args: object, **kwargs: object) -> None:
    """Replacement for `platform._wmi_query`; callers catch OSError and fall back."""
    raise OSError("Windows WMI query disabled to avoid COM deadlock")


def disable_windows_wmi_query() -> bool:
    """Install the fail-soft WMI stub once per process on Windows.

    Returns True when the stub is installed (or was already installed), False
    when there is nothing to disable on this platform/interpreter.
    """
    global _APPLIED
    with _LOCK:
        if _APPLIED:
            return True
        if sys.platform != "win32":
            return False
        if not hasattr(platform, "_wmi_query"):
            return False
        platform._wmi_query = _disabled_wmi_query  # type: ignore[attr-defined]
        _APPLIED = True
        return True
