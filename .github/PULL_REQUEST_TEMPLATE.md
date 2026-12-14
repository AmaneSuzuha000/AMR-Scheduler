## Summary

- Concisely describe what this PR changes and why.

## Scope & Safety Boundaries

- [ ] Does not weaken `actuation_enabled=False` fail-closed defaults or `HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT` boundary markers.
- [ ] Does not modify frozen benchmark assets (`scenes/benchmarks/v1/*`) or historical sealed experiment manifests without explicit justification.
- [ ] Contains zero tracked native binaries (`.dll`, `.so`, `.dylib`, `.exe`), secrets, or machine-local host paths.
- [ ] Public-facing documentation (`README.md`, `README_zh.md`, `web/README.md`) stays accurate, restrained, and free of broken relative links.

## Verification Checklist

Run and confirm applicable checks locally:

```bash
cargo build --release --manifest-path crates/Cargo.toml
cargo test --release --manifest-path crates/Cargo.toml
python -B tools/verify_benchmark_assets.py --strict
python -B -m pytest Tests/test_repo_engineering_lints.py Tests/test_v261_public_docs_gates.py -v
python -B -m pytest -q
```

- [ ] Automated test results pasted or summarized below.
- [ ] If frontend files under `web/frontend/` changed, `npm --prefix web/frontend run build` succeeded and updated `web/static/`.
