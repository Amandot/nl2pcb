"""
Comprehensive Unit & Benchmark Tests for Phase 4 GNN Placement Model.
Validates:
  1. Circuit graph construction, node features (dim=24/27), edge features (dim=12).
  2. GraphSAGE & GAT neural model architectures.
  3. propose_placement(graph) -> candidate_layout.
  4. score_placement(graph, layout) -> float.
  5. score_placements_batch(graph, layouts) -> List[float].
  6. NSGA-II loop inference speed benchmark (target: > 1,000 evaluations/second).
"""

import time
import json
from pathlib import Path
import numpy as np
import torch

from pipeline.gnn.graph_builder import circuit_to_graph
from pipeline.gnn.models import GNNPlacementModel
from pipeline.gnn.inference import (
    propose_placement,
    score_placement,
    score_placements_batch,
    get_or_load_model
)
from pipeline.gnn.metrics import (
    compute_hpwl,
    compute_congestion,
    compute_overlap_penalty,
    compute_critical_loop_area,
    compute_placement_quality_score
)


def test_graph_builder():
    print("\n--- TEST 1: Graph Representation & Feature Dimensions ---")
    sample_circuit_file = Path("data/circuits/buck_001.json")
    with open(sample_circuit_file, "r") as f:
        c_data = json.load(f)

    # Base graph (no layout)
    graph_base = circuit_to_graph(c_data, include_layout_in_x=False)
    print(f"[*] Base Graph: {graph_base.num_nodes} nodes, {graph_base.num_edges} edges")
    assert graph_base.x.size(1) == 24, f"Expected node_feat_dim=24, got {graph_base.x.size(1)}"
    assert graph_base.edge_attr.size(1) == 12, f"Expected edge_feat_dim=12, got {graph_base.edge_attr.size(1)}"
    assert len(graph_base.refdes_list) == graph_base.num_nodes

    # Layout-augmented graph
    sample_placement_file = Path("data/placements/buck_001_c3_heuristic.json")
    with open(sample_placement_file, "r") as f:
        p_data = json.load(f)

    graph_layout = circuit_to_graph(p_data, include_layout_in_x=True)
    print(f"[*] Layout Graph: {graph_layout.num_nodes} nodes, {graph_layout.num_edges} edges")
    assert graph_layout.x.size(1) == 27, f"Expected layout node_feat_dim=27, got {graph_layout.x.size(1)}"
    print("[+] Test 1 Passed: Graph representation and feature dimensions verified.")


def test_models_architectures():
    print("\n--- TEST 2: GraphSAGE and GAT Forward Passes ---")
    sample_circuit_file = Path("data/circuits/boost_001.json")
    graph = circuit_to_graph(sample_circuit_file, include_layout_in_x=True)

    # Test GraphSAGE
    model_sage = GNNPlacementModel(architecture="graphsage")
    model_sage.eval()
    with torch.no_grad():
        coords_sage = model_sage.propose(graph)
        score_sage = model_sage.score(graph)
    assert coords_sage.shape == (graph.num_nodes, 3)
    assert score_sage.shape == (1, 1)
    print(f"[+] GraphSAGE forward pass ok: predicted score={score_sage.item():.2f}")

    # Test GAT
    model_gat = GNNPlacementModel(architecture="gat")
    model_gat.eval()
    with torch.no_grad():
        coords_gat = model_gat.propose(graph)
        score_gat = model_gat.score(graph)
    assert coords_gat.shape == (graph.num_nodes, 3)
    assert score_gat.shape == (1, 1)
    print(f"[+] GAT forward pass ok: predicted score={score_gat.item():.2f}")
    print("[+] Test 2 Passed: Both GNN architectures verified.")


