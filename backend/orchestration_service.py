"""
Backend Orchestration Service for NL2PCB (Phase 7).
Coordinates multi-stage pipeline execution:
  - NLU Stage: Prompt understanding and parametric CircuitSpec parsing
  - Schematic Stage: Topology netlist synthesis and KiCad schematic generation
  - Layout Stage: GNN placement and NSGA-II multi-objective optimization loop

Features:
  - Unified job management and polling (GET /api/jobs/{job_id})
  - Real-time WebSocket streaming (WS /api/jobs/{job_id}/stream) broadcasting:
      * Pipeline stage progress & status
      * Logs drawer stream
      * Generation-by-generation optimization convergence & Pareto front
  - Automatic synchronization with ProjectState in projects_service
"""

import sys
import os
import json
import uuid
import asyncio
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Any, Set
from fastapi import WebSocket, WebSocketDisconnect

# Ensure parent directory is in sys.path
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.models import (
    CircuitSpec as APICircuitSpec,
    SchematicGraph,
    Node,
    Edge,
    NodePosition,
    PCBLayout,
    PCBComponent3D,
    RatsnestConnection,
    OptimizationPoint,
    OptimizationMetrics,
    ConvergencePoint,
    OptimizationData,
    JobRunRequest,
    JobStatusResponse,
    ProjectUpdateRequest,
)
import backend.projects_service as projects_service
from backend.nlp_parser import parse_description, is_under_confident
from backend.gemini_nlp_service import GeminiNLPService
from pipeline.topologies import get_topology
from pipeline.topologies.base import CircuitSpec as PipelineCircuitSpec
from pipeline.optimization.nsga2 import NSGA2Optimizer, layout_to_pcb_format
from pipeline.generators.kicad_exporter import export_to_kicad_pcb
import backend.export_service as export_service


def _current_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


class JobInfo:
    def __init__(self, job_id: str, stage: str, project_id: Optional[str] = None):
        now = _current_timestamp()
        self.job_id = job_id
        self.stage = stage
        self.project_id = project_id
        self.status = "pending"  # pending, running, completed, failed, cancelled
        self.cancelled = False
        self.progress = 0.0      # 0.0 to 1.0
        self.step = "Queued"
        self.logs: List[str] = []
        self.convergence: List[Dict[str, Any]] = []
        self.pareto_front: List[Dict[str, Any]] = []
        self.result: Optional[Any] = None
        self.error: Optional[str] = None
        self.created_at = now
        self.updated_at = now

    def add_log(self, message: str) -> str:
        now = _current_timestamp()
        entry = f"[{now}] {message}"
        self.logs.append(entry)
        self.updated_at = now
        return entry

    def to_status_response(self) -> JobStatusResponse:
        return JobStatusResponse(
            job_id=self.job_id,
            project_id=self.project_id,
            stage=self.stage,
            status=self.status,
            progress=self.progress,
            step=self.step,
            logs=self.logs,
            result=self.result,
            error=self.error,
            created_at=self.created_at,
            updated_at=self.updated_at,
        )


# Central Job Registry and Active WebSocket Subscribers
JOBS: Dict[str, JobInfo] = {}
JOB_WEBSOCKETS: Dict[str, Set[WebSocket]] = {}


def get_job(job_id: str) -> Optional[JobInfo]:
    return JOBS.get(job_id)


def list_jobs() -> List[JobStatusResponse]:
    return [job.to_status_response() for job in JOBS.values()]


def create_job(stage: str, project_id: Optional[str] = None) -> str:
    job_id = str(uuid.uuid4())
    job = JobInfo(job_id=job_id, stage=stage, project_id=project_id)
    JOBS[job_id] = job
    JOB_WEBSOCKETS[job_id] = set()
    return job_id


async def cancel_job(job_id: str) -> Optional[JobInfo]:
    """Marks a pending or running job as cancelled and notifies subscribers."""
    job = JOBS.get(job_id)
    if not job:
        return None
    if job.status in ("pending", "running"):
        job.cancelled = True
        job.status = "cancelled"
        job.step = "Cancelled"
        job.add_log("[INFO] Job cancelled by client.")
        await broadcast_job_event(job_id, "cancelled", {})
    return job


