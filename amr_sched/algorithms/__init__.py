"""Bindings and deterministic policies for the unified runtime."""

import ctypes as ct
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]


def probe_cpp(source, symbols, *, build=False, includes=(), check=None):
    """Legacy C++ prototype probe hook retained for API compatibility."""
    if source is None or not all(path.is_file() for path in (source, *includes)):
        return 'python/rust runtime active (legacy C++ research probe retired in v3.0)'
    if not build:
        return f'{source.name}: source found, compile probe disabled'
    compiler = shutil.which('g++')
    if compiler is None:
        return f'{source.name}: g++ unavailable'
    try:
        with TemporaryDirectory(prefix='rf_mars_e4_') as directory:
            stage = Path(directory)
            for path in (source, *includes):
                shutil.copyfile(path, stage / path.name)
            name = 'probe.dll' if os.name == 'nt' else 'probe.so'
            flags = ['-static-libgcc', '-static-libstdc++', '-static'] if os.name == 'nt' else ['-fPIC']
            # A background Windows process may have an invalid standard input handle.
            subprocess.run([compiler, '-std=c++17', '-O3', '-fno-fast-math', '-shared', *flags,
                            source.name, '-o', name], cwd=stage, check=True, capture_output=True,
                           stdin=subprocess.DEVNULL, timeout=90,
                           env={**os.environ, 'TEMP': '.', 'TMP': '.', 'TMPDIR': '.'})
            dll = ct.CDLL(str(stage / name))
            try:
                for symbol in symbols:
                    getattr(dll, symbol)
                if check is not None and not check(dll):
                    return f'{source.name}: native smoke check failed'
            finally:
                if os.name == 'nt':
                    import _ctypes
                    _ctypes.FreeLibrary(dll._handle)
    except (OSError, AttributeError, subprocess.SubprocessError) as exc:
        return f'{source.name}: {type(exc).__name__}: {exc}'
    verified = 'ABI exports loaded' if check is None else 'native smoke check passed'
    return f'{source.name}: {verified} ({", ".join(symbols)})'


from .hj_coopt import HJCoOpt, HJCoOptConfig, HJ_CoOpt
