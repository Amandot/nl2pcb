"""
Backend Optimization Service for NL2PCB (Phase 6).
Manages asynchronous NSGA-II optimization jobs, progress updates,
and Server-Sent Events (SSE) streaming.
"""

import os
import sys
import json
import uuid
import asyncio
from pathlib import Path
from typing import Dict, List, Optional, Any, AsyncGenerator

# Add parent directory to sys.path so pipeline imports resolve
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.models import (
    OptimizeRunRequest,
    OptimizeJobStatus,
    OptimizationData,
    OptimizationPoint,
    OptimizationMetrics,
    ConvergencePoint,
    PCBLayout,
    PCBComponent3D,
)
from pipeline.topologies.base import CircuitSpec
from pipeline.topologies import get_topology
from pipeline.optimization.nsga2 import NSGA2Optimizer

# In-memory job registry
OPTIMIZE_JOBS: Dict[str, OptimizeJobStatus] = {}
JOB_QUEUES: Dict[str, asyncio.Queue] = {}


def get_job(job_id: str) -> Optional[OptimizeJobStatus]:
    return OPTIMIZE_JOBS.get(job_id)


def create_job(req: OptimizeRunRequest) -> str:
    job_id = str(uuid.uuid4())
    status = OptimizeJobStatus(
        job_id=job_id,
        status="pending",
        generation=0,
        max_generations=req.generations,
        current_fitness=0.0
    )
    OPTIMIZE_JOBS[job_id] = status
    JOB_QUEUES[job_id] = asyncio.Queue()
    return job_id


def resolve_circuit_spec(req: OptimizeRunRequest) -> CircuitSpec:
    """Resolves or synthesizes a CircuitSpec from request parameters."""
    circuits_dir = ROOT_DIR / "data" / "circuits"

    # 1. If explicit circuit_id provided
    if req.circuit_id:
        target_file = circuits_dir / f"{req.circuit_id}.json"
        if target_file.exists():
            with open(target_file, "r") as f:
                c_data = json.load(f)
            return CircuitSpec.from_dict(c_data)

    # 2. If natural language parsed spec provided
    topo_name = req.topology.lower() if req.topology else "buck"
    if req.spec:
        spec_topo = req.spec.topology.lower()
        if any(t in spec_topo for t in ["buck", "boost", "ldo", "opamp", "mcu"]):
            if "buck" in spec_topo: topo_name = "buck"
            elif "boost" in spec_topo: topo_name = "boost"
            elif "ldo" in spec_topo: topo_name = "ldo"
            elif "opamp" in spec_topo: topo_name = "opamp_filter"
            elif "mcu" in spec_topo: topo_name = "mcu_board"

    # Search for an existing matching circuit in data/circuits
    matching_files = list(circuits_dir.glob(f"{topo_name}_*.json"))
    if matching_files:
        with open(matching_files[0], "r") as f:
            c_data = json.load(f)
        spec = CircuitSpec.from_dict(c_data)
        # Apply user overrides if specified
        if req.spec:
            try:
                v_in = float(str(req.spec.vin).replace("V", "").replace("v", "").strip())
                spec.params["vin_v"] = v_in
            except Exception:
                pass
            try:
                v_out = float(str(req.spec.vout).replace("V", "").replace("v", "").strip())
                spec.params["vout_v"] = v_out
            except Exception:
                pass
        return spec

    # 3. Fallback: generate synthesized circuit
    try:
        topo_gen = get_topology(topo_name)
        params = topo_gen.sample_parameters(np.random.default_rng(req.seed))
        return topo_gen.build_circuit(f"{topo_name}_custom", params)
    except Exception:
        # Ultimate fallback to buck_001
        with open(circuits_dir / "buck_001.json", "r") as f:
            c_data = json.load(f)
        return CircuitSpec.from_dict(c_data)


