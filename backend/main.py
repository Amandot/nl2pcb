import os
from pathlib import Path
from typing import List, Optional

BACKEND_DIR = Path(__file__).resolve().parent
JOBS_DIR = BACKEND_DIR / "jobs"
JOBS_DIR.mkdir(parents=True, exist_ok=True)

from fastapi import (
    FastAPI,
    HTTPException,
    BackgroundTasks,
    WebSocket,
    Query,
    Request,
    Response,
    status,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ValidationError

from backend.models import (
    CircuitSpec,
    ParseResponse,
    ClarifyResponse,
    SynthesisJobStatus,
    OptimizeRunRequest,
    OptimizeJobStatus,
    OptimizationData,
    ProjectState,
    ProjectCreateRequest,
    ProjectUpdateRequest,
    JobRunRequest,
    JobStatusResponse,
    ExportRequest,
)
from backend.nlp_parser import parse_description, is_under_confident, generate_clarification
from backend.gemini_nlp_service import GeminiNLPService

from backend.synthesis import create_job as create_synth_job, get_job as get_synth_job, synthesis_worker
import backend.optimization_service as optimization_service
import backend.projects_service as projects_service
import backend.orchestration_service as orchestration_service
import backend.export_service as export_service
import backend.routing_worker as routing_worker
import uvicorn

app = FastAPI(
    title="NL2PCB Orchestration API",
    description="Backend orchestration service for NL2PCB: Project CRUD, Stage Jobs, Live WebSockets, and KiCad/JSON/PNG Exporter.",
    version="1.0.0",
)

_raw_origins = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
ALLOWED_ORIGINS = [o.strip() for o in _raw_origins.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


@app.middleware("http")
async def optional_api_key_guard(request: Request, call_next):
    configured_key = os.getenv("NL2PCB_API_KEY", "").strip()
    if configured_key and request.method in ("POST", "PUT", "PATCH", "DELETE"):
        provided_key = request.headers.get("X-API-Key", "").strip()
        if provided_key != configured_key:
            return JSONResponse(status_code=401, content={"detail": "Invalid or missing X-API-Key"})
    return await call_next(request)


app.mount("/jobs", StaticFiles(directory=str(JOBS_DIR)), name="jobs")


@app.get("/health", tags=["System"])
def health_check():
    """Cheap health check endpoint for container orchestrators and load balancers."""
    return {
        "status": "ok",
        "service": "nl2pcb-backend",
        "projects_loaded": len(projects_service.list_projects()),
    }


# =========================================================================
# Phase 7 — 1. Project CRUD Endpoints
# =========================================================================

@app.get("/api/projects", response_model=List[ProjectState], tags=["Projects"])
def list_projects_endpoint():
    """Lists all active and persisted projects."""
    return projects_service.list_projects()


@app.post("/api/projects", response_model=ProjectState, status_code=status.HTTP_201_CREATED, tags=["Projects"])
def create_project_endpoint(request: ProjectCreateRequest):
    """Creates a new project and initializes state."""
    try:
        return projects_service.create_project(request)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/projects/{project_id}", response_model=ProjectState, tags=["Projects"])
def get_project_endpoint(project_id: str):
    """Retrieves full ProjectState for a given project ID."""
    project = projects_service.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    return project


@app.put("/api/projects/{project_id}", response_model=ProjectState, tags=["Projects"])
@app.patch("/api/projects/{project_id}", response_model=ProjectState, tags=["Projects"])
def update_project_endpoint(project_id: str, request: ProjectUpdateRequest):
    """Updates mutable fields in the specified project."""
    updated = projects_service.update_project(project_id, request)
    if not updated:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    return updated


@app.delete("/api/projects/{project_id}", tags=["Projects"])
def delete_project_endpoint(project_id: str):
    """Deletes the project by ID."""
    success = projects_service.delete_project(project_id)
    if not success:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    return {"success": True, "message": f"Project '{project_id}' deleted."}


@app.get("/api/projects/{project_id}/board.glb", tags=["Projects"])
def get_project_board_glb(project_id: str):
    """Retrieves GLB export for the project's board."""
    project = projects_service.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    
    try:
        content_bytes, filename, media_type = export_service.export_glb(project)
        return Response(
            content=content_bytes,
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    except FileNotFoundError:
        raise HTTPException(
            status_code=404,
            detail="3D GLB export unavailable (kicad-cli not installed); using interactive 3D fallback.",
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/projects/{project_id}/route", tags=["Projects"])
def route_project_board(project_id: str):
    """Starts the auto-router in the background."""
    project = projects_service.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    
    res = routing_worker.start_freerouting(project_id)
    if res["status"] == "error":
        raise HTTPException(status_code=400, detail=res["message"])
    return res

@app.get("/api/projects/{project_id}/route/status", tags=["Projects"])
def get_route_status(project_id: str):
    return {
        "status": routing_worker.get_routing_status(project_id),
        "error": routing_worker.get_routing_error(project_id),
    }

# =========================================================================
# Phase 8 — Reference Circuit Example Endpoints
# =========================================================================

class ExampleLoadRequest(BaseModel):
    project_id: Optional[str] = None


@app.get("/api/examples", tags=["Examples"])
def list_examples_endpoint():
    """Lists the 5 validated reference circuit examples."""
    return projects_service.list_examples()


@app.get("/api/examples/{example_id}", response_model=ProjectState, tags=["Examples"])
def get_example_endpoint(example_id: str):
    """Retrieves full pre-computed ProjectState for a given reference example."""
    example = projects_service.get_example(example_id)
    if not example:
        raise HTTPException(status_code=404, detail=f"Reference example '{example_id}' not found.")
    return example


@app.post("/api/examples/{example_id}/load", response_model=ProjectState, tags=["Examples"])
def load_example_endpoint(example_id: str, request: Optional[ExampleLoadRequest] = None):
    """Loads a reference circuit example into an existing or new project."""
    target_pid = request.project_id if request else None
    project = projects_service.load_example(example_id, target_pid)
    if not project:
        raise HTTPException(status_code=404, detail=f"Reference example '{example_id}' not found.")
    return project



# =========================================================================
# Phase 7 — 2. Job Endpoints & Live WebSocket Streaming
# =========================================================================

class JobSpawnResponse(BaseModel):
    job_id: str
    stage: str
    status: str
    project_id: Optional[str] = None


@app.post("/api/jobs/{stage}", response_model=JobSpawnResponse, status_code=status.HTTP_202_ACCEPTED, tags=["Jobs"])
def spawn_stage_job(
    stage: str,
    request: JobRunRequest,
    background_tasks: BackgroundTasks,
):
    """
    Submits an asynchronous stage job:
      - 'nlu': Natural Language prompt understanding & spec parsing
      - 'schematic': Topology netlist synthesis & graph construction
      - 'layout' / 'optimization': GNN placement & NSGA-II multi-objective optimization loop
    """
    canonical_stage = stage.lower()
    if canonical_stage not in ("nlu", "schematic", "layout", "optimization", "openems_verify"):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid stage '{stage}'. Supported stages: 'nlu', 'schematic', 'layout', 'openems_verify'."
        )

    job_id = orchestration_service.create_job(canonical_stage, request.project_id)
    background_tasks.add_task(
        orchestration_service.run_stage_worker,
        job_id,
        canonical_stage,
        request,
    )
    return JobSpawnResponse(
        job_id=job_id,
        stage=canonical_stage,
        status="pending",
        project_id=request.project_id,
    )


@app.get("/api/jobs", response_model=List[JobStatusResponse], tags=["Jobs"])
def list_jobs_endpoint():
    """Lists all active and recent jobs with their statuses and progress."""
    return orchestration_service.list_jobs()


@app.get("/api/jobs/{job_id}", response_model=JobStatusResponse, tags=["Jobs"])
def get_job_endpoint(job_id: str):
    """Retrieves current job status, execution logs, and output results."""
    job = orchestration_service.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    return job.to_status_response()


@app.post("/api/jobs/{job_id}/cancel", tags=["Jobs"])
async def cancel_job_endpoint(job_id: str):
    """Cancels a pending or running job."""
    job = await orchestration_service.cancel_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    return {"status": job.status, "job_id": job.job_id}


@app.get("/api/jobs/{job_id}/pareto/{point_id}", tags=["Jobs"])
def get_job_pareto_point(job_id: str, point_id: str):
    """Fetches the full Pareto layout candidate for a job on demand."""
    job = orchestration_service.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    for pt in job.pareto_front:
        if str(pt.get("id")) == point_id:
            return pt
    raise HTTPException(status_code=404, detail=f"Pareto point '{point_id}' not found.")


@app.websocket("/api/jobs/{job_id}/stream")
async def job_websocket_stream(websocket: WebSocket, job_id: str):
    """
    WebSocket endpoint broadcasting real-time progress, logs,
    and optimization convergence events:
      - Pipeline tracker: stage, status, progress, step
      - Logs drawer: timestamped log lines
      - Optimization chart: generation convergence fitness & Pareto front points
    """
    configured_key = os.getenv("NL2PCB_API_KEY", "").strip()
    if configured_key:
        provided = (
            websocket.headers.get("x-api-key")
            or websocket.query_params.get("api_key")
            or ""
        ).strip()
        if provided != configured_key:
            await websocket.close(code=1008)
            return
    await orchestration_service.handle_job_websocket(job_id, websocket)


# =========================================================================
# Phase 7 — 3. Export Serialization Endpoints
# =========================================================================

def _resolve_project_for_export(
    project_id: Optional[str] = None,
    provided_project: Optional[ProjectState] = None,
) -> ProjectState:
    if provided_project:
        return provided_project
    if project_id:
        p = projects_service.get_project(project_id)
        if p:
            return p
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    
    # Fallback to the first available project
    all_projects = projects_service.list_projects()
    if all_projects:
        return all_projects[0]

    # Create temporary default project
    return ProjectState(id="temp-export", name="NL2PCB Export")


@app.post("/api/export/{format}", tags=["Export"])
def export_project_post(format: str, request: Optional[ExportRequest] = None):
    """
    Serializes current project state to:
      - 'kicad_sch': KiCad Schematic S-expression (.kicad_sch)
      - 'kicad_pcb': KiCad PCB S-expression (.kicad_pcb)
      - 'json': Full ProjectState (.json)
      - 'png': High-resolution composite layout preview (.png)
    """
    req = request or ExportRequest()
    project = _resolve_project_for_export(req.project_id, req.project)
    fmt = format.lower()

    if fmt in ("kicad_sch", "sch"):
        content, filename, media_type = export_service.export_kicad_sch(project)
        return Response(
            content=content,
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    elif fmt in ("kicad_pcb", "pcb"):
        content, filename, media_type = export_service.export_kicad_pcb(project)
        return Response(
            content=content,
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    elif fmt == "json":
        content, filename, media_type = export_service.export_json(project)
        return Response(
            content=content,
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    elif fmt == "png":
        img_bytes, filename, media_type = export_service.export_png(project)
        return Response(
            content=img_bytes,
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    else:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported export format '{format}'. Supported: 'kicad_sch', 'kicad_pcb', 'json', 'png'."
        )


@app.get("/api/export/{format}", tags=["Export"])
def export_project_get(format: str, project_id: Optional[str] = Query(None)):
    """Convenience GET endpoint for exporting project state via query parameters."""
    return export_project_post(format, ExportRequest(project_id=project_id))


# =========================================================================
# Existing NLP, Synthesis & Optimization Endpoints (Backwards Compatibility)
# =========================================================================

class ParseRequest(BaseModel):
    text: str


@app.post("/api/nlp/parse", response_model=ParseResponse, tags=["NLP"])
def parse_text(request: ParseRequest):
    try:
        result = GeminiNLPService.parse(request.text)

        if result["status"] == "clarify":
            # Return HTTP 200 with status=clarify so the frontend can render
            # the question as an assistant chat bubble rather than an error.
            return ParseResponse(status="clarify", question=result["question"])

        # status == "ok" — validate and return spec
        try:
            spec = CircuitSpec(**result["spec"])
        except (ValidationError, Exception) as ve:
            raise HTTPException(status_code=422, detail=f"Validation error: {ve}")
        return ParseResponse(status="ok", spec=spec)

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/nlp/clarify", response_model=ClarifyResponse, tags=["NLP"])
def clarify_text(request: ParseRequest):
    try:
        result = GeminiNLPService.clarify(request.text)
        return ClarifyResponse(question=result["question"])
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))



class SynthesisGenerateResponse(BaseModel):
    job_id: str
    status: str


@app.post("/api/synthesis/generate", response_model=SynthesisGenerateResponse, tags=["Synthesis (Legacy)"], deprecated=True)
def generate_synthesis(spec: CircuitSpec, background_tasks: BackgroundTasks):
    try:
        job_id = create_synth_job()
        background_tasks.add_task(synthesis_worker, spec, job_id)
        return SynthesisGenerateResponse(job_id=job_id, status="pending")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/synthesis/status/{job_id}", response_model=SynthesisJobStatus, tags=["Synthesis (Legacy)"], deprecated=True)
def get_synthesis_status(job_id: str):
    job = get_synth_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


class OptimizeRunResponse(BaseModel):
    job_id: str
    status: str


@app.post("/api/optimize/run", response_model=OptimizeRunResponse, tags=["Optimization"])
def run_optimization(request: OptimizeRunRequest, background_tasks: BackgroundTasks):
    try:
        job_id = optimization_service.create_job(request)
        background_tasks.add_task(optimization_service.run_optimization_worker, job_id, request)
        return OptimizeRunResponse(job_id=job_id, status="pending")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/optimize/status/{job_id}", response_model=OptimizeJobStatus, tags=["Optimization"])
def get_optimize_status(job_id: str):
    job = optimization_service.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Optimization job not found")
    return job


@app.get("/api/optimize/stream/{job_id}", tags=["Optimization"])
async def stream_optimize_progress(job_id: str):
    job = optimization_service.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Optimization job not found")
    return StreamingResponse(
        optimization_service.stream_job_events(job_id),
        media_type="text/event-stream"
    )


if __name__ == "__main__":
    uvicorn.run("backend.main:app", host="0.0.0.0", port=8000, reload=True)
