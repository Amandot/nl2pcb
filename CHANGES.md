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