def run_optimization_worker(job_id: str, req: OptimizeRunRequest):
    """Synchronous worker invoked in background task."""
    job = OPTIMIZE_JOBS.get(job_id)
    queue = JOB_QUEUES.get(job_id)
    if not job or not queue:
        return

    job.status = "running"
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    try:
        circuit_spec = resolve_circuit_spec(req)

        optimizer = NSGA2Optimizer(
            circuit_spec=circuit_spec,
            pop_size=max(8, req.pop_size),
            generations=max(2, req.generations),
            seed=req.seed
        )

        def on_progress(event: Dict[str, Any]):
            event_type = event.get("type", "progress")
            if event_type == "progress":
                gen = event["generation"]
                fitness = event["bestFitness"]
                job.generation = gen
                job.current_fitness = fitness
                job.convergence = [ConvergencePoint(**p) for p in event["convergence"]]
                job.pareto_front = [
                    OptimizationPoint(
                        id=p["id"],
                        emiScore=p["emiScore"],
                        boardArea=p["boardArea"],
                        traceLength=p["traceLength"],
                        fitness=p["fitness"],
                        layout=PCBLayout(
                            width=p["layout"]["width"],
                            height=p["layout"]["height"],
                            components=[PCBComponent3D(**c) for c in p["layout"]["components"]]
                        )
                    )
                    for p in event["paretoFront"]
                ]
                # Put progress event on queue
                queue.put_nowait({
                    "event": "progress",
                    "data": {
                        "job_id": job_id,
                        "generation": gen,
                        "max_generations": req.generations,
                        "best_fitness": fitness,
                        "convergence": event["convergence"],
                        "pareto_front": event["paretoFront"],
                        "current_best_layout": event["currentBestLayout"]
                    }
                })

        # Run optimization
        raw_result = optimizer.optimize(progress_callback=on_progress)

        # Build final OptimizationData
        best_layout = PCBLayout(
            width=raw_result["layout"]["width"],
            height=raw_result["layout"]["height"],
            components=[PCBComponent3D(**c) for c in raw_result["layout"]["components"]],
            rawKicadPcb=raw_result["layout"].get("rawKicadPcb")
        )
        pareto_front = [
            OptimizationPoint(
                id=p["id"],
                emiScore=p["emiScore"],
                boardArea=p["boardArea"],
                traceLength=p["traceLength"],
                fitness=p["fitness"],
                layout=PCBLayout(
                    width=p["layout"]["width"],
                    height=p["layout"]["height"],
                    components=[PCBComponent3D(**c) for c in p["layout"]["components"]]
                )
            )
            for p in raw_result["paretoFront"]
        ]
        convergence = [ConvergencePoint(**p) for p in raw_result["convergence"]]
        metrics = OptimizationMetrics(**raw_result["metrics"])

        opt_data = OptimizationData(
            layout=best_layout,
            paretoFront=pareto_front,
            convergence=convergence,
            metrics=metrics
        )

        job.status = "completed"
        job.result = opt_data

        queue.put_nowait({
            "event": "complete",
            "data": opt_data.model_dump()
        })

    except Exception as e:
        import traceback
        traceback.print_exc()
        job.status = "failed"
        job.error = str(e)
        queue.put_nowait({
            "event": "error",
            "data": {"error": str(e)}
        })


async def stream_job_events(job_id: str) -> AsyncGenerator[str, None]:
    """Async generator yielding SSE formatted events for client."""
    queue = JOB_QUEUES.get(job_id)
    if not queue:
        yield f"event: error\ndata: {json.dumps({'error': 'Job not found'})}\n\n"
        return

    while True:
        try:
            msg = await asyncio.wait_for(queue.get(), timeout=2.0)
            event_type = msg.get("event", "message")
            data_json = json.dumps(msg.get("data", {}))
            yield f"event: {event_type}\ndata: {data_json}\n\n"

            if event_type in ("complete", "error"):
                break
        except asyncio.TimeoutError:
            # Send keep-alive ping or check if job is finished
            job = OPTIMIZE_JOBS.get(job_id)
            if job and job.status == "completed" and job.result:
                yield f"event: complete\ndata: {json.dumps(job.result.model_dump())}\n\n"
                break
            elif job and job.status == "failed":
                yield f"event: error\ndata: {json.dumps({'error': job.error or 'Job failed'})}\n\n"
                break
            yield ": keep-alive\n\n"
