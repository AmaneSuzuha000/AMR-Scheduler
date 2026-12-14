# Contributing to AMR-Scheduler

Build, dependency, and test entry points live in `pyproject.toml`, `crates/Cargo.toml`, and `.github/workflows/ci.yml`.
For platform navigation and security boundaries, see [Documentation Index](docs/INDEX.md) and [Security Policy](SECURITY.md).

## Verification Commands

```bash
cargo build --release --manifest-path crates/Cargo.toml
python -m pip install -e ".[dev,viz,web,rl]"
python -B -m pytest -rs
cargo test --manifest-path crates/Cargo.toml
python -B tools/verify_benchmark_assets.py --strict
```

## Automated Engineering Gates

- Docstrings: `Tests/test_docstring_integrity.py`
- Public portal, links, and visual assets: `Tests/test_v261_public_docs_gates.py`
- Rust FFI panic guards (`ffi_guard!`), constructor/destructor symmetry, release/secret/host-path hygiene, and commitment/HIL contracts: `Tests/test_repo_engineering_lints.py`
- Protocol single-source checks: `Tests/test_protocol_authority.py`
