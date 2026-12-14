# Security & Safety Boundary Policy

## Supported Versions

| Version | Security & Bug Fixes |
| --- | --- |
| `4.1.x` | Supported (current release line) |
| `4.0.x` | Supported (security fixes back-ported on request) |
| `3.3.x` | Supported (security fixes back-ported on request) |
| `3.2.x` | Supported (security fixes back-ported on request) |
| `3.1.x` | Supported (security fixes back-ported on request) |
| `3.0.x` | Supported (security fixes back-ported on request) |
| `< 3.0.0` | Unsupported (please upgrade to `4.1.0` or later) |

## Physical Actuation & Safety Boundary

AMR-Scheduler is an industrial research and digital-twin simulation platform.

- **Fail-closed actuation default:** Every control, Web API, live-twin bridge, and hardware-in-the-loop (HIL) surface enforces `actuation_enabled = False` by default, blocking and zeroing bridge navigation/release actuation commands unless explicitly enabled for controlled testing.
- **Commissioning boundary:** Hardware status is strictly `HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT` (simulation and loopback protocol verification only; no on-site robot validation has been performed). Software protocol controls — including TLS, Bearer tokens, read-only OPC UA PLC polling, VDA 5050 v3.0.1 adapters, and five-domain disconnect reconciliation — do **not** replace hardware safety PLC interlocks or physical emergency stops. Do **not** connect this repository directly to live industrial mobile robots without independent safety interlocks, site-specific SE(2) calibration, heavy-AGV oil-floor braking verification, and on-site commissioning sign-off. See [Onsite Robot Commissioning Guide](docs/ONSITE_ROBOT_COMMISSIONING_GUIDE.md).

## Built-In Security & Memory-Safety Controls (`v2.15.0+`)

- **Rust C-ABI memory safety:** All three crates in [crates/Cargo.toml](crates/Cargo.toml) (`reservation_core`, `spacetime_planner`, `adaptive_traffic_core`) compile in release mode with `panic = "unwind"` and `overflow-checks = true`. Every `pub extern "C" fn` entry point is wrapped in `ffi_guard!` / `catch_unwind` and validated for null pointers, bounds, overflow, and finite inputs. Cross-thread FFI safety is guarded by Rust `Mutex` and Python `RLock`.
- **Web Console & API control plane:** Loopback binding (`127.0.0.1`) is the default; when `AMR_API_TOKEN` is unset on loopback, local developer sessions run without Bearer headers. Non-loopback binding refuses to start unless both `AMR_API_TOKEN` and an explicit `AMR_CORS_ORIGINS` allowlist (wildcard `*` rejected) are set. When `AMR_API_TOKEN` (operator) and `AMR_VIEWER_TOKEN` (read-only viewer) are configured, mutating vs. read-only REST endpoints and WebSocket connections (`1008` policy closure on unauthorized clients) enforce distinct role permissions. Also supports optional per-IP rate limiting (`AMR_RATE_LIMIT_RPS`), bounded session quotas (`AMR_MAX_ACTIVE_RUNS`), loopback-only `/api/live/attach` SSRF protection (unless `AMR_ALLOW_LAN_LIVE_BRIDGE=1`), and sanitized error responses.
- **Transport & protocol hardening:** Non-loopback live-bridge and fleet-stream servers require TLS and token authentication with bounded per-client send queues (`Queue(maxsize=32)`) and frame size limits (`4 MiB`). VDA 5050 v3.0.1 adapters reject retained order messages (`retain=True`) and require five-domain disconnect reconciliation before resuming dispatch. (All bridge/protocol checks operate in software and are not hardware safety interlocks.)
- **Software Bill of Materials (SBOM):** A machine-verified CycloneDX 1.5 SBOM covering third-party components is maintained in [docs/THIRD_PARTY_SBOM.cdx.json](docs/THIRD_PARTY_SBOM.cdx.json) alongside [ThirdPartyLicenses.txt](ThirdPartyLicenses.txt).

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for security vulnerabilities or memory-safety bugs.

1. Use GitHub's **Private Vulnerability Reporting** ("Security" tab -> "Report a vulnerability") on [AmaneSuzuha000/AMR-Scheduler](https://github.com/AmaneSuzuha000/AMR-Scheduler/security/advisories/new).
2. Include the affected component (Python runtime, Rust FFI crate, Web API, ROS 2 / VDA 5050 bridge, or C# RAWSim-O project), reproduction steps or minimal input payload, and impact assessment.
3. Maintainers aim to acknowledge private reports within 72 hours and coordinate a verified fix and release notice before public disclosure.
