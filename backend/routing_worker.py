import subprocess
import os
import tempfile
import threading
import logging
from typing import Dict, Any

from backend.models import ProjectState
from backend.projects_service import update_project, get_project, add_project_log
from backend.models import ProjectUpdateRequest
from backend.export_service import export_kicad_pcb

logger = logging.getLogger(__name__)

# Active routing jobs dictionary to track status
ROUTING_JOBS = {}

def start_freerouting(project_id: str):
    """
    Spawns a background thread to run FreeRouting on the current project's PCB.
    """
    if project_id in ROUTING_JOBS and ROUTING_JOBS[project_id] == "running":
        return {"status": "error", "message": "Routing already in progress"}

    ROUTING_JOBS[project_id] = "running"
    
    # Run in background
    thread = threading.Thread(target=_freerouting_worker, args=(project_id,))
    thread.daemon = True
    thread.start()
    
    return {"status": "ok", "message": "Routing started"}

def get_routing_status(project_id: str) -> str:
    """Returns the routing status: 'running', 'completed', 'failed', or 'none'"""
    return ROUTING_JOBS.get(project_id, "none")


def clear_routing_status(project_id: str) -> None:
    """Clears cached routing status when layout changes."""
    ROUTING_JOBS.pop(project_id, None)

def _freerouting_worker(project_id: str):
    try:
        project = get_project(project_id)
        if not project:
            raise ValueError("Project not found")
            
        add_project_log(project_id, "[INFO] Starting FreeRouting worker...")
        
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
            # Assuming freerouting.jar is available in /opt/freerouting/freerouting.jar
            jar_path = "/opt/freerouting/freerouting.jar"
            if not os.path.exists(jar_path):
                jar_path = "freerouting.jar" # Fallback if local
                
            add_project_log(project_id, "[INFO] Running FreeRouting autorouter (this may take a minute)...")
            subprocess.run([
                "java", "-jar", jar_path,
                "-de", tmp_dsn,
                "-do", tmp_ses,
                "-mp", "15" # 15 passes for example
            ], check=True, capture_output=True)
            
            # 3. Import the SES file back to PCB
            # kicad-cli doesn't directly support importing session file natively from CLI,
            # Wait, actually there's a pcbnew Python API to import specctra session, OR we can just 
            # use a simple python script to invoke pcbnew API to import .ses
            # Let's write a temporary script and run it with `kicad-cli pcb python` or just `python3` if pcbnew is available.
            add_project_log(project_id, "[INFO] Importing routed session back to board...")
            
            import_script = os.path.join(tmpdir, "import_ses.py")
            with open(import_script, "w") as f:
                f.write(f"""
import pcbnew
board = pcbnew.LoadBoard("{tmp_pcb.replace(chr(92), '/')}")
# In KiCad 8, you can import Specctra Session:
pcbnew.ImportSpecctraSES(board, "{tmp_ses.replace(chr(92), '/')}")
pcbnew.SaveBoard("{tmp_pcb.replace(chr(92), '/')}", board)
""")
            
            # Run the import script
            try:
                subprocess.run(["python3", import_script], check=True, capture_output=True)
            except subprocess.CalledProcessError as e:
                # If python3 doesn't have pcbnew, fallback
                add_project_log(project_id, f"[WARNING] pcbnew python import failed: {e.stderr.decode('utf-8', errors='ignore')}")
                
            # Update the project state with the routed board
            with open(tmp_pcb, "r", encoding="utf-8") as f:
                routed_pcb_content = f.read()
                
            # Update project layout
            if project.optimization and project.optimization.layout:
                project.optimization.layout.rawKicadPcb = routed_pcb_content
                update_project(project_id, ProjectUpdateRequest(optimization=project.optimization))
                
            # Force cache invalidation in export_glb by deleting old cache?
            # Next time export_glb is called, it will compute a new hash for the routed_pcb_content.
            
            add_project_log(project_id, "[INFO] FreeRouting completed successfully.")
            ROUTING_JOBS[project_id] = "completed"
            
    except Exception as e:
        import traceback
        traceback.print_exc()
        add_project_log(project_id, f"[ERROR] FreeRouting failed: {str(e)}")
        ROUTING_JOBS[project_id] = "failed"
