# Changelog & Verification Log

## Phase 1 — Chat and PCB Out of Sync (`A1-A5, A16`)

### Changes
- **Single source of truth & backend sync (`A1, A2`)**:
  - Updated `src/lib/store.ts` so project creation (`POST /api/projects`), deletion (`DELETE /api/projects/{id}`), renaming, spec updates, schematic node edits, PCB component edits/additions/removals, board resizes, and Pareto candidate switches all sync to the backend via `PUT /api/projects/{id}` (auto-creating the backend project on `404` if missing).
  - Added `syncActiveProjectFromBackend` in `src/lib/store.ts` and invoked it in `src/components/workspace/Workspace.tsx` on project load/switch so reloads reconcile with the backend copy.
- **Invalidate stale KiCad PCB & routing on layout edits (`A3`)**:
  - Updated `src/lib/store.ts` to clear `rawKicadPcb` and reset `routeStatus` to `'none'` whenever layout components, board dimensions, or Pareto candidates change.
  - Updated `backend/projects_service.py` (`update_project`) and `backend/routing_worker.py` (`clear_routing_status`) so backend layout mutations automatically clear stale `rawKicadPcb` and cached routing status.
- **GLB / 3D model versioning & graceful fallback (`A4`)**:
  - Updated `src/components/workspace/PCBViewer3D.tsx` to append a deterministic layout-version query parameter (`?v=...`) to `board.glb`, abort stale fetches on layout changes, wrap `<GLBModel>` in a `GLBErrorBoundary`, use `interactiveFallback` as the `<Suspense>` fallback (eliminating blank/infinite-spinner states), and display an `"Interactive 3D Fallback"` badge when GLB is unavailable.
- **Idempotent & project-safe `PipelineToolSync` (`A5, A16`)**:
  - Updated `src/lib/store.ts` with session-level `hasProcessedToolCall` / `markToolCallProcessed` and `targetProjectId` scoping in `runStage` and `runAllStages`.
  - Updated `src/components/copilot/CopilotSidepanel.tsx` (`PipelineToolSync`) to use store-backed idempotency, bind `schematic` and `layout` runs to the originating `targetProjectId`, and surface NLU errors via `addPipelineError`.
- **Previous chat/backend grounding fixes included in Phase 1**:
  - `backend/orchestration_service.py` (`run_nlu_worker` preserves existing `spec` instead of overwriting with hardcoded buck prompt), `backend/synthesis.py` (removes silent `buck.ato` fallback), `src/app/api/chat/route.ts`, and `src/components/copilot/workspaceTools.tsx`.

### Verification
- `npx tsc --noEmit`
- `npx eslint src`
- `python -m compileall -q -x ".*(\.venv|venv|__pycache__).*" backend pipeline`
- `npm run build`

## Phase 2 — Store and Job Flow Logic (`A7-A14, C1-C3, C5, D5`)

### Changes
- **WebSocket reconnect, polling deduplication & cleanup (`A7, A8, A9`)**:
  - Updated `streamJob` in `src/lib/api/mockClient.ts` to use sequential `setTimeout` polling instead of overlapping `setInterval`, track `seenLogCount` so polling does not replay duplicate logs, bound polling failures (`MAX_POLL_FAILURES = 10` or 404), add bounded WebSocket reconnect (`MAX_WS_RECONNECTS = 2`), handle `'cancelled'` events, and clean up all timers/sockets on terminal events or `cleanup()`.
- **Job cancellation, optimistic rollback & cleanup on project delete (`A10, A11, A12`)**:
  - Added `POST /api/jobs/{job_id}/cancel` in `backend/main.py` and `cancel_job` + `job.cancelled` guards in `backend/orchestration_service.py`.
  - Added `cancelJob` in `src/lib/api/mockClient.ts` and `cancelStage` + `activeJobCleanups` tracking in `src/lib/store.ts` (cancelling in-flight jobs on `deleteProject` and rolling back `currentStage` / `stageStatuses` on failure or cancellation).
- **Persist versioning & migration (`A13, C1-C3, C5`)**:
  - Added `version: 2` and `migrate` to `zustand/middleware` `persist` in `src/lib/store.ts` to sanitize malformed/legacy `localStorage` shapes (`projects`, `activeProjectId`, `activeTab`, `pcbViewer`, `optimizationOptions`).
- **Real run options & server `is None` defaults (`A14, D5`)**:
  - Added `optimizationOptions` (`generations: 10`, `popSize: 16`, `seed: 42`) and `setOptimizationOptions` in `src/lib/store.ts`, wired through `runStage`, `runAllStages`, and `runPipelineStage` in `src/components/copilot/workspaceTools.tsx`.
  - Updated `backend/orchestration_service.py` (`run_layout_worker`) to use `is not None` instead of `or` for `generations`, `pop_size`, and `seed` so `seed=0` is preserved.