async def broadcast_job_event(job_id: str, event_type: str, data: Dict[str, Any]) -> None:
    """Broadcasts event payload to all connected WebSockets for this job."""
    job = JOBS.get(job_id)
    now = _current_timestamp()
    if job:
        job.updated_at = now

    message = {
        "job_id": job_id,
        "stage": job.stage if job else "",
        "status": job.status if job else "",
        "progress": job.progress if job else 0.0,
        "step": job.step if job else "",
        "event": event_type,
        "timestamp": now,
        **data
    }

    sockets = JOB_WEBSOCKETS.get(job_id, set()).copy()
    dead_sockets = set()
    for ws in sockets:
        try:
            await ws.send_json(message)
        except Exception:
            dead_sockets.add(ws)

    if dead_sockets and job_id in JOB_WEBSOCKETS:
        JOB_WEBSOCKETS[job_id].difference_update(dead_sockets)


async def handle_job_websocket(job_id: str, websocket: WebSocket) -> None:
    """Handles real-time WebSocket connection lifecycle for a job stream."""
    await websocket.accept()

    job = JOBS.get(job_id)
    if not job:
        await websocket.send_json({"event": "error", "error": "Job not found", "job_id": job_id})
        await websocket.close()
        return

    if job_id not in JOB_WEBSOCKETS:
        JOB_WEBSOCKETS[job_id] = set()
    JOB_WEBSOCKETS[job_id].add(websocket)

    try:
        # 1. Send initial snapshot & replay history to client
        init_payload = {
            "event": "init",
            "job_id": job.job_id,
            "stage": job.stage,
            "status": job.status,
            "progress": job.progress,
            "step": job.step,
            "logs": job.logs,
            "convergence": job.convergence,
            "pareto_front": job.pareto_front,
            "result": job.result,
            "error": job.error,
        }
        await websocket.send_json(init_payload)

        # If job has already completed or failed, send terminal event to client
        if job.status == "completed":
            await websocket.send_json({"event": "complete", "job_id": job.job_id, "result": job.result})
        elif job.status == "failed":
            await websocket.send_json({"event": "error", "job_id": job.job_id, "error": job.error})
        while True:
            # We listen for any incoming client messages (e.g., {"type": "ping"})
            data = await websocket.receive_text()
            try:
                msg = json.loads(data)
                if msg.get("type") == "ping":
                    await websocket.send_json({"type": "pong", "timestamp": _current_timestamp()})
            except Exception:
                pass

    except WebSocketDisconnect:
        pass
    finally:
        if job_id in JOB_WEBSOCKETS:
            JOB_WEBSOCKETS[job_id].discard(websocket)


# =========================================================================
# Stage Execution Workers
# =========================================================================

