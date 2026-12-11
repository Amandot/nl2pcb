"""
Projects Service for NL2PCB (Phase 7).
Provides disk persistence and CRUD operations for projects,
mirroring the frontend ProjectState in src/lib/types.ts and src/lib/store.ts.
"""

import os
import json
import uuid
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Any

from backend.models import (
    ProjectState,
    ProjectCreateRequest,
    ProjectUpdateRequest,
    CircuitSpec,
    SchematicGraph,
    OptimizationData,
)

PROJECTS_DIR = Path(__file__).resolve().parent / "data" / "projects"
PROJECTS_DIR.mkdir(parents=True, exist_ok=True)

# In-memory registry cached from disk, guarded by re-entrant lock
_PROJECTS: Dict[str, ProjectState] = {}
_PROJECTS_LOCK = threading.RLock()


def _current_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def _save_to_disk(project: ProjectState) -> None:
    file_path = PROJECTS_DIR / f"{project.id}.json"
    payload = json.dumps(project.model_dump(), indent=2)
    with _PROJECTS_LOCK:
        fd, tmp_path = tempfile.mkstemp(
            dir=str(PROJECTS_DIR), prefix=f".{project.id}_", suffix=".tmp"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, file_path)
        except Exception:
            try:
                if os.path.exists(tmp_path):
                    os.unlink(tmp_path)
            except OSError:
                pass
            raise


def _load_from_disk() -> None:
    global _PROJECTS
    for file_path in PROJECTS_DIR.glob("*.json"):
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                project = ProjectState(**data)
                _PROJECTS[project.id] = project
        except Exception as e:
            print(f"[!] Warning: Failed to load project file {file_path}: {e}")

    # Seed default project if empty
    if not _PROJECTS:
        default_p = ProjectState(
            id="default-project",
            name="Untitled Project",
            spec=None,
            schematic=None,
            optimization=None,
            currentStage="nlu",
            stageStatuses={
                "nlu": "pending",
                "schematic": "pending",
                "layout": "pending",
            },
            logs=[],
            createdAt=_current_timestamp(),
            updatedAt=_current_timestamp(),
        )
        _PROJECTS[default_p.id] = default_p
        _save_to_disk(default_p)


# Initialize on import
_load_from_disk()


def list_projects() -> List[ProjectState]:
    """Returns all projects ordered by updatedAt descending."""
    with _PROJECTS_LOCK:
        return sorted(
            _PROJECTS.values(),
            key=lambda p: p.updatedAt or "",
            reverse=True
        )


def get_project(project_id: str) -> Optional[ProjectState]:
    """Retrieves a project by ID."""
    with _PROJECTS_LOCK:
        return _PROJECTS.get(project_id)


def create_project(req: ProjectCreateRequest) -> ProjectState:
    """Creates a new project and persists to disk."""
    with _PROJECTS_LOCK:
        pid = req.id if req.id else str(uuid.uuid4())
        now = _current_timestamp()

        stage_statuses = req.stageStatuses or {
            "nlu": "pending",
            "schematic": "pending",
            "layout": "pending",
        }

        project = ProjectState(
            id=pid,
            name=req.name or "Untitled Project",
            spec=req.spec,
            schematic=req.schematic,
            optimization=req.optimization,
            currentStage=req.currentStage or "nlu",
            stageStatuses=stage_statuses,
            logs=req.logs or [],
            createdAt=now,
            updatedAt=now,
        )
        _PROJECTS[pid] = project
        _save_to_disk(project)
        return project


def update_project(project_id: str, req: ProjectUpdateRequest) -> Optional[ProjectState]:
    """Updates an existing project with partial fields."""
    with _PROJECTS_LOCK:
        project = _PROJECTS.get(project_id)
        if not project:
            return None

        if req.name is not None:
            project.name = req.name
        if req.spec is not None:
            project.spec = req.spec
        if req.schematic is not None:
            project.schematic = req.schematic
        if req.optimization is not None:
            old_layout = project.optimization.layout if project.optimization else None
            new_layout = req.optimization.layout
            if old_layout is not None and new_layout is not None:
                layout_changed = (
                    old_layout.width != new_layout.width
                    or old_layout.height != new_layout.height
                    or old_layout.components != new_layout.components
                )
                if layout_changed and new_layout.rawKicadPcb == old_layout.rawKicadPcb:
                    new_layout.rawKicadPcb = None
                    try:
                        from backend.routing_worker import clear_routing_status
                        clear_routing_status(project_id)
                    except Exception:
                        pass
            project.optimization = req.optimization
        if req.currentStage is not None:
            project.currentStage = req.currentStage
        if req.stageStatuses is not None:
            project.stageStatuses.update(req.stageStatuses)
        if req.logs is not None:
            project.logs = req.logs

        project.updatedAt = _current_timestamp()
        _save_to_disk(project)
        return project


