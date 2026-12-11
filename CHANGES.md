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
- `python -m compileall backend pipeline`
