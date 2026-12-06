# Unified Industrial Operations Console

The console runs railway overhaul scenarios and displays the workshop map, production and AGV Gantt timeline, and MES/WMS records from the same simulation session.

## Start a session

From the repository root, install the web dependencies and start the service.

```bash
python -m pip install -e ".[web]"
python -m uvicorn web.server:app --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Select a railway overhaul scenario, choose `M2-Std` for the standard process topology or `M2-Ext` for the nested bogie and wheelset process, and select **Start**. Set fleet size, wagon count, and simulation speed before starting. The toolbar switches between English and Simplified Chinese.

## Follow the run

| View | What to inspect |
| --- | --- |
| Live map | Vehicle positions, transport activity, station queues, and layout geometry |
| Production and AGV Gantt | Process intervals and transport work on one timeline |
| MES/WMS | Work orders, stock balances, replenishment, and recent inventory transactions |
| Component custody | Assigned and observed component serials and associated handoff receipts |

Use **Pause** to inspect a single revision and **Resume** to continue the session. The run status shows the active data source and revision. Recorded runs can be inspected through the replay and export endpoints.

## REST and WebSocket API

Use the session identifier returned by `/api/run` with the query parameter shown below. Interactive API documentation is available at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/api/config` | Discover run parameters and model presets |
| GET | `/api/scenarios` | List available scenarios |
| GET | `/api/map?layout=…&unified=true` | Read unified scenario geometry |
| POST | `/api/run` | Create a session and return its identifier and first frame |
| GET | `/api/status?session_id=…` | Read session status and committed state |
| POST | `/api/pause?run_id=…` | Pause the session |
| POST | `/api/resume?session_id=…&state_revision=…` | Resume against the expected revision |
| POST | `/api/stop?run_id=…` | Stop the session |
| GET | `/api/gantt?session_id=…` | Read the production and transport timeline |
| GET | `/api/mes/workorders?session_id=…` | List work orders |
| GET | `/api/wms/inventory?session_id=…` | Read inventory balances |
| GET | `/api/wms/transactions?session_id=…` | Read inventory transactions |
| GET | `/api/runs/{run_id}/replay` | Read recorded frames |
| GET | `/api/runs/{run_id}/export?kind=tasks` | Export task records as CSV |
| WS | `/ws?session_id=…` | Subscribe to session frames |

## Frontend development

The service serves built frontend assets from `web/static`. After editing the React frontend, build it from the repository root.

```bash
npm --prefix web/frontend ci
npm --prefix web/frontend run build
```

For hot reload, keep Uvicorn running on port `8000` and use `npm --prefix web/frontend run dev`. The development server proxies `/api` and `/ws` to Uvicorn.

See the [architecture guide](../docs/architecture/ARCHITECTURE.md) for session ownership, inventory semantics, and execution interfaces.

## Compatibility

The legacy ring layout and older 12-AGV examples remain available for basic simulator and API compatibility. Use a railway scenario for the unified production, fleet, and MES/WMS views.
