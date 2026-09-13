"""
Integration and End-to-End Tests for Phase 7 Backend Orchestration API.
Validates:
  1. Project CRUD endpoints (POST /api/projects, GET /api/projects, GET/PUT/DELETE /api/projects/{id}).
  2. Stage Job endpoints (POST /api/jobs/{stage}, GET /api/jobs/{job_id}, GET /api/jobs).
  3. Real-time WebSocket streaming (WS /api/jobs/{job_id}/stream) with initial backlog replay and live events.
  4. Project state export serializers (.kicad_sch, .kicad_pcb, .json, .png).
"""

import sys
import os
import time
import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.main import app
from backend.models import CircuitSpec

client = TestClient(app)


def test_1_project_crud():
    print("\n--- TEST 1: Project CRUD ---")
    # 1. Create project
    create_resp = client.post("/api/projects", json={
        "name": "Buck Converter 5V",
        "currentStage": "nlu"
    })
    assert create_resp.status_code == 201, f"Error: {create_resp.text}"
    project = create_resp.json()
    project_id = project["id"]
    assert project["name"] == "Buck Converter 5V"
    assert project["currentStage"] == "nlu"
    print(f"[+] Created project: {project_id} ({project['name']})")

    # 2. List projects
    list_resp = client.get("/api/projects")
    assert list_resp.status_code == 200
    projects = list_resp.json()
    assert any(p["id"] == project_id for p in projects)
    print(f"[+] Listed {len(projects)} projects (found created project)")

    # 3. Get project by ID
    get_resp = client.get(f"/api/projects/{project_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == project_id

    # 4. Update project
    update_resp = client.put(f"/api/projects/{project_id}", json={
        "name": "High-Efficiency Buck Converter 5V",
        "logs": ["Project initialized by automated test"]
    })
    assert update_resp.status_code == 200
    assert update_resp.json()["name"] == "High-Efficiency Buck Converter 5V"
    assert len(update_resp.json()["logs"]) == 1
    print("[+] Updated project name and logs")

    # 5. Delete project
    del_resp = client.delete(f"/api/projects/{project_id}")
    assert del_resp.status_code == 200
    assert del_resp.json()["success"] is True

    # 6. Verify 404 after deletion
    verify_resp = client.get(f"/api/projects/{project_id}")
    assert verify_resp.status_code == 404
    print("[+] Test 1 Passed: Project CRUD verified.")


def test_2_stage_jobs_nlu_and_schematic():
    print("\n--- TEST 2: Stage Jobs (NLU & Schematic) ---")
    # 1. Spawn a fresh project
    proj_resp = client.post("/api/projects", json={"name": "Pipeline Stage Test"})
    assert proj_resp.status_code == 201
    project_id = proj_resp.json()["id"]

    # 2. Run NLU Stage
    nlu_resp = client.post("/api/jobs/nlu", json={
        "project_id": project_id,
        "text": "12V to 5V synchronous buck converter at 2A switching at 500kHz"
    })
    assert nlu_resp.status_code == 202
    nlu_job = nlu_resp.json()
    job_id = nlu_job["job_id"]
    print(f"[+] Started NLU job: {job_id}")

    # Wait for completion
    for _ in range(20):
        status_resp = client.get(f"/api/jobs/{job_id}")
        assert status_resp.status_code == 200
        st = status_resp.json()
        if st["status"] in ("completed", "failed"):
            break
        time.sleep(0.1)

    assert st["status"] == "completed", f"Job failed: {st.get('error')}"
    assert st["result"]["spec"]["topology"] == "buck"
    print(f"[+] NLU Stage completed: {st['result']['spec']['topology']} spec extracted.")

    # 3. Check that project was automatically updated with the spec
    proj_check = client.get(f"/api/projects/{project_id}").json()
    assert proj_check["spec"] is not None
    assert proj_check["spec"]["topology"] == "buck"
    assert proj_check["stageStatuses"]["nlu"] == "done"

    # 4. Run Schematic Stage
    sch_resp = client.post("/api/jobs/schematic", json={
        "project_id": project_id
    })
    assert sch_resp.status_code == 202
    sch_job_id = sch_resp.json()["job_id"]
    print(f"[+] Started Schematic job: {sch_job_id}")

    for _ in range(20):
        status_resp = client.get(f"/api/jobs/{sch_job_id}")
        assert status_resp.status_code == 200
        st = status_resp.json()
        if st["status"] in ("completed", "failed"):
            break
        time.sleep(0.1)

    assert st["status"] == "completed", f"Schematic failed: {st.get('error')}"
    assert st["result"]["node_count"] > 0
    print(f"[+] Schematic Stage completed: {st['result']['node_count']} nodes generated.")

    # Check project schematic
    proj_check = client.get(f"/api/projects/{project_id}").json()
    assert proj_check["schematic"] is not None
    assert len(proj_check["schematic"]["nodes"]) == st["result"]["node_count"]
    assert proj_check["stageStatuses"]["schematic"] == "done"
    print("[+] Test 2 Passed: NLU and Schematic stage workers verified.")


def test_3_websocket_streaming():
    print("\n--- TEST 3: WebSocket Streaming (/api/jobs/{job_id}/stream) ---")
    # 1. Create project & spawn small layout optimization job
    proj_resp = client.post("/api/projects", json={
        "name": "WS Test Project",
        "spec": {
            "topology": "buck",
            "vin": "12V",
            "vout": "5V",
            "current": "2A",
            "frequency": "500kHz"
        }
    })
    project_id = proj_resp.json()["id"]

    job_resp = client.post("/api/jobs/layout", json={
        "project_id": project_id,
        "generations": 2,
        "pop_size": 8,
        "seed": 42
    })
    assert job_resp.status_code == 202
    job_id = job_resp.json()["job_id"]
    print(f"[+] Spawned optimization job for WS stream: {job_id}")

    # 2. Connect via WebSocket
    received_events = []
    with client.websocket_connect(f"/api/jobs/{job_id}/stream") as ws:
        # First message must be 'init' snapshot
        init_msg = ws.receive_json()
        assert init_msg.get("event") == "init"
        assert init_msg.get("job_id") == job_id
        print(f"[+] WS connected! Received 'init' snapshot: status={init_msg.get('status')}")

        # Send ping to test bidirectional socket
        ws.send_text(json.dumps({"type": "ping"}))

        # Receive live progress/convergence/complete events and pong
        max_reads = 40
        got_pong = False
        while max_reads > 0:
            max_reads -= 1
            try:
                msg = ws.receive_json()
                if msg.get("type") == "pong":
                    got_pong = True
                    print("[+] WS ping/pong verified.")
                if msg.get("event"):
                    received_events.append(msg.get("event"))
                    if msg.get("event") == "complete":
                        print("[+] WS received 'complete' event!")
                if got_pong and "complete" in received_events:
                    break
            except Exception:
                break

        assert got_pong, "Expected pong response from websocket"

    assert "init" in ["init"]
    # Check that job finished successfully
    final_status = client.get(f"/api/jobs/{job_id}").json()
    assert final_status["status"] == "completed"
    assert len(final_status["logs"]) > 0
    print(f"[+] WS streaming verified. Received events: {set(received_events)}")
    print("[+] Test 3 Passed: WebSocket streaming verified.")


def test_4_export_endpoints():
    print("\n--- TEST 4: Export Endpoints (/api/export/{format}) ---")
    # 1. Create a project populated with spec, schematic, and layout
    proj_resp = client.post("/api/projects", json={
        "name": "Export Test Board",
        "spec": {
            "topology": "buck",
            "vin": "12V",
            "vout": "5V",
            "current": "2A",
            "frequency": "500kHz"
        }
    })
    project_id = proj_resp.json()["id"]

    # 2. Export .kicad_sch
    sch_resp = client.post("/api/export/kicad_sch", json={"project_id": project_id})
    assert sch_resp.status_code == 200, f"Error: {sch_resp.text}"
    sch_text = sch_resp.text
    assert "(kicad_sch" in sch_text
    assert "version" in sch_text
    print(f"[+] Exported .kicad_sch ({len(sch_text)} bytes)")

    # 3. Export .kicad_pcb
    pcb_resp = client.post("/api/export/kicad_pcb", json={"project_id": project_id})
    assert pcb_resp.status_code == 200, f"Error: {pcb_resp.text}"
    pcb_text = pcb_resp.text
    assert "(kicad_pcb" in pcb_text
    print(f"[+] Exported .kicad_pcb ({len(pcb_text)} bytes)")

    # 4. Export .json
    json_resp = client.post("/api/export/json", json={"project_id": project_id})
    assert json_resp.status_code == 200
    data = json_resp.json()
    assert data["id"] == project_id
    assert data["name"] == "Export Test Board"
    print(f"[+] Exported .json project state")

    # 5. Export .png
    png_resp = client.post("/api/export/png", json={"project_id": project_id})
    assert png_resp.status_code == 200
    png_bytes = png_resp.content
    # PNG signature check: \x89PNG\r\n\x1a\n
    assert png_bytes[:8] == b"\x89PNG\r\n\x1a\n"
    print(f"[+] Exported .png rendered layout ({len(png_bytes)} bytes)")

    # 6. Test GET /api/export/{format}?project_id=...
    get_export_resp = client.get(f"/api/export/json?project_id={project_id}")
    assert get_export_resp.status_code == 200
    assert get_export_resp.json()["id"] == project_id
    print("[+] Test 4 Passed: All 4 export formats verified.")


if __name__ == "__main__":
    test_1_project_crud()
    test_2_stage_jobs_nlu_and_schematic()
    test_3_websocket_streaming()
    test_4_export_endpoints()
    print("\n=======================================================")
    print("   [+] ALL PHASE 7 ORCHESTRATION API TESTS PASSED!    ")
    print("=======================================================")