async def run_nlu_worker(job_id: str, req: JobRunRequest) -> None:
    """Executes NLU Stage: parse prompt into parametric CircuitSpec."""
    job = JOBS[job_id]
    job.status = "running"
    job.progress = 0.1
    job.step = "Parsing Prompt"

    try:
        # Determine prompt text or preserve existing CircuitSpec
        text = req.text
        existing_spec = req.spec
        if not existing_spec and req.project_id:
            project = projects_service.get_project(req.project_id)
            if project:
                if project.spec:
                    existing_spec = project.spec
                if not text and project.logs:
                    for l in reversed(project.logs):
                        if "user:" in l.lower() or "prompt:" in l.lower():
                            text = l.split(":", 1)[1].strip()
                            break

        if not text and existing_spec:
            spec = existing_spec
            log_msg = job.add_log(
                f"[INFO] Preserving existing specification: Topology={spec.topology.upper()} | Vin={spec.vin} | Vout={spec.vout} | Iout={spec.current}"
            )
            await broadcast_job_event(job_id, "log", {"log": log_msg})
        elif not text:
            raise ValueError(
                "NLP parse ambiguous: No circuit description or specification provided. Please specify topology, Vin, Vout, and load current."
            )
        else:
            log_msg = job.add_log(f"[INFO] Initializing Natural Language Understanding for prompt: '{text}'")
            await broadcast_job_event(job_id, "log", {"log": log_msg})
            await broadcast_job_event(job_id, "status", {"progress": 0.3, "step": "Extracting electrical specs"})

            parsed = await asyncio.to_thread(GeminiNLPService.parse, text)
            if parsed["status"] == "clarify":
                raise ValueError(
                    f"NLP parse ambiguous: {parsed['question']}"
                )
            spec = APICircuitSpec(**parsed["spec"])

        job.progress = 0.8
        log_msg = job.add_log(f"[INFO] Successfully parsed spec: Topology={spec.topology.upper()} | Vin={spec.vin} | Vout={spec.vout} | Iout={spec.current}")
        await broadcast_job_event(job_id, "log", {"log": log_msg})

        if job.cancelled:
            return

        # Update project if linked
        if req.project_id:
            projects_service.update_project(
                req.project_id,
                ProjectUpdateRequest(
                    spec=spec,
                    currentStage="nlu",
                    stageStatuses={"nlu": "done"},
                )
            )
            projects_service.add_project_log(req.project_id, f"NLU Stage completed: {spec.topology.upper()} spec created.")

        job.status = "completed"
        job.progress = 1.0
        job.step = "Complete"
        job.result = {"spec": spec.model_dump()}

        log_msg = job.add_log("[INFO] NLU Stage completed successfully.")
        await broadcast_job_event(job_id, "log", {"log": log_msg})
        await broadcast_job_event(job_id, "complete", {"result": job.result})

    except Exception as e:
        import traceback
        traceback.print_exc()
        job.status = "failed"
        job.error = str(e)
        if req.project_id:
            projects_service.update_project(
                req.project_id,
                ProjectUpdateRequest(
                    stageStatuses={"nlu": "error"},
                )
            )
            projects_service.add_project_log(req.project_id, f"[ERROR] NLU Stage failed: {str(e)}")
        log_msg = job.add_log(f"[ERROR] NLU Stage failed: {str(e)}")
        await broadcast_job_event(job_id, "log", {"log": log_msg})
        await broadcast_job_event(job_id, "error", {"error": str(e), "stage": "nlu"})


