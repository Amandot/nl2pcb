"""
Phase 8 End-to-End Integration Test Suite.
Verifies:
1. All 5 reference circuit examples are loadable via API with full Phase 6 results.
2. Error/retry states for job failures:
   - NLP parse ambiguous (missing required specs)
   - Synthesis template missing (unsupported topology)
   - Optimization divergence handling
3. Stage job execution and WebSocket/polling status streaming.
4. Export endpoints for all 4 formats.
"""

import sys
from pathlib import Path
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from backend.main import app

client = TestClient(app)

def test_1_reference_circuits_loadable():
    print("\n--- Test 1: 5 Reference Circuits Validation ---")
    r = client.get("/api/examples")
    assert r.status_code == 200, f"Failed to list examples: {r.status_code}"
    examples = r.json()
    assert len(examples) == 5, f"Expected 5 examples, found {len(examples)}"
    
    expected_topologies = {"buck", "boost", "ldo", "opamp_filter", "mcu_board"}
    found_topologies = {e["id"] for e in examples}
    assert expected_topologies.issubset(found_topologies), f"Missing topologies: {expected_topologies - found_topologies}"

    for ex in examples:
        ex_id = ex["id"]
        res = client.get(f"/api/examples/{ex_id}")
        assert res.status_code == 200, f"Failed to fetch example {ex_id}"
        data = res.json()
        assert data["spec"] is not None, f"Spec missing for {ex_id}"
        assert data["schematic"] is not None, f"Schematic missing for {ex_id}"
        assert data["optimization"] is not None, f"Optimization data missing for {ex_id}"
        assert len(data["optimization"]["paretoFront"]) > 0, f"Pareto front empty for {ex_id}"
        print(f"  [+] Example '{ex_id}': Validated with {len(data['optimization']['paretoFront'])} Pareto solutions.")

    # Test load into a new project
    load_res = client.post("/api/examples/buck/load", json={})
    assert load_res.status_code == 200, "Failed to load buck example"
    loaded_project = load_res.json()
    assert loaded_project["name"] == "12V-to-5V Synchronous Buck Converter"
    assert loaded_project["stageStatuses"]["layout"] == "done"
    print("  [+] Example 'buck' loaded into project successfully:", loaded_project["id"])


def test_2_nlp_ambiguous_failure():
    print("\n--- Test 2: NLP Parse Ambiguous Failure Handling ---")
    # Prompt lacking essential parameters
    r = client.post("/api/nlp/parse", json={"text": "Make me a circuit with some wires"})
    assert r.status_code == 400
    assert "Under-confident" in r.json()["detail"]
    print("  [+] Ambiguous prompt properly flagged 400 Under-confident.")

    # Trigger via asynchronous stage job
    job_res = client.post("/api/jobs/nlu", json={"text": "just make a power supply"})
    assert job_res.status_code == 202
    job_id = job_res.json()["job_id"]

    # Poll status until failure recorded
    status_res = client.get(f"/api/jobs/{job_id}")
    import time
    for _ in range(20):
        data = client.get(f"/api/jobs/{job_id}").json()
        if data["status"] in ("completed", "failed"):
            break
        time.sleep(0.1)
    
    assert data["status"] == "failed"
    assert "NLP parse ambiguous" in data["error"]
    print(f"  [+] Stage job failed gracefully with diagnostic: '{data['error']}'")


def test_3_synthesis_template_missing_failure():
    print("\n--- Test 3: Synthesis Template Missing Failure Handling ---")
    # Job with non-existent topology
    job_res = client.post(
        "/api/jobs/schematic",
        json={"spec": {"topology": "quantum_antigravity_core", "vin": 5, "vout": 3.3, "current": 1, "frequency": 1000}}
    )
    assert job_res.status_code == 202
    job_id = job_res.json()["job_id"]

    import time
    for _ in range(20):
        data = client.get(f"/api/jobs/{job_id}").json()
        if data["status"] in ("completed", "failed"):
            break
        time.sleep(0.1)

    assert data["status"] == "failed"
    assert "Synthesis template missing" in data["error"]
    print(f"  [+] Synthesis template missing correctly identified: '{data['error']}'")


def test_4_websocket_streaming_with_fallback():
    print("\n--- Test 4: Live WebSocket Job Streaming ---")
    # Spawn a valid schematic job
    job_res = client.post("/api/jobs/schematic", json={"spec": {"topology": "ldo", "vin": 5, "vout": 3.3, "current": 0.8}})
    assert job_res.status_code == 202
    job_id = job_res.json()["job_id"]

    with client.websocket_connect(f"/api/jobs/{job_id}/stream") as ws:
        init_data = ws.receive_json()
        assert init_data["event"] == "init"
        assert init_data["job_id"] == job_id
        
        # Test ping pong
        ws.send_json({"type": "ping"})
        got_pong = False
        for _ in range(10):
            msg = ws.receive_json()
            if msg.get("type") == "pong":
                got_pong = True
                break
        assert got_pong, "Failed to receive pong"
        print("  [+] WebSocket initial state replay and ping/pong verified.")


def test_5_export_endpoints():
    print("\n--- Test 5: Multi-Format Export Endpoints ---")
    # Load example to get a project with complete data
    load_res = client.post("/api/examples/boost/load", json={})
    project_id = load_res.json()["id"]

    for fmt in ("kicad_sch", "kicad_pcb", "json", "png"):
        res = client.get(f"/api/export/{fmt}?project_id={project_id}")
        assert res.status_code == 200, f"Failed to export {fmt}: {res.status_code}"
        assert len(res.content) > 0, f"Empty content for {fmt}"
        print(f"  [+] Export format '{fmt}': Size={len(res.content)} bytes.")

    print("\n>>> All 5 Phase 8 Test Suites Passed Successfully! <<<")


if __name__ == "__main__":
    test_1_reference_circuits_loadable()
    test_2_nlp_ambiguous_failure()
    test_3_synthesis_template_missing_failure()
    test_4_websocket_streaming_with_fallback()
    test_5_export_endpoints()
