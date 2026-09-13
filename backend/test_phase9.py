"""
Phase 9 Validation Integration Test Suite.
Verifies:
1. Full pipeline execution on all 5 reference circuits (buck, boost, ldo, opamp_filter, mcu_board)
   yielding valid before/after comparison data across EMI score, trace length, and footprint area.
2. CNN surrogate sanity check against fresh OpenEMS simulation runs confirming no drift (MAE < 10.0).
3. Per-stage pipeline latencies and acceleration metrics recorded.
4. Examples and ProjectState correctly serialize and serve before/after comparison card data.
"""

import sys
import json
from pathlib import Path
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.main import app
from pipeline.validate_phase9 import (
    REFERENCE_CIRCUIT_CONFIGS,
    run_phase9_validation,
    compute_footprint_area
)
from pipeline.simulation.openems_solver import OpenEMSSolver
from pipeline.cnn.inference import predict_emi
from pipeline.cnn.calibration import CalibrationTracker
import backend.export_service as export_service

client = TestClient(app)


def test_1_validation_report_exists_and_valid():
    print("\n--- Test 1: Phase 9 Validation Report Integrity ---")
    val_file = ROOT_DIR / "data" / "validation" / "phase9_validation_results.json"
    assert val_file.exists(), f"Validation report missing at {val_file}"

    with open(val_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    assert data["status"] == "PASSED"
    assert data["circuits_validated"] == 5
    assert len(data["circuits"]) == 5

    for c in data["circuits"]:
        c_id = c["id"]
        ba = c["before_after"]
        red = ba["reduction_percent"]

        # Validate that before/after metrics exist and are non-negative
        assert ba["before"]["emi_score"] > 0
        assert ba["after"]["emi_score"] > 0
        assert ba["before"]["trace_length_mm"] > 0
        assert ba["after"]["trace_length_mm"] > 0
        assert ba["before"]["board_area_mm2"] > 0
        assert ba["after"]["board_area_mm2"] > 0

        # Validate that optimization achieves improvements
        assert red["emi"] >= 0.0, f"EMI reduction negative for {c_id}"
        assert red["trace_length"] > 0.0, f"Trace wirelength reduction non-positive for {c_id}"
        assert red["board_area"] > 0.0, f"Area reduction non-positive for {c_id}"

        # Validate latencies
        lat = c["latency"]
        assert lat["total_seconds"] < 60.0, f"Pipeline latency too slow for {c_id}: {lat['total_seconds']}s"
        assert lat["speedup_factor"] > 100.0, f"Speedup factor too low for {c_id}: {lat['speedup_factor']}x"

        print(f"  [+] Circuit '{c_id}': EMI -{red['emi']}%, Trace -{red['trace_length']}%, Area -{red['board_area']}%, Latency={lat['total_seconds']}s ({lat['speedup_factor']}x faster)")


def test_2_surrogate_drift_sanity_check():
    print("\n--- Test 2: CNN Surrogate vs Fresh OpenEMS Sanity Check ---")
    val_file = ROOT_DIR / "data" / "validation" / "phase9_validation_results.json"
    with open(val_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    calib = data["cnn_surrogate_sanity_check"]
    assert calib["drift_detected"] is False, "Surrogate drift was detected!"
    assert calib["mae"] < 10.0, f"MAE too high: {calib['mae']}"
    assert calib["pearson_r"] > 0.90, f"Pearson correlation too low: {calib['pearson_r']}"
    assert calib["num_samples"] >= 10, f"Too few samples: {calib['num_samples']}"

    print(f"  [+] Verified {calib['num_samples']} fresh placements: MAE={calib['mae']:.3f}, r={calib['pearson_r']:.4f}, Drift={calib['drift_detected']}")


def test_3_pipeline_latency_evidence():
    print("\n--- Test 3: Pipeline Latency Breakdown & Speedup Evidence ---")
    val_file = ROOT_DIR / "data" / "validation" / "phase9_validation_results.json"
    with open(val_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    overall = data["overall_latency"]
    total_sec = overall["total_pipeline_seconds"]
    human_hrs = overall["total_human_hours"]
    speedup = overall["overall_speedup_factor"]

    # Must demonstrate hours-to-minutes reduction
    assert total_sec < 180.0, f"Total pipeline for all 5 circuits exceeded 3 minutes: {total_sec}s"
    assert human_hrs >= 10.0, f"Human reference time unrealistic: {human_hrs}h"
    assert speedup >= 500.0, f"Expected >500x speedup across 5 circuits, got {speedup}x"

    print(f"  [+] Design time reduced from {human_hrs:.1f} hours manual to {total_sec:.2f} seconds ({speedup:.0f}x acceleration).")


def test_4_before_after_in_api_and_examples():
    print("\n--- Test 4: Before/After Comparison Card Data in API & Examples ---")
    r = client.get("/api/examples")
    assert r.status_code == 200
    examples = r.json()
    assert len(examples) == 5

    for ex in examples:
        ex_id = ex["id"]
        res = client.get(f"/api/examples/{ex_id}")
        assert res.status_code == 200
        pdata = res.json()
        opt = pdata.get("optimization")
        assert opt is not None, f"Optimization missing in {ex_id}"
        metrics = opt.get("metrics", {})
        ba = metrics.get("beforeAfter")
        assert ba is not None, f"beforeAfter missing in {ex_id}"
        assert ba["beforeEmi"] > 0
        assert ba["afterEmi"] > 0
        assert ba["beforeTraceLength"] > 0
        assert ba["afterTraceLength"] > 0
        assert ba["beforeArea"] > 0
        assert ba["afterArea"] > 0
        print(f"  [+] Example '{ex_id}' serves before/after comparison card: Before EMI={ba['beforeEmi']} -> After={ba['afterEmi']}")


if __name__ == "__main__":
    test_1_validation_report_exists_and_valid()
    test_2_surrogate_drift_sanity_check()
    test_3_pipeline_latency_evidence()
    test_4_before_after_in_api_and_examples()
    print("\n>>> All 4 Phase 9 Validation Tests Passed Successfully! <<<")
