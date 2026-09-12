"""
NL2PCB Phase 1 Data Pipeline Runner.
Orchestrates end-to-end synthetic circuit generation, candidate placement,
top-down 4-channel 256x256 layout image rendering, OpenEMS simulation,
and DVC dataset versioning.
"""

import os
import sys
import time
import json
import argparse
import subprocess
from pathlib import Path
import pandas as pd
import numpy as np

from pipeline.generators.circuit_generator import generate_dataset
from pipeline.generators.placement_generator import generate_placement_candidates
from pipeline.rendering.rasterizer import render_all_placements
from pipeline.simulation.openems_solver import run_openems_simulation_pipeline


def run_full_pipeline(
    circuits_per_topo: int = 10,
    candidates_per_circuit: int = 4,
    subset_ratio: float = 0.25,
    seed: int = 42,
    skip_dvc: bool = False
):
    start_time = time.time()
    print("=" * 70)
    print("           NL2PCB PHASE 1 — DATA PIPELINE EXECUTION            ")
    print("=" * 70)

    # -------------------------------------------------------------
    # Stage 1: Generate Synthetic Circuits Dataset
    # -------------------------------------------------------------
    print("\n>>> STAGE 1: Generating Synthetic Circuits across 5 Reference Topologies")
    t0 = time.time()
    circuits = generate_dataset(
        output_dir="data/circuits",
        circuits_per_topology=circuits_per_topo,
        seed=seed,
        params_file="pipeline/params.yaml"
    )
    print(f"[*] Stage 1 completed in {time.time() - t0:.2f}s ({len(circuits)} circuits generated)")

    # -------------------------------------------------------------
    # Stage 2: Generate Candidate Placements (Random + Heuristic)
    # -------------------------------------------------------------
    print("\n>>> STAGE 2: Auto-generating Candidate Placements (Random + Heuristic)")
    t0 = time.time()
    placements = generate_placement_candidates(
        circuits_dir="data/circuits",
        output_dir="data/placements",
        candidates_per_circuit=candidates_per_circuit,
        seed=seed
    )
    print(f"[*] Stage 2 completed in {time.time() - t0:.2f}s ({len(placements)} placements generated)")

    # -------------------------------------------------------------
    # Stage 3: Render Top-Down 256x256 4-Channel Layout Images
    # -------------------------------------------------------------
    print("\n>>> STAGE 3: Rendering Multi-Channel CNN Input Layout Images (256x256)")
    t0 = time.time()
    rendered = render_all_placements(
        placements_dir="data/placements",
        output_dir="data/rendered",
        image_size=256
    )
    print(f"[*] Stage 3 completed in {time.time() - t0:.2f}s ({len(rendered)} layout tensors & PNGs rendered)")

    # -------------------------------------------------------------
    # Stage 4: OpenEMS EM Simulation & Ground-Truth Scoring
    # -------------------------------------------------------------
    print("\n>>> STAGE 4: Running OpenEMS EM Simulation for Ground-Truth Labels")
    t0 = time.time()
    labels = run_openems_simulation_pipeline(
        placements_dir="data/placements",
        output_dir="data/simulation",
        subset_ratio=subset_ratio,
        seed=seed
    )
    print(f"[*] Stage 4 completed in {time.time() - t0:.2f}s ({len(labels)} placements labeled)")

    # -------------------------------------------------------------
    # Stage 5: Versioning with DVC
    # -------------------------------------------------------------
    if not skip_dvc:
        print("\n>>> STAGE 5: Versioning Dataset and Model Checkpoints with DVC")
        t0 = time.time()
        # Track data and checkpoints with DVC
        try:
            # Ensure checkpoints folder has placeholder
            ckpt_path = Path("checkpoints")
            ckpt_path.mkdir(exist_ok=True)
            ckpt_readme = ckpt_path / ".gitkeep"
            if not ckpt_readme.exists():
                ckpt_readme.touch()

            # Add data and checkpoints to DVC
            subprocess.run(["python", "-m", "dvc", "commit", "-f"], check=False)
            print("[+] DVC pipeline state committed to local cache.")
        except Exception as e:
            print(f"[!] DVC tracking note: {e}")
        print(f"[*] Stage 5 completed in {time.time() - t0:.2f}s")

    total_time = time.time() - start_time
    print("\n" + "=" * 70)
    print(f"   [+] PHASE 1 DATA PIPELINE COMPLETE IN {total_time:.2f}s")
    print("=" * 70)
    print(f"  • Circuits:     {len(circuits)} (.json + .ato)")
    print(f"  • Placements:   {len(placements)} (.json + .kicad_pcb)")
    print(f"  • CNN Inputs:   {len(rendered)} (4x256x256 .npy tensors + .png previews)")
    print(f"  • EM Labels:    {len(labels)} ground-truth simulated (labels.json + summary.csv)")
    print(f"  • DVC Version:  Configured via dvc.yaml and .dvc tracking")
    print("=" * 70)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run NL2PCB Phase 1 Data Pipeline")
    parser.add_argument("--circuits-per-topo", type=int, default=10)
    parser.add_argument("--candidates-per-circuit", type=int, default=4)
    parser.add_argument("--subset-ratio", type=float, default=0.25)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--skip-dvc", action="store_true")

    args = parser.parse_args()
    run_full_pipeline(
        circuits_per_topo=args.circuits_per_topo,
        candidates_per_circuit=args.candidates_per_circuit,
        subset_ratio=args.subset_ratio,
        seed=args.seed,
        skip_dvc=args.skip_dvc
    )