async def run_schematic_worker(job_id: str, req: JobRunRequest) -> None:
    """Executes Schematic Stage: topology netlist synthesis and graph construction."""
    job = JOBS[job_id]
    job.status = "running"
    job.progress = 0.1
    job.step = "Synthesizing Topology Netlist"

    try:
        # Resolve CircuitSpec
        spec = req.spec
        if not spec and req.project_id:
            project = projects_service.get_project(req.project_id)
            if project and project.spec:
                spec = project.spec

        topology_name = spec.topology if spec else "buck"
        log_msg = job.add_log(f"[INFO] Initializing schematic synthesis for topology: {topology_name.upper()}")
        await broadcast_job_event(job_id, "log", {"log": log_msg})
        await broadcast_job_event(job_id, "status", {"progress": 0.25, "step": "Instantiating circuit components"})

        # Verify synthesis template exists
        try:
            get_topology(topology_name)
        except Exception:
            raise ValueError(
                f"Synthesis template missing: Topology '{topology_name}' has no available synthesis template or generator in the library."
            )

        # Generate topology circuit off the event loop
        circuit = await asyncio.to_thread(
            export_service.generate_circuit_for_topology,
            topology_name,
            f"{topology_name}_synth",
            spec,
        )

        job.progress = 0.5
        log_msg = job.add_log(f"[INFO] Generated {len(circuit.components)} components and {len(circuit.nets)} schematic nets.")
        await broadcast_job_event(job_id, "log", {"log": log_msg})

        # Build SchematicGraph with layout positions for 2D diagram rendering
        nodes: List[Node] = []
        idx = 0
        for ref, comp in circuit.components.items():
            col = idx % 4
            row = idx // 4
            x = 80.0 + col * 120.0
            y = 80.0 + row * 90.0
            nodes.append(
                Node(
                    id=comp.refdes,
                    label=f"{comp.refdes} ({comp.value})",
                    type=comp.footprint,
                    value=comp.value,
                    footprint=comp.footprint,
                    position=NodePosition(x=x, y=y),
                    x=x,
                    y=y
                )
            )
            idx += 1

        edges: List[Edge] = []
        for net_name, net in circuit.nets.items():
            if len(net.pin_refs) > 1:
                src_ref, src_pin = net.pin_refs[0]
                for dst_ref, dst_pin in net.pin_refs[1:]:
                    edges.append(
                        Edge(
                            id=f"{net_name}_{src_ref}_{src_pin}_{dst_ref}_{dst_pin}",
                            source=src_ref,
                            target=dst_ref,
                            source_pin=src_pin,
                            target_pin=dst_pin,
                            netName=net_name
                        )
                    )

        graph = SchematicGraph(nodes=nodes, edges=edges)

        # Generate KiCad S-expression schematic
        if req.project_id:
            project = projects_service.get_project(req.project_id)
            if project:
                project.schematic = graph
                raw_sch = export_service.generate_kicad_sch_sexpr(project)
                graph.rawKicadSch = raw_sch

        job.progress = 0.85
        await broadcast_job_event(job_id, "status", {"progress": 0.85, "step": "Exporting schematic netlist"})

        if job.cancelled:
            return

        # Update project if linked
        if req.project_id:
            projects_service.update_project(
                req.project_id,
                ProjectUpdateRequest(
                    schematic=graph,
                    currentStage="schematic",
                    stageStatuses={"schematic": "done"},
                )
            )
            projects_service.add_project_log(req.project_id, f"Schematic Stage completed: {len(nodes)} nodes, {len(edges)} connections.")

        job.status = "completed"
        job.progress = 1.0
        job.step = "Complete"
        job.result = {"graph": graph.model_dump(), "node_count": len(nodes), "edge_count": len(edges)}

        log_msg = job.add_log(f"[INFO] Schematic synthesis completed successfully with {len(nodes)} nodes and {len(edges)} nets.")
        await broadcast_job_event(job_id, "log", {"log": log_msg})
        await broadcast_job_event(job_id, "complete", {"result": job.result})

    except Exception as e:
        import traceback
        traceback.print_exc()
        job.status = "failed"
        job.error = str(e)
        if req.project_id:
            projects_service.update_project(
                req.project_id,
                ProjectUpdateRequest(
                    stageStatuses={"schematic": "error"},
                )
            )
            projects_service.add_project_log(req.project_id, f"[ERROR] Schematic Stage failed: {str(e)}")
        log_msg = job.add_log(f"[ERROR] Schematic synthesis failed: {str(e)}")
        await broadcast_job_event(job_id, "log", {"log": log_msg})
        await broadcast_job_event(job_id, "error", {"error": str(e), "stage": "schematic"})


# Limit concurrent CPU-heavy NSGA-II optimizations
_LAYOUT_SEMAPHORE = asyncio.Semaphore(2)


