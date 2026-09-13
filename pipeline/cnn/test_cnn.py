"""
Comprehensive Unit, Calibration & Inference Benchmark Tests for Phase 5 CNN Surrogate.
Validates:
  1. LayoutResNet forward pass & multi-task outputs (score, radiation, crosstalk).
  2. MC Dropout epistemic uncertainty estimation.
  3. predict_emi(layout_image) -> score wrapper across different input formats.
  4. predict_emi_batch(layout_images) -> List[float] batched inference.
  5. Calibration & DriftDetector logging and periodic OpenEMS verification.
  6. NSGA-II inference speed benchmark on CPU.
"""

import time
import json
from pathlib import Path
import numpy as np
import torch

from pipeline.cnn.models import LayoutResNet
from pipeline.cnn.calibration import CalibrationTracker, DriftDetector
from pipeline.cnn.inference import (
    predict_emi,
    predict_emi_batch,
    predict_emi_with_uncertainty,
    predict_emi_detailed,
    load_cnn_model,
)
from pipeline.topologies.base import CircuitSpec


def test_model_forward_and_uncertainty():
    print("\n--- TEST 1: Model Forward Pass & Epistemic Uncertainty ---")
    model = load_cnn_model()
    model.eval()

    # Synthetic batch of 2 layout images [2, 4, 256, 256]
    dummy_input = torch.rand(2, 4, 256, 256)
    with torch.no_grad():
        score = model(dummy_input)
        score_all, rad, xtalk = model(dummy_input, return_physical_metrics=True)

    assert score.shape == (2, 1)
    assert rad.shape == (2, 1)
    assert xtalk.shape == (2, 1)
    print(f"[+] Output shapes: score={score.shape}, radiation={rad.shape}, crosstalk={xtalk.shape}")

    # MC Dropout uncertainty
    mean_score, unc = model.predict_with_uncertainty(dummy_input[:1], num_mc_samples=5)
    print(f"[+] Epistemic Uncertainty test: mean={mean_score.item():.2f}, unc_std={unc.item():.3f}")
    assert unc.item() >= 0.0
    print("[+] Test 1 Passed: Forward pass and uncertainty estimation verified.")


def test_predict_emi_wrappers():
    print("\n--- TEST 2: predict_emi & predict_emi_detailed Wrappers ---")
    sample_npy = Path("data/rendered/buck_001_c3_heuristic.npy")
    assert sample_npy.exists(), f"Sample NPY not found: {sample_npy}"

    # 1. Prediction from .npy path
    score_path = predict_emi(sample_npy)
    print(f"[*] predict_emi(Path): {score_path:.2f}")
    assert 0.0 <= score_path <= 100.0

    # 2. Prediction from numpy array
    arr = np.load(sample_npy)
    score_arr = predict_emi(arr)
    print(f"[*] predict_emi(np.ndarray): {score_arr:.2f}")
    assert abs(score_path - score_arr) < 1e-4

    # 3. Prediction from CircuitSpec / JSON dict
    circuit_json = Path("data/placements/buck_001_c3_heuristic.json")
    with open(circuit_json, "r") as f:
        c_dict = json.load(f)
    score_dict = predict_emi(c_dict)
    print(f"[*] predict_emi(Circuit dict on-the-fly): {score_dict:.2f}")
    assert 0.0 <= score_dict <= 100.0

    # 4. Detailed physical prediction
    detailed = predict_emi_detailed(sample_npy)
    print(f"[*] Detailed Prediction: {detailed}")
    assert "emi_score" in detailed and "emi_dBuV_m" in detailed and "crosstalk_s21_dB" in detailed

    # 5. Discrimination check: Heuristic should have lower EMI score than Random
    random_npy = Path("data/rendered/buck_001_c1_random.npy")
    score_heuristic = predict_emi(sample_npy)
    score_random = predict_emi(random_npy)
    print(f"[*] Heuristic EMI score: {score_heuristic:.2f} | Random EMI score: {score_random:.2f}")
    assert score_heuristic < score_random, f"Expected heuristic ({score_heuristic}) < random ({score_random})"
    print("[+] Test 2 Passed: Inference wrappers and physical discriminability verified.")


