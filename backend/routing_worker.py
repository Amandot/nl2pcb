import subprocess
import os
import shutil
import tempfile
import threading
import logging
from typing import Dict, Any, Optional

from backend.models import ProjectState
from backend.projects_service import update_project, get_project, add_project_log
from backend.models import ProjectUpdateRequest
from backend.export_service import export_kicad_pcb

logger = logging.getLogger(__name__)

# Active routing jobs dictionary to track status and error messages
ROUTING_JOBS: Dict[str, str] = {}
ROUTING_ERRORS: Dict[str, Optional[str]] = {}

def start_freerouting(project_id: str):
    """
    Spawns a background thread to run FreeRouting on the current project's PCB.
    """
    if project_id in ROUTING_JOBS and ROUTING_JOBS[project_id] == "running":
        return {"status": "error", "message": "Routing already in progress"}

    ROUTING_JOBS[project_id] = "running"
    ROUTING_ERRORS.pop(project_id, None)
    
    # Run in background
    thread = threading.Thread(target=_freerouting_worker, args=(project_id,))
    thread.daemon = True
    thread.start()
    
    return {"status": "ok", "message": "Routing started"}

def get_routing_status(project_id: str) -> str:
    """Returns the routing status: 'running', 'completed', 'failed', or 'none'"""
    return ROUTING_JOBS.get(project_id, "none")


def get_routing_error(project_id: str) -> Optional[str]:
    """Returns the last routing error message if failed."""
    return ROUTING_ERRORS.get(project_id)


def clear_routing_status(project_id: str) -> None:
    """Clears cached routing status when layout changes."""
    ROUTING_JOBS.pop(project_id, None)
    ROUTING_ERRORS.pop(project_id, None)

def _freerouting_worker(project_id: str):
    try:
        project = get_project(project_id)
        if not project:
            raise ValueError("Project not found")
            
        add_project_log(project_id, "[INFO] Starting FreeRouting worker...")
        
        # Verify required external tools up front
        if not shutil.which("kicad-cli"):
            raise RuntimeError("kicad-cli is not installed or not on PATH.")
        if not shutil.which("java"):
            raise RuntimeError("Java runtime is not installed or not on PATH (required for FreeRouting).")

        jar_path = "/opt/freerouting/freerouting.jar"
        if not os.path.exists(jar_path):
            jar_path = os.path.join(os.path.dirname(__file__), "freerouting.jar")
        if not os.path.exists(jar_path):
            jar_path = "freerouting.jar"
        if not os.path.exists(jar_path):
            raise RuntimeError("freerouting.jar not found.")

        # 1. Export PCB and then to Specctra DSN
        pcb_content, _, _ = export_kicad_pcb(project)

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_pcb = os.path.join(tmpdir, "board.kicad_pcb")
            tmp_dsn = os.path.join(tmpdir, "board.dsn")
            tmp_ses = os.path.join(tmpdir, "board.ses")

            with open(tmp_pcb, "w", encoding="utf-8") as f:
                f.write(pcb_content)

            # Convert PCB to DSN
            add_project_log(project_id, "[INFO] Exporting to Specctra DSN...")
            subprocess.run([
                "kicad-cli", "pcb", "export", "specctra",
                "--output", tmp_dsn,
                tmp_pcb
            ], check=True, capture_output=True)

            # 2. Run FreeRouting headless
            add_project_log(project_id, "[INFO] Running FreeRouting autorouter (this may take a minute)...")
            subprocess.run([
                "java", "-jar", jar_path,
                "-de", tmp_dsn,
                "-do", tmp_ses,
                "-mp", "15"
            ], check=True, capture_output=True)

            if not os.path.exists(tmp_ses):
                raise RuntimeError("FreeRouting did not produce a Specctra session (.ses) file.")

            # 3. Import the SES file back to PCB via pcbnew
            add_project_log(project_id, "[INFO] Importing routed session back to board...")

            import_script = os.path.join(tmpdir, "import_ses.py")
            with open(import_script, "w", encoding="utf-8") as f:
                f.write(f"""
import pcbnew
board = pcbnew.LoadBoard("{tmp_pcb.replace(chr(92), '/')}")
pcbnew.ImportSpecctraSES(board, "{tmp_ses.replace(chr(92), '/')}")
pcbnew.SaveBoard("{tmp_pcb.replace(chr(92), '/')}", board)
""")

            python_bin = shutil.which("python3") or shutil.which("python") or "python3"
            try:
                subprocess.run([python_bin, import_script], check=True, capture_output=True)
            except (subprocess.CalledProcessError, FileNotFoundError) as e:
                stderr_msg = e.stderr.decode("utf-8", errors="ignore") if hasattr(e, "stderr") and e.stderr else str(e)
                raise RuntimeError(f"pcbnew Specctra SES import failed: {stderr_msg}") from e

            # Update the project state with the routed board
            with open(tmp_pcb, "r", encoding="utf-8") as f:
                routed_pcb_content = f.read()

            if project.optimization and project.optimization.layout:
                project.optimization.layout.rawKicadPcb = routed_pcb_content
                update_project(project_id, ProjectUpdateRequest(optimization=project.optimization))

            add_project_log(project_id, "[INFO] FreeRouting completed successfully.")
            ROUTING_JOBS[project_id] = "completed"

    except Exception as e:
        import traceback
        traceback.print_exc()
        err_str = str(e)
        add_project_log(project_id, f"[ERROR] FreeRouting failed: {err_str}")
        ROUTING_ERRORS[project_id] = err_str
        ROUTING_JOBS[project_id] = "failed"