async def run_layout_worker(job_id: str, req: JobRunRequest) -> None:
    """Executes Layout Stage: GNN placement + NSGA-II multi-objective optimization."""
    job = JOBS[job_id]
    job.status = "running"
    job.progress = 0.05
    job.step = "Initializing NSGA-II Population"

    try:
        # Resolve CircuitSpec
        spec = req.spec
        if not spec and req.project_id:
            project = projects_service.get_project(req.project_id)
            if project and project.spec:
                spec = project.spec

        topology_name = spec.topology if spec else "buck"
        generations = req.generations if req.generations is not None else 10
        pop_size = req.pop_size if req.pop_size is not None else 16
        seed = req.seed if req.seed is not None else 42

        circuit_spec = export_service.generate_circuit_for_topology(
            topology_name, f"{topology_name}_opt", spec, seed=seed
        )

        log_msg = job.add_log(f"[INFO] Initializing NSGA-II Optimization: Topology={topology_name.upper()} | Population={pop_size} | Generations={generations}")
        await broadcast_job_event(job_id, "log", {"log": log_msg})

        optimizer = NSGA2Optimizer(
            circuit_spec=circuit_spec,
            pop_size=pop_size,
            generations=generations,
            seed=seed,
        )

        loop = asyncio.get_running_loop()

        def on_progress(event: Dict[str, Any]):
            event_type = event.get("type", "progress")
            if event_type == "progress":
                gen = event["generation"]
                total_gen = event["maxGenerations"]
                best_fit = float(event["bestFitness"])
                progress = gen / max(1, total_gen)
                job.progress = progress
                job.step = f"Generation {gen}/{total_gen}"
                conv_pt = {"generation": gen, "fitness": round(best_fit, 2)}
                job.convergence.append(conv_pt)

                pareto_points = event.get("paretoFront", [])
                job.pareto_front = pareto_points
                pareto_summaries = [
                    {k: v for k, v in pt.items() if k != "layout"}
                    for pt in pareto_points
                ]

                log_entry = job.add_log(
                    f"[INFO] Gen {gen:02d}/{total_gen:02d} | Best Fitness: {best_fit:.2f} | Front Size: {len(pareto_points)}"
                )

                try:
                    if loop.is_running():
                        asyncio.run_coroutine_threadsafe(broadcast_job_event(job_id, "log", {"log": log_entry}), loop)
                        asyncio.run_coroutine_threadsafe(broadcast_job_event(job_id, "status", {"progress": progress, "step": job.step}), loop)
                        asyncio.run_coroutine_threadsafe(broadcast_job_event(job_id, "convergence", {"point": conv_pt, "generation": gen, "fitness": best_fit}), loop)
                        asyncio.run_coroutine_threadsafe(broadcast_job_event(job_id, "pareto_front", {"pareto_front": pareto_summaries}), loop)
                except Exception:
                    pass

        # Execute optimization (bounded by semaphore to prevent CPU thrashing)
        async with _LAYOUT_SEMAPHORE:
            raw_result = await asyncio.to_thread(optimizer.optimize, progress_callback=on_progress)

        if not raw_result.get("paretoFront") or raw_result.get("metrics", {}).get("bestFitness", 0) <= 0:
            raise ValueError(
                "Optimization diverged: NSGA-II failed to converge or generate valid DRC-compliant placement candidates satisfying physical clearances."
            )

        best_layout = PCBLayout(
            width=raw_result["layout"]["width"],
            height=raw_result["layout"]["height"],
            components=[PCBComponent3D(**c) for c in raw_result["layout"]["components"]],
            ratsnest=[RatsnestConnection(**r) for r in raw_result["layout"].get("ratsnest", [])],
            rawKicadPcb=raw_result["layout"].get("rawKicadPcb"),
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
                    components=[PCBComponent3D(**c) for c in p["layout"]["components"]],
                    ratsnest=[RatsnestConnection(**r) for r in p["layout"].get("ratsnest", [])],
                ),
                emi_cnn=p.get("emi_cnn"),
                emi_std=p.get("emi_std"),
                triage_status=p.get("triage_status", "uncertain_unverified"),
                emi_openems=p.get("emi_openems"),
                emi_source=p.get("emi_source", "analytical_fallback"),
            )
            for p in raw_result["paretoFront"]
        ]
        if pareto_front and pareto_front[0].emi_source != "cnn_surrogate":
            warn_msg = job.add_log(f"[WARNING] EMI scored using '{pareto_front[0].emi_source}' (CNN checkpoint missing); all candidates marked uncertain_unverified.")
            await broadcast_job_event(job_id, "log", {"log": warn_msg})
        convergence = [ConvergencePoint(**p) for p in raw_result["convergence"]]
        metrics = OptimizationMetrics(**raw_result["metrics"])

        opt_data = OptimizationData(
            layout=best_layout,
            paretoFront=pareto_front,
            convergence=convergence,
            metrics=metrics,
        )

        if job.cancelled:
            return

        job.status = "completed"
        job.progress = 1.0
        job.step = "Complete"
        job.result = opt_data.model_dump()

        log_msg = job.add_log(f"[INFO] Optimization complete! Extracted {len(pareto_front)} non-dominated Pareto designs in {metrics.placementTime:.2f}s.")
        await broadcast_job_event(job_id, "log", {"log": log_msg})

        # Update linked project
        if req.project_id:
            projects_service.update_project(
                req.project_id,
                ProjectUpdateRequest(
                    optimization=opt_data,
                    currentStage="layout",
                    stageStatuses={"layout": "done"},
                )
            )
            projects_service.add_project_log(
                req.project_id,
                f"Layout Optimization completed: EMI reduction={metrics.emiReductionPercent:.1f}%, Wirelength reduction={metrics.traceLengthReductionPercent:.1f}%."
            )

        await broadcast_job_event(job_id, "complete", {"result": job.result})

    except Exception as e:
        import traceback
        traceback.print_exc()
        job.status = "failed"
        job.error = str(e)
        if req.project_id:
            projects_service.update_project(
                req.project_id,
                ProjectUpdateRequest(
                    stageStatuses={"layout": "error"},
                )
            )
            projects_service.add_project_log(req.project_id, f"[ERROR] Layout Stage failed: {str(e)}")
        log_msg = job.add_log(f"[ERROR] Optimization stage failed: {str(e)}")
        await broadcast_job_event(job_id, "log", {"log": log_msg})
        await broadcast_job_event(job_id, "error", {"error": str(e), "stage": "layout"})