def test_calibration_and_drift_detector():
    print("\n--- TEST 3: Calibration Logging & Periodic OpenEMS Verification ---")
    log_file = Path("checkpoints/cnn_calibration_log.json")
    assert log_file.exists(), f"Calibration log not found at {log_file}"

    with open(log_file, "r") as f:
        history = json.load(f)
    assert len(history) >= 1
    test_entries = [h for h in history if h.get("stage") == "held_out_test_evaluation"]
    assert len(test_entries) >= 1, "No held_out_test_evaluation entry found"
    test_entry = test_entries[-1]
    print(f"[+] Verified calibration log entry from stage: '{test_entry['stage']}'")
    metrics = test_entry["metrics"]
    print(f"    • Test MAE: {metrics['mae']} pts | RMSE: {metrics['rmse']} pts | R²: {metrics['r2']}")
    assert metrics["mae"] < 5.0, f"Expected Test MAE < 5.0, got {metrics['mae']}"

    # Test periodic verification with simulated candidate
    detector = DriftDetector(log_file="checkpoints/cnn_calibration_log.json")
    circuit_file = Path("data/placements/buck_003_c4_heuristic.json")
    with open(circuit_file, "r") as f:
        p_data = json.load(f)
    spec = CircuitSpec.from_dict(p_data)

    model = load_cnn_model()
    drift_result = detector.verify_optimizer_candidates_with_openems(
        candidates=[(spec, p_data)],
        cnn_model=model,
        max_evals=1
    )
    print(f"[+] Drift verification result: {drift_result}")
    assert "drift_detected" in drift_result
    assert "mean_discrepancy_mae" in drift_result
    assert len(drift_result["records"]) == 1
    print("[+] Test 3 Passed: Calibration tracking and drift detection verified.")


def test_nsga_ii_batched_inference_speed():
    print("\n--- TEST 4: NSGA-II Fast Path Batched Inference Benchmark ---")
    sample_npy = Path("data/rendered/boost_001_c3_heuristic.npy")
    arr = np.load(sample_npy)

    # Simulate population of 32 candidates (typical batch size for NSGA-II generation)
    pop_size = 32
    batch_tensors = torch.from_numpy(np.repeat(arr[np.newaxis, ...], pop_size, axis=0))

    # Warmup
    _ = predict_emi_batch(batch_tensors)

    num_runs = 20
    t0 = time.perf_counter()
    for _ in range(num_runs):
        scores = predict_emi_batch(batch_tensors, batch_size=32)
    elapsed = time.perf_counter() - t0

    total_evals = pop_size * num_runs
    throughput = total_evals / elapsed
    ms_per_candidate = (elapsed / total_evals) * 1000.0
    ms_per_batch = (elapsed / num_runs) * 1000.0

    print(f"[+] Evaluated {total_evals} candidate layout tensors in {elapsed:.3f}s")
    print(f"[+] Throughput: {throughput:.1f} candidate layouts / second on CPU")
    print(f"[+] Generation latency (batch={pop_size}): {ms_per_batch:.2f} ms")
    print(f"[+] Latency per layout: {ms_per_candidate:.2f} ms")
    assert throughput > 30, f"Expected > 30 evals/sec, got {throughput}"
    print("[+] Test 4 Passed: Batched inference speed verified for NSGA-II.")


if __name__ == "__main__":
    test_model_forward_and_uncertainty()
    test_predict_emi_wrappers()
    test_calibration_and_drift_detector()
    test_nsga_ii_batched_inference_speed()
    print("\n=======================================================")
    print("   [+] ALL PHASE 5 CNN SURROGATE TESTS PASSED SUCCESSFULLY! ")
    print("=======================================================")