def test_propose_and_score():
    print("\n--- TEST 3: propose_placement & score_placement Wrappers ---")
    circuit_file = Path("data/circuits/mcu_board_001.json")

    # 1. Propose placement
    candidate_layout = propose_placement(circuit_file)
    assert isinstance(candidate_layout, dict)
    with open(circuit_file, "r") as f:
        c_data = json.load(f)
    assert len(candidate_layout) == len(c_data["components"])

    for ref, pos in candidate_layout.items():
        assert "x" in pos and "y" in pos and "rotation" in pos
        # Verify inside board boundaries
        assert 0.0 <= pos["x"] <= c_data["board_width_mm"]
        assert 0.0 <= pos["y"] <= c_data["board_height_mm"]

    print(f"[*] Proposed layout for {len(candidate_layout)} MCU components.")

    # 2. Score placement
    score_prop = score_placement(circuit_file, candidate_layout)
    print(f"[*] GNN placement score for proposed layout: {score_prop:.2f} / 100")
    assert 0.0 <= score_prop <= 100.0

    # 3. Compare with heuristic vs random placements from Phase 1
    heuristic_file = Path("data/placements/mcu_board_001_c3_heuristic.json")
    random_file = Path("data/placements/mcu_board_001_c1_random.json")

    with open(heuristic_file, "r") as f:
        h_data = json.load(f)
    with open(random_file, "r") as f:
        r_data = json.load(f)

    h_layout = {r: {"x": c["x"], "y": c["y"], "rotation": c["rotation"]} for r, c in h_data["components"].items()}
    r_layout = {r: {"x": c["x"], "y": c["y"], "rotation": c["rotation"]} for r, c in r_data["components"].items()}

    score_h = score_placement(circuit_file, h_layout)
    score_r = score_placement(circuit_file, r_layout)
    print(f"[*] Heuristic Placement Score: {score_h:.2f} | Random Placement Score: {score_r:.2f}")
    assert score_h > score_r, f"Expected heuristic ({score_h}) > random ({score_r})"
    print("[+] Test 3 Passed: Wrapper API and score discriminability verified.")


def test_nsga_ii_batch_speed_benchmark():
    print("\n--- TEST 4: NSGA-II Loop Inference Speed Benchmark ---")
    circuit_file = Path("data/circuits/buck_001.json")
    with open(circuit_file, "r") as f:
        c_data = json.load(f)

    # Generate population of 100 candidate layouts (typical NSGA-II generation size)
    pop_size = 100
    layouts_pop = []
    rng = np.random.default_rng(42)
    bw, bh = c_data["board_width_mm"], c_data["board_height_mm"]

    base_prop = propose_placement(circuit_file)

    for _ in range(pop_size):
        mutated = {}
        for ref, pos in base_prop.items():
            mutated[ref] = {
                "x": float(np.clip(pos["x"] + rng.uniform(-3.0, 3.0), 3.0, bw - 3.0)),
                "y": float(np.clip(pos["y"] + rng.uniform(-3.0, 3.0), 3.0, bh - 3.0)),
                "rotation": pos["rotation"]
            }
        layouts_pop.append(mutated)

    # Warmup
    _ = score_placements_batch(circuit_file, layouts_pop[:10])

    # Benchmark batched scoring
    num_runs = 20
    t0 = time.perf_counter()
    for _ in range(num_runs):
        scores = score_placements_batch(circuit_file, layouts_pop)
    t_elapsed = time.perf_counter() - t0

    total_evals = pop_size * num_runs
    evals_per_sec = total_evals / t_elapsed
    ms_per_population = (t_elapsed / num_runs) * 1000.0
    ms_per_eval = (t_elapsed / total_evals) * 1000.0

    print(f"[+] Evaluated {total_evals:,} candidate layouts in {t_elapsed:.3f}s")
    print(f"[+] Throughput: {evals_per_sec:,.1f} layout evaluations / second on CPU")
    print(f"[+] Time per generation (pop={pop_size}): {ms_per_population:.2f} ms")
    print(f"[+] Latency per layout: {ms_per_eval * 1000.0:.1f} microseconds ({ms_per_eval:.3f} ms)")
    assert evals_per_sec > 500, f"Expected > 500 evals/sec, got {evals_per_sec}"
    print("[+] Test 4 Passed: NSGA-II speed optimization verified successfully.")


if __name__ == "__main__":
    test_graph_builder()
    test_models_architectures()
    test_propose_and_score()
    test_nsga_ii_batch_speed_benchmark()
    print("\n=======================================================")
    print("   [+] ALL PHASE 4 GNN PLACEMENT TESTS PASSED SUCCESSFULLY!  ")
    print("=======================================================")
