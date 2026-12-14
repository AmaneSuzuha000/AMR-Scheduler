# Unified Industrial Operations Console

The console is the primary browser-based interface to **AMR-Scheduler**. Built with FastAPI, WebSockets, and React (Vite + TypeScript), it exposes six integrated workbenches and five guided showcase workflows over a single-writer unified simulation runtime.

## Start a Session

From the repository root, install the web dependencies and start the server on loopback (`127.0.0.1`).

```bash
python -m pip install -e ".[web]"
python -m uvicorn web.server:app --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Use the toolbar to switch between **English** and **Simplified Chinese**.

- **Quickest walkthrough:** Select any of the five **Guided Showcase** presets in the top strip (Custom Map & `A→B`, IE Fleet Sizing, Full-Shift Railway Overhaul, 100-AGV Concurrency, or Shock Recovery & HIL) to populate the relevant workbench immediately.
- **Custom simulation:** Select a railway overhaul scenario (`railway03_slp` for full production + nested BOM runs), choose the `M2-Std` or `M2-Ext` operational preset, set fleet size, wagon count, and simulation speed, and click **Start**.

## Six Integrated Workbenches

| Workbench | Primary Capabilities |
| --- | --- |
| **Overview** | Live workshop digital-twin map, toggleable corridor congestion heatmap, Shift & Takt KPIs, bottleneck/CAPEX analyzer, MES/WMS panels, and synchronized production + AGV Gantt timeline |
| **Workshop Studio** | Three-tier custom JSON map onboarding (`Navigation · MV2`, `Fleet · MV3`, `Production · MV5`), honest maturity certification, fixed-layout `U1/U2` capacity calculation, and interactive `A→B` multi-planner route comparison |
| **Engineering Studio** | Industrial Engineering (IE) Decision Workbench (certified upper bounds, 5-axis diagnostic bottlenecks, ranked fleet configurations, JSON/Markdown report export) and optional facility layout comparison studio |
| **Production Scheduling** | Focused view of work-order release, station progress, kitting joins, BOM compliance, and serialized component custody inspection |
| **Fleet Management** | Live fleet concurrency monitoring (`configured / active / peak`), shared-aisle reservation telemetry, traffic planner switching, and corridor wait diagnostics |
| **Analytics & Benchmarking** | Closed-loop TCP Hardware-in-the-Loop (HIL) twin drills (`nominal`, `comms_timeout`, `pose_drift`, `bridge_crash_restart`), VDA 5050 / Nav2 feedback audit, and post-run bottleneck telemetry |

Use **Pause** to inspect a single committed revision across every view, **Resume** to continue against that revision, and **Audit Bundle / Export** to download verifiable JSON or CSV records.

## Security, Runtime Isolation & Hardware Boundary

- **Loopback default & non-loopback guard:** On loopback (`127.0.0.1`), local sessions work out of the box when `AMR_API_TOKEN` is unset. Binding to non-loopback hosts is refused unless both `AMR_API_TOKEN` (operator Bearer token) and an explicit `AMR_CORS_ORIGINS` allowlist (wildcard `*` rejected) are set. Configuring `AMR_VIEWER_TOKEN` enables distinct read-only viewer vs. mutating operator RBAC.
- **WebSocket, quotas & SSRF protection:** When tokens are configured, WebSocket connections enforce Bearer auth (`1008` policy closure on unauthorized clients). `/api/live/attach` restricts upstream hosts to loopback unless `AMR_ALLOW_LAN_LIVE_BRIDGE=1` is explicitly set. Optional per-IP rate limiting (`AMR_RATE_LIMIT_RPS`) and bounded active-run quotas (`AMR_MAX_ACTIVE_RUNS`) prevent session exhaustion.
- **Explicit runtime track isolation:** Unified runtime sessions and legacy compatibility sessions are explicitly tagged (`runtime_track`: `unified` vs. `legacy`) and return `409 Conflict` if cross-track mutations are attempted.
- **Fail-closed physical boundary:** Every HIL and bridge surface defaults to `actuation_enabled = false` (`HIL_PROTOCOL_VERIFIED_PENDING_ONSITE_ROBOT` — simulation and loopback protocol testing only; no on-site robot validation). Software tokens, TLS, and disconnect reconciliation do not substitute for hardware safety interlocks. See [Security Policy](../SECURITY.md).

## REST and WebSocket API

Interactive OpenAPI documentation is available at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/api/config` · `/api/meta` | Discover runtime parameters, presets, and server metadata |
| GET | `/api/scenarios` · `/api/scenarios/catalog` | List canonical and custom scenarios with `MV0–MV6` maturity status |
| GET | `/api/demos` | List the five guided showcase presets |
| POST | `/api/ie/analyze` · `/api/ie/report` | Run IE capacity & bottleneck analysis and export JSON/Markdown reports |
| GET/POST/DELETE | `/api/maps/templates` · `/api/maps/register` · `/api/maps/custom/{slug}` | Retrieve map templates and register or remove tiered custom maps |
| POST | `/api/maps/{map_id}/capacity` · `/api/maps/{map_id}/route_ab` | Compute certified fixed-layout capacity bounds and `A→B` multi-planner routes |
| POST | `/api/run` · `/api/sessions` | Create a simulation session and return its identifier and initial frame |
| GET | `/api/status?session_id=…` · `/api/gantt?session_id=…` | Inspect committed state, KPIs, and synchronized production/AGV timelines |
| POST | `/api/pause` · `/api/resume` · `/api/stop` · `/api/speed` | Control session lifecycle and simulation speed |
| GET/POST | `/api/mes/workorders` · `/api/wms/inventory` · `/api/wms/transactions` | Inspect or submit work orders, stock balances, and inventory ledger events |
| GET | `/api/custody` · `/api/bottleneck` · `/api/sessions/{session_id}/audit_bundle` | Inspect serialized component custody, bottleneck advisory, and full audit bundles |
| GET/POST | `/api/physical/hil_status` · `/api/physical/run_twin_demo` | Inspect HIL boundary status and run loopback TCP HIL twin drills |
| GET | `/api/runs/{run_id}/replay` · `/api/runs/{run_id}/export?kind=tasks` | Replay recorded sessions and export CSV task logs |
| WS | `/ws?session_id=…` | Subscribe to real-time committed session frames |

## Frontend Development

The server serves prebuilt static assets from `web/static`. After modifying React sources under `web/frontend`, rebuild from the repository root:

```bash
npm --prefix web/frontend ci
npm --prefix web/frontend run build
```

For hot reload during development, keep Uvicorn running on port `8000` and run `npm --prefix web/frontend run dev` (proxying `/api` and `/ws` to Uvicorn).

See [System Architecture](../docs/architecture/ARCHITECTURE.md) for state ownership, inventory semantics, and execution boundaries.