### Verification
- `npx tsc --noEmit`
- `npx eslint src`
- `python -m compileall -q -x ".*(\.venv|venv|__pycache__).*" backend pipeline`
- `npm run build`

## Phase 3 — CSS and Layout (`B1-B11`)

### Changes
- **Fix font variable loop (`B1`)**:
  - Updated `src/app/globals.css` so `--font-sans` and `--font-heading` reference `var(--font-geist-sans)` with sans-serif fallbacks instead of the self-referential `--font-sans: var(--font-sans)` loop, and `--font-mono` includes monospace fallbacks. Applied `font-sans overflow-x-hidden` on `html` and `body`.
- **Responsive header & workspace layout (`B2-B10`)**:
  - Updated `src/components/layout/TopBar.tsx` with `flex-wrap`, `min-w-0`, responsive button labels, and `order-3 xl:order-none` for the pipeline tracker so `Export` and `Settings` never clip below `1100px`.
  - Updated `src/app/page.tsx` from `w-screen h-screen` to `w-full h-dvh` and `flex-col lg:flex-row` with responsive sidepanel sizing (`w-full h-[42vh] lg:h-auto lg:w-[340px] xl:w-[400px] 2xl:w-[420px]`) so `1600px`, `1280px`, `1024px`, and `768px` render without horizontal overflow.
  - Updated `src/components/workspace/Workspace.tsx` tab header with `overflow-x-auto` and `whitespace-nowrap`.
- **Empty SpecView prompt box (`B11`)**:
  - Replaced the empty `SpecView` placeholder with a natural-language prompt textarea, `Parse Spec` action, inline error display, and quick preset buttons (`12V→3.3V Buck`, `3.7V→5V Boost`, `3.3V LDO`).

### Verification
- `npx tsc --noEmit`
- `npx eslint src`
- `npm run build`

## Phase 4 — Backend Robustness (`D1-D12`)

### Changes
- **Atomic project persistence & locking (`D1`)**:
  - Updated `backend/projects_service.py` to guard `_PROJECTS` reads/writes with `threading.RLock()` and persist atomically via `tempfile.mkstemp` + `os.fsync` + `os.replace`.
- **Non-blocking workers & cheap `/health` (`D2, D3`)**:
  - Removed `import torch` from `/health` in `backend/main.py` and moved blocking schematic synthesis in `backend/orchestration_service.py` to `asyncio.to_thread`.
- **Auto-router failure reporting & routed copper rendering (`D4`)**:
  - Updated `backend/routing_worker.py` to fail the job (`ROUTING_JOBS[project_id] = "failed"`) with explicit errors whenever `kicad-cli`, `java`, `freerouting.jar`, or `pcbnew` is missing or errors, and exposed `error` on `GET /api/projects/{project_id}/route/status`.
  - Updated `src/components/workspace/Workspace.tsx` and `src/components/workspace/PCBViewer3D.tsx` to sync `rawKicadPcb` when routing completes and render parsed KiCad `(segment ...)` copper traces.
- **Robust `CircuitSpec` & regex parser (`D6, D7`)**:
  - Updated `backend/models.py` (`_parse_voltage_volts`) to parse `3,3V`, `3.3 volts`, `3300 mV`, etc., and validate `buck`, `boost`, and `ldo` voltage constraints.
  - Updated `backend/nlp_parser.py` to map `step-down` -> `buck` and `step-up` -> `boost`, and to ask for missing load current instead of silently defaulting to `1A`.
- **EMI baseline & Pareto streaming (`D8, D9`)**:
  - Updated `pipeline/optimization/nsga2.py` to compute `beforeEmi`, `beforeTraceLength`, and `beforeArea` from the initial unoptimized population mean instead of `min(...)`.
  - Updated `backend/orchestration_service.py` to broadcast Pareto summaries (without `layout`) per generation and added `GET /api/jobs/{job_id}/pareto/{point_id}` in `backend/main.py` (with summary merging in `src/lib/store.ts`).
