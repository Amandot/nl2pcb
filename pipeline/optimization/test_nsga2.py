"""
Unit & Integration Tests for Phase 6 NSGA-II Optimization Engine and Backend API.
Validates:
  1. FitnessVector Pareto dominance and objective calculation.
  2. Population initialization with GNN proposal and operators.
  3. NSGA-II generation loop convergence and Pareto front extraction.
  4. Exact alignment with frontend TypeScript types (OptimizationPoint[], OptimizationData).
  5. FastAPI backend POST /api/optimize/run and GET /api/optimize/status/{job_id}.
"""

import json
from pathlib import Path
import numpy as np
from fastapi.testclient import TestClient

from pipeline.topologies.base import CircuitSpec
from pipeline.optimization.objectives import FitnessVector, evaluate_population_objectives
from pipeline.optimization.operators import (
    initialize_population,
    crossover_layouts,
    mutate_layout,
    repair_clearances
)
from pipeline.optimization.nsga2 import NSGA2Optimizer
from backend.main import app


def test_fitness_vector_dominance():
    print("\n--- TEST 1: FitnessVector Pareto Dominance ---")
    # A dominates B if all objectives of A <= B and at least one strictly <
    # Objectives: [emi, trace_length, board_area, gnn_inverted] (minimized)
    v1 = FitnessVector(emi_score=50.0, trace_length_mm=100.0, board_area_mm2=1000.0, gnn_score=80.0)
    v2 = FitnessVector(emi_score=60.0, trace_length_mm=120.0, board_area_mm2=1200.0, gnn_score=70.0)
    v_tradeoff = FitnessVector(emi_score=45.0, trace_length_mm=130.0, board_area_mm2=1100.0, gnn_score=75.0)

    assert v1.dominates(v2), "Expected v1 to dominate v2"
    assert not v2.dominates(v1), "Expected v2 not to dominate v1"
    assert not v1.dominates(v_tradeoff), "Expected non-dominance in trade-off"
    assert not v_tradeoff.dominates(v1), "Expected non-dominance in trade-off"
    print("[+] Test 1 Passed: Pareto dominance logic verified.")


def test_operators_and_population_init():
    print("\n--- TEST 2: GNN Population Initialization & Mutation ---")
    circuit_file = Path("data/circuits/buck_001.json")
    with open(circuit_file, "r") as f:
        c_dict = json.load(f)
    spec = CircuitSpec.from_dict(c_dict)

    # Initialize population of 12
    pop = initialize_population(spec, pop_size=12, seed=42)
    assert len(pop) == 12
    print(f"[+] Initialized population of {len(pop)} candidates.")

    # Mutate layout
    mutated = mutate_layout(pop[0], spec, gnn_guidance=pop[0], mutation_rate=0.5)
    assert len(mutated) == len(pop[0])
    for ref, pos in mutated.items():
        assert 0.0 <= pos["x"] <= spec.board_width_mm
        assert 0.0 <= pos["y"] <= spec.board_height_mm
    print("[+] Test 2 Passed: Population initialization and mutation verified.")


def test_nsga2_optimization_run():
    print("\n--- TEST 3: NSGA-II Optimization Loop & Pareto Front Output ---")
    circuit_file = Path("data/circuits/buck_001.json")
    with open(circuit_file, "r") as f:
        c_dict = json.load(f)
    spec = CircuitSpec.from_dict(c_dict)

    progress_events = []
    def on_progress(event):
        progress_events.append(event)

    # Run quick 3-generation test with population 16
    optimizer = NSGA2Optimizer(
        circuit_spec=spec,
        pop_size=16,
        generations=3,
        seed=42
    )
    result = optimizer.optimize(progress_callback=on_progress)

    # Verify output structure matches frontend OptimizationData
    assert "layout" in result
    assert "paretoFront" in result
    assert "convergence" in result
    assert "metrics" in result

    # Check convergence points: { generation: number, fitness: number }
    convergence = result["convergence"]
    assert len(convergence) == 3
    for pt in convergence:
        assert "generation" in pt and "fitness" in pt
    print(f"[+] Convergence History: {convergence}")

    # Check pareto front: OptimizationPoint[]
    pareto_front = result["paretoFront"]
    assert len(pareto_front) >= 1
    sample_pt = pareto_front[0]
    for key in ["id", "emiScore", "boardArea", "traceLength", "fitness", "layout"]:
        assert key in sample_pt, f"Missing key {key} in OptimizationPoint"

    print(f"[+] Discovered Pareto Front with {len(pareto_front)} non-dominated layouts.")
    print(f"    • Best Composite Fitness: {sample_pt['fitness']}")
    print(f"    • EMI Score: {sample_pt['emiScore']} | Trace Length: {sample_pt['traceLength']} mm")

    # Check PCBLayout
    best_layout = result["layout"]
    assert "width" in best_layout and "height" in best_layout and "components" in best_layout
    assert len(best_layout["components"]) == len(spec.components)
    assert "rawKicadPcb" in best_layout
    print("[+] Test 3 Passed: NSGA-II loop and frontend data structures verified.")


def test_fastapi_endpoints():
    print("\n--- TEST 4: FastAPI POST /api/optimize/run & GET /api/optimize/status ---")
    client = TestClient(app)

    # 1. Spawn optimization job
    response = client.post("/api/optimize/run", json={
        "circuit_id": "buck_001",
        "generations": 2,
        "pop_size": 8,
        "seed": 42
    })
    assert response.status_code == 200, f"Error: {response.text}"
    data = response.json()
    assert "job_id" in data
    assert data["status"] == "pending"
    job_id = data["job_id"]
    print(f"[+] Started optimization job: {job_id}")

    # 2. Check status
    status_resp = client.get(f"/api/optimize/status/{job_id}")
    assert status_resp.status_code == 200
    job_status = status_resp.json()
    assert job_status["job_id"] == job_id
    assert job_status["status"] in ("pending", "running", "completed")
    print(f"[+] Job status verified: {job_status['status']}")
    print("[+] Test 4 Passed: FastAPI optimization endpoints verified.")


if __name__ == "__main__":
    test_fitness_vector_dominance()
    test_operators_and_population_init()
    test_nsga2_optimization_run()
    test_fastapi_endpoints()
    print("\n=======================================================")
    print("   [+] ALL PHASE 6 NSGA-II OPTIMIZER TESTS PASSED!    ")
    print("=======================================================")