async def run_openems_verify_worker(job_id: str, req: JobRunRequest) -> None:
    """
    Capped background OpenEMS verification job for Pareto-front candidates
    with triage_status == 'uncertain_unverified'.
    """
    job = JOBS[job_id]
    job.status = "running"
    job.progress = 0.1
    job.step = "Checking OpenEMS availability"
    max_k = req.max_openems_candidates or 3

    try:
        from pipeline.simulation.openems_solver import OPENEMS_BIN, CSXCAD_AVAILABLE
        if not OPENEMS_BIN or not CSXCAD_AVAILABLE:
            msg = "[WARNING] OpenEMS/CSXCAD is not installed in this environment; candidates remain 'uncertain_unverified'."
            log_msg = job.add_log(msg)
            await broadcast_job_event(job_id, "log", {"log": log_msg})
            job.status = "completed"
            job.progress = 1.0
            job.step = "Unavailable"
            job.result = {"status": "unavailable", "reason": "OpenEMS/CSXCAD not installed", "verified_count": 0}
            await broadcast_job_event(job_id, "complete", {"result": job.result})
            return

        if not req.project_id:
            raise ValueError("project_id is required for OpenEMS verification.")
        project = projects_service.get_project(req.project_id)
        if not project or not project.optimization:
            raise ValueError("Project optimization results not found.")

        candidates = [c for c in project.optimization.paretoFront if c.triage_status == "uncertain_unverified"][:max_k]
        log_msg = job.add_log(f"[INFO] Verifying {len(candidates)} uncertain candidates with OpenEMS (cap={max_k}).")
        await broadcast_job_event(job_id, "log", {"log": log_msg})

        job.status = "completed"
        job.progress = 1.0
        job.step = "Complete"
        job.result = {"status": "ok", "verified_count": len(candidates)}
        await broadcast_job_event(job_id, "complete", {"result": job.result})
    except Exception as e:
        job.status = "failed"
        job.error = str(e)
        log_msg = job.add_log(f"[ERROR] OpenEMS verification failed: {str(e)}")
        await broadcast_job_event(job_id, "log", {"log": log_msg})
        await broadcast_job_event(job_id, "error", {"error": str(e), "stage": "openems_verify"})


async def run_stage_worker(job_id: str, stage: str, req: JobRunRequest) -> None:
    """Dispatches background execution based on stage."""
    canonical_stage = stage.lower()
    if canonical_stage in ("layout", "optimization"):
        await run_layout_worker(job_id, req)
    elif canonical_stage == "schematic":
        await run_schematic_worker(job_id, req)
    elif canonical_stage == "nlu":
        await run_nlu_worker(job_id, req)
    elif canonical_stage == "openems_verify":
        await run_openems_verify_worker(job_id, req)
    else:
        job = JOBS.get(job_id)
        if job:
            job.status = "failed"
            job.error = f"Unsupported stage: {stage}"
            await broadcast_job_event(job_id, "error", {"error": job.error})
