"""Read historical custody fixtures from the immutable sealed Git object tree."""
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SEALED_COMMIT = 'abb8b2d3f6b3fdf5e47a2c511d132097c37352aa'


def has_sealed_archive() -> bool:
    """Whether the sealed historical archive commit is present in this clone."""
    return subprocess.run(
        ['git', 'cat-file', '-e', f'{SEALED_COMMIT}^{{commit}}'], cwd=ROOT,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    ).returncode == 0


def sealed_bytes(path):
    """Read an archived fixture with its original bytes and a pinned source commit."""
    if not has_sealed_archive():
        import pytest

        pytest.skip(f'Sealed historical archive commit {SEALED_COMMIT[:8]} not present in this clone')
    relative = Path(path).relative_to(ROOT).as_posix()
    return subprocess.run(['git', 'show', f'{SEALED_COMMIT}:{relative}'], cwd=ROOT,
                          check=True, stdout=subprocess.PIPE,
                          stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL).stdout


def sealed_text(path, encoding='utf-8'):
    """Decode an archived fixture without restoring research code into the product tree."""
    return sealed_bytes(path).decode(encoding)