- **Unified imports, CORS, optional API key, legacy labels & `.kicad_sch` exporter (`D10, D11, D12`)**:
  - Removed `sys.path` hacks in `backend/main.py` and `backend/worker.py`, made `jobs/` paths absolute from `BACKEND_DIR`, fixed `uvicorn.run("backend.main:app", ...)`, restricted CORS to `CORS_ORIGINS`, added optional `NL2PCB_API_KEY` guard for write endpoints and WebSocket, and marked `/api/synthesis/*` as `deprecated=True`.
  - Updated `backend/export_service.py` (`generate_kicad_sch_sexpr`) with `(lib_symbols ...)`, S-expression string escaping, grid-snapped pin endpoints, orthogonal wires, net labels, and `validate_kicad_sch_erc` (`kicad-cli sch erc` when installed).

### Verification
- `npx tsc --noEmit`
- `npx eslint src`
- `python -m compileall -q -x ".*(\.venv|venv|__pycache__).*" backend pipeline`
- `npm run build`

## Phase 5 — Docker, Config and Hygiene (`E1-E7, C6-C8`)

### Changes
- **Multi-stage `Dockerfile.frontend` & lockfile (`E1, C7`)**:
  - Updated `Dockerfile.frontend` to install `devDependencies` and build in a `builder` stage (`NODE_ENV=development`), then copy artifacts into a `runner` stage with `NODE_ENV=production`.
  - Regenerated `package-lock.json` via `npm install --package-lock-only` and verified `npm ci --dry-run` passes.
- **Single `Dockerfile.backend` (`E2`)**:
  - Removed duplicate `backend/Dockerfile`, removed `COPY data` from `Dockerfile.backend` (mount `./data` or fetch via `dvc pull`), and placed `freerouting.jar` in `/opt/freerouting/freerouting.jar`.
- **Docker Compose & Env hygiene (`E3, E4, E6`)**:
  - Updated `.dockerignore` to exclude `.env*` and `backend/.env*` while keeping `.env.example` / `backend/.env.example`.
  - Added `.env.example` and `backend/.env.example`.
  - Updated `docker-compose.yml` to drop obsolete `version: "3.8"` and set `env_file` entries to `required: false`.
- **Repository hygiene & Python pinning (`E5, E7`)**:
  - Removed tracked `__pycache__/*.pyc`, `backend/data/projects/*.json`, and `backend/jobs/*` from git index and updated `.gitignore`.
  - Pinned Python dependencies and added `pytest` in `backend/requirements.txt`.
- **Offline font fallback (`C6`)**:
  - Removed `next/font/google` from `src/app/layout.tsx` and defined `--font-geist-sans` / `--font-geist-mono` system stacks in `src/app/globals.css` so `npm run build` works offline.

### Verification
- `npm ci --dry-run`
- `npx tsc --noEmit`
- `npx eslint src`
- `python -m compileall -q -x ".*(\.venv|venv|__pycache__).*" backend pipeline`
- `npm run build`

## Phase 6 — Tests, CI and Final Verification

### Changes
- **Offline, GPU-free Backend Test Suite (`backend/tests/test_backend_suite.py`)**:
  - Added 7 unit/API integration tests (compatible with both `pytest` and `unittest`) covering `/health`, `CircuitSpec` unit parsing & topology validation, `regex_fallback_parse` (`step-down`/`step-up`, missing current clarification), atomic project updates & `rawKicadPcb` invalidation, `.kicad_sch` `lib_symbols` + escaping, unknown topology synthesis rejection, `/api/examples`, and `/api/jobs/{job_id}/cancel`.
- **Frontend Store Tests (`src/lib/__tests__/store.test.mjs`, `scripts/run-frontend-tests.mjs`, `package.json`)**:
  - Added 4 `node --test` cases covering persist v2 `migrate` sanitization, `optimizationOptions` clamping & `seed=0` preservation, `rawKicadPcb` / `routeStatus` invalidation on PCB edits, and `hasProcessedToolCall` / `markToolCallProcessed` idempotency.
- **CI Workflow (`.github/workflows/ci.yml`)**:
  - Added GitHub Actions CI running `npm ci`, `npx tsc --noEmit`, `npx eslint src`, `npm test`, `npm run build`, `python -m compileall`, and `pytest backend/tests -v`.

### Issue Status Summary
- **Fixed**: `A1-A5`, `A7-A14`, `A16`, `B1-B11` (CSS/layout fixes applied; Playwright screenshot check skipped — `playwright` not installed), `C1-C3`, `C5`, `C6`, `C7`, `C8`, `D1-D12`, `E1-E7`.
- **Manual follow-up**:
  - Run Playwright visual verification at `1600`, `1280`, `1024`, and `768` px in an environment with Playwright installed.
  - Run `docker compose up --build` in a Docker-enabled environment to verify full container build and health checks.
  - Populate `.env.local` and `backend/.env` from `.env.example` / `backend/.env.example` with API keys before starting the app.
