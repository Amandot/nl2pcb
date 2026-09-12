"""
Circuit Dataset Generator.
Generates synthetic circuit dataset across 5 reference topologies with parameter variations,
producing structured JSON specifications and atopile (.ato) source files.
"""

import os
import sys
import json
import yaml
import argparse
from pathlib import Path
from typing import Dict, Any, List
import numpy as np

from pipeline.topologies import TOPOLOGY_REGISTRY, get_topology, CircuitSpec


def generate_dataset(
    output_dir: str = "data/circuits",
    circuits_per_topology: int = 10,
    seed: int = 42,
    params_file: str = "pipeline/params.yaml"
) -> List[CircuitSpec]:
    """Generates synthetic circuits across all reference topologies."""
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    # Load custom ranges if available
    topology_ranges = {}
    if os.path.exists(params_file):
        with open(params_file, "r") as f:
            cfg = yaml.safe_load(f)
            topology_ranges = cfg.get("topologies", {})

    rng = np.random.default_rng(seed)
    all_circuits: List[CircuitSpec] = []
    manifest = []

    print(f"[*] Generating {circuits_per_topology} circuits for each of {len(TOPOLOGY_REGISTRY)} topologies...")

    for topo_name in TOPOLOGY_REGISTRY.keys():
        topo = get_topology(topo_name)
        custom_range = topology_ranges.get(topo_name, {})

        for i in range(circuits_per_topology):
            circuit_id = f"{topo_name}_{i+1:03d}"
            params = topo.sample_parameters(rng, custom_ranges=custom_range)
            circuit = topo.build_circuit(circuit_id, params)
            all_circuits.append(circuit)

            # 1. Save JSON specification
            json_file = out_path / f"{circuit_id}.json"
            with open(json_file, "w") as f:
                json.dump(circuit.to_dict(), f, indent=2)

            # 2. Save Atopile (.ato) file
            ato_file = out_path / f"{circuit_id}.ato"
            with open(ato_file, "w") as f:
                f.write(circuit.to_ato())

            manifest.append({
                "circuit_id": circuit_id,
                "topology": topo_name,
                "json_file": str(json_file),
                "ato_file": str(ato_file),
                "component_count": len(circuit.components),
                "net_count": len(circuit.nets),
                "params": params
            })

    # Save manifest
    manifest_file = out_path / "manifest.json"
    with open(manifest_file, "w") as f:
        json.dump({
            "total_circuits": len(all_circuits),
            "circuits_per_topology": circuits_per_topology,
            "topologies": list(TOPOLOGY_REGISTRY.keys()),
            "seed": seed,
            "circuits": manifest
        }, f, indent=2)

    print(f"[+] Successfully generated {len(all_circuits)} circuits saved to {output_dir}")
    print(f"[+] Manifest saved to {manifest_file}")
    return all_circuits


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate synthetic circuits dataset")
    parser.add_argument("--output", default="data/circuits", help="Output directory")
    parser.add_argument("--count", type=int, default=10, help="Circuits per topology")
    parser.add_argument("--seed", type=int, default=42, help="Random seed")
    parser.add_argument("--params", default="pipeline/params.yaml", help="Path to params.yaml")

    args = parser.parse_args()
    generate_dataset(
        output_dir=args.output,
        circuits_per_topology=args.count,
        seed=args.seed,
        params_file=args.params
    )
