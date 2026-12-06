"""
Phase 1: Real CNN EMI Surrogate Inference Benchmark.
Measures rasterization, CNN forward pass, and end-to-end per-layout latency
for batch sizes 1 and 64 on CPU (and GPU if available).

Fails loudly if checkpoints/cnn_surrogate.pt is missing, recording
{"status": "unavailable", ...} in reports/inference_benchmark.json.
"""

import json
import os
import platform
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import torch

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from pipeline.cnn.models import LayoutResNet
from pipeline.rendering.rasterizer import LayoutRasterizer
from pipeline.topologies import get_topology
from pipeline.generators.placement_generator import generate_heuristic_placement


CHECKPOINT_PATH = ROOT_DIR / "checkpoints" / "cnn_surrogate.pt"
REPORT_PATH = ROOT_DIR / "reports" / "inference_benchmark.json"


def _get_hardware_info() -> Dict[str, Any]:
    gpu_available = torch.cuda.is_available()
    gpu_model = torch.cuda.get_device_name(0) if gpu_available else None
    return {
        "cpu_model": platform.processor() or platform.machine(),
        "platform": platform.platform(),
        "cpu_cores_logical": os.cpu_count(),
        "gpu_available": gpu_available,
        "gpu_model": gpu_model,
        "torch_version": torch.__version__,
        "python_version": platform.python_version(),
    }


def _stats_ms(samples_sec: List[float], divisor: int = 1) -> Dict[str, float]:
    arr = np.array(samples_sec, dtype=np.float64) * 1000.0 / float(divisor)
    return {
        "median_ms": round(float(np.median(arr)), 4),
        "p95_ms": round(float(np.percentile(arr, 95)), 4),
        "p99_ms": round(float(np.percentile(arr, 99)), 4),
        "mean_ms": round(float(np.mean(arr)), 4),
        "runs": len(samples_sec),
    }


def _benchmark_device(
    model: LayoutResNet,
    circuit_specs: List[Any],
    rasterizer: LayoutRasterizer,
    device: str,
    warmup: int = 20,
    timed_runs: int = 200,
) -> Dict[str, Any]:
    model = model.to(device)
    model.eval()

    # 1. Measure rasterization per layout (CPU-bound, independent of device)
    for i in range(warmup):
        rasterizer.render(circuit_specs[i % len(circuit_specs)], return_image=False)

    raster_times: List[float] = []
    pre_rasterized: List[np.ndarray] = []
    for i in range(timed_runs):
        spec = circuit_specs[i % len(circuit_specs)]
        t0 = time.perf_counter()
        img_np, _ = rasterizer.render(spec, return_image=False)
        t1 = time.perf_counter()
        raster_times.append(t1 - t0)
        if len(pre_rasterized) < 64:
            pre_rasterized.append(img_np)

    while len(pre_rasterized) < 64:
        pre_rasterized.append(pre_rasterized[0])

    raster_stats = _stats_ms(raster_times, divisor=1)

    # 2. Measure CNN forward pass for batch_size = 1 and batch_size = 64
    results: Dict[str, Any] = {"rasterization_per_layout": raster_stats}

    for batch_size in (1, 64):
        batch_np = np.stack(pre_rasterized[:batch_size], axis=0)
        batch_tensor = torch.from_numpy(batch_np).float().to(device)

        with torch.no_grad():
            for _ in range(warmup):
                _ = model(batch_tensor)
                if device == "cuda":
                    torch.cuda.synchronize()

            fwd_times: List[float] = []
            for _ in range(timed_runs):
                if device == "cuda":
                    torch.cuda.synchronize()
                t0 = time.perf_counter()
                _ = model(batch_tensor)
                if device == "cuda":
                    torch.cuda.synchronize()
                t1 = time.perf_counter()
                fwd_times.append(t1 - t0)

        fwd_stats = _stats_ms(fwd_times, divisor=batch_size)
        e2e_median = round(raster_stats["median_ms"] + fwd_stats["median_ms"], 4)
        e2e_p95 = round(raster_stats["p95_ms"] + fwd_stats["p95_ms"], 4)
        e2e_p99 = round(raster_stats["p99_ms"] + fwd_stats["p99_ms"], 4)

        results[f"batch_{batch_size}"] = {
            "forward_per_layout": fwd_stats,
            "end_to_end_per_layout": {
                "median_ms": e2e_median,
                "p95_ms": e2e_p95,
                "p99_ms": e2e_p99,
            },
        }

    return results


def main() -> int:
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    hw = _get_hardware_info()

    if not CHECKPOINT_PATH.exists():
        msg = f"CRITICAL: Real CNN checkpoint not found at {CHECKPOINT_PATH}. Cannot benchmark untrained weights."
        print(f"[ERROR] {msg}", file=sys.stderr)
        report = {
            "status": "unavailable",
            "reason": msg,
            "checkpoint_path": str(CHECKPOINT_PATH),
            "hardware": hw,
            "under_10ms_batch1": None,
        }
        with open(REPORT_PATH, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2)
        return 1

    model = LayoutResNet(in_channels=4, base_channels=32)
    state_dict = torch.load(str(CHECKPOINT_PATH), map_location="cpu")
    model.load_state_dict(state_dict)

    # Prepare sample placed circuits across topologies
    rng = np.random.default_rng(42)
    rasterizer = LayoutRasterizer(image_size=256)
    circuit_specs = []
    for tname in ["buck", "boost", "ldo", "opamp_filter", "mcu_board"]:
        topo = get_topology(tname)
        params = topo.sample_parameters(rng)
        circ = topo.build_circuit(f"bench_{tname}", params)
        placed = generate_heuristic_placement(circ, rng)
        circuit_specs.append(placed)

    devices_results: Dict[str, Any] = {
        "cpu": _benchmark_device(model, circuit_specs, rasterizer, device="cpu", warmup=20, timed_runs=200)
    }
    if torch.cuda.is_available():
        devices_results["cuda"] = _benchmark_device(model, circuit_specs, rasterizer, device="cuda", warmup=20, timed_runs=200)

    cpu_b1_e2e = devices_results["cpu"]["batch_1"]["end_to_end_per_layout"]["median_ms"]
    under_10ms_batch1 = bool(cpu_b1_e2e < 10.0)

    report = {
        "status": "ok",
        "checkpoint_path": str(CHECKPOINT_PATH),
        "checkpoint_size_bytes": CHECKPOINT_PATH.stat().st_size,
        "hardware": hw,
        "timed_runs": 200,
        "benchmarks": devices_results,
        "under_10ms_batch1": under_10ms_batch1,
    }
    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
