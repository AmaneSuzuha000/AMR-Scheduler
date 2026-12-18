# AGENTS.md

Repository-wide rules for AI coding sessions. Read this before editing.

## Authoritative runtime
- `amr_sched/unified_runtime/` (`UnifiedSession` + `RFMarsEngine`) is the authoritative
  runtime for the live console and V400+ behaviour.
- `amr_sched/simulation.py` is the legacy CLI/interoperability track. Do not add new
  product features there.

## Frozen boundary
- NEVER modify anything under `scenes/benchmarks/v1/**`, `scenes/rail_freight_workshop_v1.json` (`FROZEN_MAP01`), or `tools/wheelset_scene/workshop_v2_layout.py` (`FROZEN_MAP02`).
- Verify with `python -B tools/verify_benchmark_assets.py --strict` and `pytest Tests/test_rf_mars.py` before every commit.

## Safety boundary
- Keep `actuation_enabled = false` as the default across all HIL, ROS2, VDA5050, and
  OPC UA paths. Never silently enable physical actuation.

## Key commands
- Python tests: `PYTHONDONTWRITEBYTECODE=1 python -B -m pytest -p no:cacheprovider`
- Rust tests: `cargo test --release --manifest-path crates/Cargo.toml`
- Rust lint: `cargo clippy --manifest-path crates/Cargo.toml -- -D warnings`
- Frontend: `npm --prefix web/frontend run typecheck && npm --prefix web/frontend run build`
- Console: `python -B -m uvicorn web.server:app --host 127.0.0.1 --port 8000`

## Hygiene
- Do not use `hasattr` checks to swallow missing internal interfaces; fix the interface.
- Do not add side-effecting `assert`s: the test suite must pass under `python -O`.
- Keep `web/static/` synced with `web/frontend/dist` after frontend builds.
- Leave no `__pycache__`, `.pytest_cache`, or scratch files in the repository.

## Research Brain entry rules
- Literature and experiment evidence: use the Research Brain. Read `research_brain/AGENTS.md` and `research_brain/index/INDEX.md` first (skill: `research-brain`).
- `evidence/` and `E:/Remote/literature_lib` are read-only/frozen.
- Cite an evidence card path or a DOI for every research claim.
- After changing evidence or the library: `python research_brain/brain.py sync`.