def delete_project(project_id: str) -> bool:
    """Deletes a project from memory and disk."""
    with _PROJECTS_LOCK:
        if project_id not in _PROJECTS:
            return False

        del _PROJECTS[project_id]
        file_path = PROJECTS_DIR / f"{project_id}.json"
        if file_path.exists():
            try:
                file_path.unlink()
            except OSError:
                pass

        # Keep at least one project available if everything was deleted
        if not _PROJECTS:
            default_id = str(uuid.uuid4())
            now = _current_timestamp()
            fallback = ProjectState(
                id=default_id,
                name="Untitled Project",
                currentStage="nlu",
                stageStatuses={"nlu": "pending", "schematic": "pending", "layout": "pending"},
                logs=[],
                createdAt=now,
                updatedAt=now,
            )
            _PROJECTS[default_id] = fallback
            _save_to_disk(fallback)

    return True


def add_project_log(project_id: str, message: str) -> None:
    """Appends a timestamped log to the project."""
    project = _PROJECTS.get(project_id)
    if not project:
        return
    now = _current_timestamp()
    entry = f"[{now}] {message}"
    project.logs.append(entry)
    project.updatedAt = now
    _save_to_disk(project)


# =========================================================================
# Reference Circuit Examples Support (Phase 8)
# =========================================================================

EXAMPLES_DIR = Path(__file__).resolve().parent / "data" / "examples"
EXAMPLES_DIR.mkdir(parents=True, exist_ok=True)


def list_examples() -> List[Dict[str, Any]]:
    """Returns metadata for the 5 reference circuit examples."""
    examples = []
    descriptions = {
        "buck": (
            "12V-to-5V Synchronous Buck Converter",
            "High-efficiency step-down DC-DC switching regulator (12V in, 5V out @ 2.5A, 500kHz). Features input decoupling, bootstrap capacitor, and output LC filter."
        ),
        "boost": (
            "5V-to-12V Step-Up Boost Converter",
            "Step-up DC-DC power supply boosting 5V USB/battery to 12V @ 1.2A at 800kHz switching frequency with Schottky diode catch loop."
        ),
        "ldo": (
            "5V-to-3.3V Ultra-Low-Noise LDO Regulator",
            "Linear voltage regulator stepping down 5V to 3.3V @ 0.8A with low dropout voltage and high PSRR for clean analog/RF power rails."
        ),
        "opamp_filter": (
            "2nd-Order Sallen-Key Low-Pass Active Filter",
            "Precision active analog filter with 10kHz cutoff frequency, Butterworth response (Q=0.707), and unity gain."
        ),
        "mcu_board": (
            "RP2040 Minimalist Microcontroller Board",
            "Dual-core ARM Cortex-M0+ system with 12MHz crystal oscillator clock loop, dedicated decoupling capacitors per power pin, and USB Type-C interface."
        ),
    }

    for file_path in EXAMPLES_DIR.glob("*.json"):
        try:
            ex_id = file_path.stem
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            fallback_name, desc = descriptions.get(ex_id, (data.get("name", ex_id), "Reference Circuit Example"))
            spec_data = data.get("spec")
            topology = spec_data.get("topology") if spec_data else ex_id
            examples.append({
                "id": ex_id,
                "name": data.get("name") or fallback_name,
                "topology": topology,
                "description": desc,
                "spec": spec_data,
            })
        except Exception as e:
            print(f"[!] Failed to read example {file_path}: {e}")

    # Fallback to predefined if folder was empty
    if not examples:
        for ex_id, (name, desc) in descriptions.items():
            examples.append({
                "id": ex_id,
                "name": name,
                "topology": ex_id,
                "description": desc,
                "spec": {"topology": ex_id, "vin": 5, "vout": 3.3, "current": 1.0, "frequency": 500000},
            })

    return sorted(examples, key=lambda x: x["id"])


def get_example(example_id: str) -> Optional[ProjectState]:
    """Retrieves full pre-computed ProjectState for a reference example."""
    file_path = EXAMPLES_DIR / f"{example_id}.json"
    if not file_path.exists():
        return None
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return ProjectState(**data)
    except Exception as e:
        print(f"[!] Error loading example {example_id}: {e}")
        return None


def load_example(example_id: str, target_project_id: Optional[str] = None) -> Optional[ProjectState]:
    """Loads a reference example into an existing or new project and persists to disk."""
    example = get_example(example_id)
    if not example:
        return None

    pid = target_project_id if target_project_id else str(uuid.uuid4())
    now = _current_timestamp()

    project = ProjectState(
        id=pid,
        name=example.name,
        spec=example.spec,
        schematic=example.schematic,
        optimization=example.optimization,
        currentStage=example.currentStage,
        stageStatuses=example.stageStatuses,
        logs=example.logs + [f"[{now}] Loaded reference circuit example '{example.name}' into project."],
        createdAt=now,
        updatedAt=now,
    )
    _PROJECTS[pid] = project
    _save_to_disk(project)
    return project

