import sys
import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ValidationError
from models import (
    CircuitSpec,
    ParseResponse,
    ClarifyResponse,
    SynthesisJobStatus,
    OptimizeRunRequest,
    OptimizeJobStatus,
    OptimizationData,
)
from nlp_parser import parse_description, is_under_confident, generate_clarification
from synthesis import create_job, get_job, synthesis_worker
import optimization_service
import uvicorn
import os

os.makedirs("jobs", exist_ok=True)

app = FastAPI(title="NL2PCB NLP Service")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/jobs", StaticFiles(directory="jobs"), name="jobs")

class ParseRequest(BaseModel):
    text: str

@app.post("/api/nlp/parse", response_model=ParseResponse)
def parse_text(request: ParseRequest):
    try:
        raw_dict = parse_description(request.text)
        
        if is_under_confident(raw_dict):
            raise HTTPException(status_code=400, detail="Under-confident parse. Please use /api/nlp/clarify.")
            
        spec = CircuitSpec(**raw_dict)
        return ParseResponse(spec=spec)
        
    except ValidationError as ve:
        raise HTTPException(status_code=422, detail=f"Validation error: {ve.errors()}")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/nlp/clarify", response_model=ClarifyResponse)
def clarify_text(request: ParseRequest):
    try:
        raw_dict = parse_description(request.text)
        if not is_under_confident(raw_dict):
            return ClarifyResponse(question="The specification looks complete to me. Are there any other constraints you'd like to add?")
            
        question = generate_clarification(raw_dict)
        return ClarifyResponse(question=question)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

class SynthesisGenerateResponse(BaseModel):
    job_id: str
    status: str

@app.post("/api/synthesis/generate", response_model=SynthesisGenerateResponse)
def generate_synthesis(spec: CircuitSpec, background_tasks: BackgroundTasks):
    try:
        job_id = create_job()
        background_tasks.add_task(synthesis_worker, spec, job_id)
        return SynthesisGenerateResponse(job_id=job_id, status="pending")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/synthesis/status/{job_id}", response_model=SynthesisJobStatus)
def get_synthesis_status(job_id: str):
    job = get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job

class OptimizeRunResponse(BaseModel):
    job_id: str
    status: str

@app.post("/api/optimize/run", response_model=OptimizeRunResponse)
def run_optimization(request: OptimizeRunRequest, background_tasks: BackgroundTasks):
    """
    Spawns an asynchronous NSGA-II optimization job across GNN placement
    and CNN EMI surrogate objectives.
    """
    try:
        job_id = optimization_service.create_job(request)
        background_tasks.add_task(optimization_service.run_optimization_worker, job_id, request)
        return OptimizeRunResponse(job_id=job_id, status="pending")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/optimize/status/{job_id}", response_model=OptimizeJobStatus)
def get_optimize_status(job_id: str):
    """Returns current status and Pareto front snapshot of the optimization job."""
    job = optimization_service.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Optimization job not found")
    return job

@app.get("/api/optimize/stream/{job_id}")
async def stream_optimize_progress(job_id: str):
    """
    Server-Sent Events (SSE) stream broadcasting generation-by-generation
    convergence and Pareto front updates.
    """
    job = optimization_service.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Optimization job not found")
    return StreamingResponse(
        optimization_service.stream_job_events(job_id),
        media_type="text/event-stream"
    )

if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
