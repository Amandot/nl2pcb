"""
Placement Generator for NL2PCB Pipeline.
Generates multiple candidate placements (Random + Heuristic) for each circuit
using physics-guided EMC rules and exports to KiCad .kicad_pcb files.
"""

import os
import sys
import copy
import json
import math
import argparse
from pathlib import Path
from typing import Dict, List, Tuple, Any, Optional
import numpy as np

from pipeline.topologies.base import CircuitSpec, Component, Pin
from pipeline.generators.kicad_exporter import export_to_kicad_pcb


def boxes_overlap(b1: Tuple[float, float, float, float], b2: Tuple[float, float, float, float], clearance: float = 0.8) -> bool:
    """Checks if two bounding boxes (xmin, ymin, xmax, ymax) overlap with clearance."""
    return not (b1[2] + clearance < b2[0] or
                b1[0] - clearance > b2[2] or
                b1[3] + clearance < b2[1] or
                b1[1] - clearance > b2[3])


def get_comp_bbox(c: Component, cx: float, cy: float, rot: float) -> Tuple[float, float, float, float]:
    """Computes bounding box (xmin, ymin, xmax, ymax) accounting for 90-degree rotations."""
    if int(rot) % 180 != 0:
        w, h = c.height_mm, c.width_mm
    else:
        w, h = c.width_mm, c.height_mm
    hw = w / 2.0
    hh = h / 2.0
    return (cx - hw, cy - hh, cx + hw, cy + hh)


def calculate_hpwl(circuit: CircuitSpec) -> float:
    """Calculates total Half-Perimeter Wire Length (HPWL) across all nets."""
    total_hpwl = 0.0
    for net_name, net in circuit.nets.items():
        if len(net.pin_refs) < 2:
            continue
        xs, ys = [], []
        for ref, pnum in net.pin_refs:
            if ref in circuit.components:
                c = circuit.components[ref]
                rad = math.radians(c.rotation)
                for p in c.pins:
                    if p.num == pnum:
                        px = c.x + (p.dx_mm * math.cos(rad) - p.dy_mm * math.sin(rad))
                        py = c.y + (p.dx_mm * math.sin(rad) + p.dy_mm * math.cos(rad))
                        xs.append(px)
                        ys.append(py)
        if xs:
            net_hpwl = (max(xs) - min(xs)) + (max(ys) - min(ys))
            total_hpwl += net_hpwl
    return round(float(total_hpwl), 2)


def calculate_critical_loop_area(circuit: CircuitSpec) -> float:
    """
    Calculates enclosed area (mm^2) of the primary high di/dt loop.
    For Buck: Loop formed by CIN -> U1(SW) -> D1/L1 -> GND.
    For Boost: Loop formed by U1(SW) -> D1 -> COUT -> GND.
    For OpAmp: Distance between filter capacitors and OpAmp inputs.
    For MCU: Loop formed by Y1 crystal, CL1, CL2 and MCU OSC pins.
    """
    coords = []
    crit_refs = []
    if circuit.topology == "buck":
        crit_refs = ["CIN1", "U1", "D1", "L1"]
    elif circuit.topology == "boost":
        crit_refs = ["U1", "D1", "COUT1"]
    elif circuit.topology == "mcu_board":
        crit_refs = ["U1", "Y1", "CL1", "CL2"]
    elif circuit.topology == "opamp_filter":
        crit_refs = ["U1", "R1", "R2", "C1", "C2"]
    else:  # ldo
        crit_refs = ["CIN1", "U1", "COUT1"]

    for ref in crit_refs:
        if ref in circuit.components:
            c = circuit.components[ref]
            coords.append((c.x, c.y))

    if len(coords) < 3:
        # Approximate as bounding box area of components
        if len(coords) == 2:
            dx = abs(coords[0][0] - coords[1][0])
            dy = abs(coords[0][1] - coords[1][1])
            return round(dx * dy + 1.0, 2)
        return 10.0

    # Shoelace formula for polygon area
    n = len(coords)
    area = 0.0
    for i in range(n):
        j = (i + 1) % n
        area += coords[i][0] * coords[j][1]
        area -= coords[j][0] * coords[i][1]
    return round(float(abs(area) / 2.0), 2)


def generate_random_placement(circuit: CircuitSpec, rng: np.random.Generator) -> CircuitSpec:
    """Generates an unconstrained random valid placement (negative/baseline candidate)."""
    cand = copy.deepcopy(circuit)
    bw, bh = cand.board_width_mm, cand.board_height_mm
    margin = 4.0
    placed_boxes = []

    rot_options = [0.0, 90.0, 180.0, 270.0]

    for ref, comp in cand.components.items():
        placed = False
        for _ in range(500):  # attempts
            rot = float(rng.choice(rot_options))
            hw = (comp.height_mm if int(rot) % 180 != 0 else comp.width_mm) / 2.0
            hh = (comp.width_mm if int(rot) % 180 != 0 else comp.height_mm) / 2.0

            x = float(rng.uniform(margin + hw, bw - margin - hw))
            y = float(rng.uniform(margin + hh, bh - margin - hh))

            box = (x - hw, y - hh, x + hw, y + hh)
            overlap = any(boxes_overlap(box, pb, clearance=0.6) for pb in placed_boxes)
            if not overlap:
                comp.x = round(x, 2)
                comp.y = round(y, 2)
                comp.rotation = rot
                placed_boxes.append(box)
                placed = True
                break

        if not placed:
            # Fallback grid position if space is tight
            comp.x = round(margin + len(placed_boxes) * 3.0 % (bw - 2 * margin), 2)
            comp.y = round(margin + (len(placed_boxes) // 5) * 5.0 % (bh - 2 * margin), 2)
            comp.rotation = 0.0

    return cand


def generate_heuristic_placement(circuit: CircuitSpec, rng: np.random.Generator) -> CircuitSpec:
    """
    Generates a physics and EMC-guided heuristic placement.
    Minimizes high di/dt loop areas, clusters decoupling capacitors directly next to IC pins,
    and isolates sensitive analog feedback nodes from noisy switching traces.
    """
    cand = copy.deepcopy(circuit)
    bw, bh = cand.board_width_mm, cand.board_height_mm
    cx_board, cy_board = bw / 2.0, bh / 2.0
    placed_boxes = []

    def place_comp(comp: Component, target_x: float, target_y: float, rot: float = 0.0, radius_step: float = 0.5) -> None:
        """Places component near target_x, target_y using spiral search to avoid overlap."""
        hw = (comp.height_mm if int(rot) % 180 != 0 else comp.width_mm) / 2.0
        hh = (comp.width_mm if int(rot) % 180 != 0 else comp.height_mm) / 2.0

        best_pos = None
        min_dist = float("inf")

        for r in np.arange(0.0, max(bw, bh), radius_step):
            for angle in np.linspace(0, 2 * np.pi, max(8, int(r * 6) + 1)):
                x = np.clip(target_x + r * np.cos(angle), hw + 2.0, bw - hw - 2.0)
                y = np.clip(target_y + r * np.sin(angle), hh + 2.0, bh - hh - 2.0)
                box = (x - hw, y - hh, x + hw, y + hh)
                if not any(boxes_overlap(box, pb, clearance=0.8) for pb in placed_boxes):
                    comp.x = round(float(x), 2)
                    comp.y = round(float(y), 2)
                    comp.rotation = rot
                    placed_boxes.append(box)
                    return

        # Fallback
        comp.x = round(float(target_x), 2)
        comp.y = round(float(target_y), 2)
        comp.rotation = rot
        placed_boxes.append((comp.x - hw, comp.y - hh, comp.x + hw, comp.y + hh))

    # 1. Place Core IC at center
    if "U1" in cand.components:
        u1 = cand.components["U1"]
        place_comp(u1, cx_board, cy_board, rot=0.0)

    # 2. Topology-specific EMC clustering
    topo = cand.topology
    if topo in ("buck", "boost"):
        # Place High-Frequency input decoupling capacitor CIN1 immediately beside U1
        if "CIN1" in cand.components:
            place_comp(cand.components["CIN1"], cx_board - 6.0, cy_board, rot=90.0)
        if "CIN2" in cand.components:
            place_comp(cand.components["CIN2"], cx_board - 3.5, cy_board + 3.5, rot=0.0)

        # Place Inductor and Diode forming ultra-compact switching loop with U1
        if "L1" in cand.components:
            place_comp(cand.components["L1"], cx_board + 6.5, cy_board, rot=0.0)
        if "D1" in cand.components:
            place_comp(cand.components["D1"], cx_board + 2.5, cy_board - 4.5, rot=90.0)
        if "CBOOT" in cand.components:
            place_comp(cand.components["CBOOT"], cx_board, cy_board + 3.5, rot=0.0)

        # Output capacitors COUT immediately adjacent to Inductor
        if "COUT1" in cand.components:
            place_comp(cand.components["COUT1"], cx_board + 12.0, cy_board, rot=90.0)
        if "COUT2" in cand.components:
            place_comp(cand.components["COUT2"], cx_board + 12.0, cy_board + 4.0, rot=0.0)

        # Sensitive FB resistors placed on the quiet opposite side, away from SW node
        if "RFB1" in cand.components:
            place_comp(cand.components["RFB1"], cx_board - 5.0, cy_board - 6.0, rot=0.0)
        if "RFB2" in cand.components:
            place_comp(cand.components["RFB2"], cx_board - 8.0, cy_board - 6.0, rot=0.0)

        # Connectors on edges
        if "J_IN" in cand.components:
            place_comp(cand.components["J_IN"], 5.0, cy_board, rot=90.0)
        if "J_OUT" in cand.components:
            place_comp(cand.components["J_OUT"], bw - 5.0, cy_board, rot=90.0)

    elif topo == "mcu_board":
        # Decoupling capacitors immediately on VDD pins (< 2mm)
        if "C_DEC1" in cand.components:
            place_comp(cand.components["C_DEC1"], cx_board - 4.5, cy_board - 4.5, rot=0.0)
        if "C_DEC2" in cand.components:
            place_comp(cand.components["C_DEC2"], cx_board + 4.5, cy_board + 4.5, rot=0.0)
        if "C_DEC3" in cand.components:
            place_comp(cand.components["C_DEC3"], cx_board - 4.5, cy_board + 4.5, rot=0.0)
        if "C_BULK" in cand.components:
            place_comp(cand.components["C_BULK"], cx_board + 5.0, cy_board - 5.0, rot=90.0)

        # High-Speed Crystal Y1 and load caps CL1, CL2 directly adjacent to OSC pins
        if "Y1" in cand.components:
            place_comp(cand.components["Y1"], cx_board, cy_board - 6.5, rot=0.0)
        if "CL1" in cand.components:
            place_comp(cand.components["CL1"], cx_board - 2.5, cy_board - 9.0, rot=0.0)
        if "CL2" in cand.components:
            place_comp(cand.components["CL2"], cx_board + 2.5, cy_board - 9.0, rot=0.0)

        # USB connector on board edge with termination resistors in between
        if "J_USB" in cand.components:
            place_comp(cand.components["J_USB"], bw - 6.0, cy_board, rot=90.0)
        if "R_USB_P" in cand.components:
            place_comp(cand.components["R_USB_P"], bw - 13.0, cy_board - 1.5, rot=0.0)
        if "R_USB_M" in cand.components:
            place_comp(cand.components["R_USB_M"], bw - 13.0, cy_board + 1.5, rot=0.0)

        # Reset button and RC filter
        if "SW_RST" in cand.components:
            place_comp(cand.components["SW_RST"], 7.0, 7.0, rot=0.0)
        if "R_RST" in cand.components:
            place_comp(cand.components["R_RST"], 7.0, 12.0, rot=0.0)
        if "C_RST" in cand.components:
            place_comp(cand.components["C_RST"], 10.0, 12.0, rot=0.0)

        # LED
        if "LED1" in cand.components:
            place_comp(cand.components["LED1"], 7.0, bh - 7.0, rot=0.0)
        if "R_LED" in cand.components:
            place_comp(cand.components["R_LED"], 11.0, bh - 7.0, rot=0.0)
        if "J_PWR" in cand.components:
            place_comp(cand.components["J_PWR"], 5.0, cy_board, rot=90.0)

    elif topo == "opamp_filter":
        # Decoupling cap directly next to VCC pin
        if "C_DEC" in cand.components:
            place_comp(cand.components["C_DEC"], cx_board, cy_board + 4.5, rot=0.0)
        # Sallen-Key input network: R1, R2, C1, C2 directly tied to IN+/IN-
        if "R1" in cand.components:
            place_comp(cand.components["R1"], cx_board - 8.0, cy_board - 2.0, rot=0.0)
        if "R2" in cand.components:
            place_comp(cand.components["R2"], cx_board - 4.5, cy_board - 2.0, rot=0.0)
        if "C1" in cand.components:
            place_comp(cand.components["C1"], cx_board - 5.0, cy_board + 3.0, rot=90.0)
        if "C2" in cand.components:
            place_comp(cand.components["C2"], cx_board - 2.5, cy_board - 4.5, rot=90.0)
        if "RF" in cand.components:
            place_comp(cand.components["RF"], cx_board + 4.0, cy_board - 3.0, rot=0.0)
        if "RG" in cand.components:
            place_comp(cand.components["RG"], cx_board + 4.0, cy_board - 5.5, rot=0.0)
        # Connectors
        if "J_IN" in cand.components:
            place_comp(cand.components["J_IN"], 5.0, cy_board, rot=90.0)
        if "J_OUT" in cand.components:
            place_comp(cand.components["J_OUT"], bw - 5.0, cy_board, rot=90.0)
        if "J_PWR" in cand.components:
            place_comp(cand.components["J_PWR"], cx_board, bh - 5.0, rot=0.0)

    else:  # LDO
        if "CIN1" in cand.components:
            place_comp(cand.components["CIN1"], cx_board - 5.5, cy_board, rot=90.0)
        if "CIN2" in cand.components:
            place_comp(cand.components["CIN2"], cx_board - 5.5, cy_board + 3.5, rot=0.0)
        if "COUT1" in cand.components:
            place_comp(cand.components["COUT1"], cx_board + 5.5, cy_board, rot=90.0)
        if "COUT2" in cand.components:
            place_comp(cand.components["COUT2"], cx_board + 5.5, cy_board + 3.5, rot=0.0)
        if "R1" in cand.components:
            place_comp(cand.components["R1"], cx_board, cy_board - 5.0, rot=0.0)
        if "R2" in cand.components:
            place_comp(cand.components["R2"], cx_board - 3.0, cy_board - 5.0, rot=0.0)
        if "J_IN" in cand.components:
            place_comp(cand.components["J_IN"], 5.0, cy_board, rot=90.0)
        if "J_OUT" in cand.components:
            place_comp(cand.components["J_OUT"], bw - 5.0, cy_board, rot=90.0)

    # Place any remaining unplaced components
    for ref, comp in cand.components.items():
        if (comp.x == 0.0 and comp.y == 0.0) or not any(comp.x == pb[0] + (comp.width_mm/2) for pb in placed_boxes):
            place_comp(comp, float(rng.uniform(6.0, bw - 6.0)), float(rng.uniform(6.0, bh - 6.0)))

    # Add small stochastic heuristic perturbation to generate varied heuristic candidates
    jitter = float(rng.uniform(-0.3, 0.3))
    for c in cand.components.values():
        c.x = round(np.clip(c.x + jitter, 2.0, bw - 2.0), 2)
        c.y = round(np.clip(c.y + jitter, 2.0, bh - 2.0), 2)

    return cand


def generate_placement_candidates(
    circuits_dir: str = "data/circuits",
    output_dir: str = "data/placements",
    candidates_per_circuit: int = 4,
    seed: int = 42
) -> List[Dict[str, Any]]:
    """
    Generates candidates (half random, half heuristic) for each circuit in circuits_dir.
    Saves placement JSON and KiCad .kicad_pcb files.
    """
    c_path = Path(circuits_dir)
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    manifest_file = c_path / "manifest.json"
    if not manifest_file.exists():
        raise FileNotFoundError(f"Circuit manifest not found at {manifest_file}. Run circuit_generator first.")

    with open(manifest_file, "r") as f:
        c_manifest = json.load(f)

    circuits_list = c_manifest["circuits"]
    rng = np.random.default_rng(seed)

    print(f"[*] Generating {candidates_per_circuit} placement candidates for each of {len(circuits_list)} circuits...")

    placements_manifest = []
    num_random = candidates_per_circuit // 2
    num_heuristic = candidates_per_circuit - num_random

    for c_info in circuits_list:
        c_file = Path(c_info["json_file"])
        with open(c_file, "r") as f:
            c_data = json.load(f)
        circuit = CircuitSpec.from_dict(c_data)

        cand_idx = 1
        # 1. Random candidates
        for r_i in range(num_random):
            cand = generate_random_placement(circuit, rng)
            cand_id = f"{circuit.circuit_id}_c{cand_idx}_random"
            cand_idx += 1
            _save_candidate(cand, cand_id, "random", out_path, placements_manifest)

        # 2. Heuristic candidates
        for h_i in range(num_heuristic):
            cand = generate_heuristic_placement(circuit, rng)
            cand_id = f"{circuit.circuit_id}_c{cand_idx}_heuristic"
            cand_idx += 1
            _save_candidate(cand, cand_id, "heuristic", out_path, placements_manifest)

    # Save placements manifest
    p_manifest_file = out_path / "manifest.json"
    with open(p_manifest_file, "w") as f:
        json.dump({
            "total_placements": len(placements_manifest),
            "candidates_per_circuit": candidates_per_circuit,
            "seed": seed,
            "placements": placements_manifest
        }, f, indent=2)

    print(f"[+] Successfully generated {len(placements_manifest)} candidate placements saved to {output_dir}")
    print(f"[+] Placements manifest saved to {p_manifest_file}")
    return placements_manifest


def _save_candidate(circuit: CircuitSpec, cand_id: str, strategy: str, out_dir: Path, manifest_list: list):
    """Helper to evaluate and write candidate files."""
    hpwl = calculate_hpwl(circuit)
    loop_area = calculate_critical_loop_area(circuit)

    # Export placement JSON
    p_data = circuit.to_dict()
    p_data["placement_id"] = cand_id
    p_data["strategy"] = strategy
    p_data["hpwl_mm"] = hpwl
    p_data["critical_loop_area_mm2"] = loop_area

    json_file = out_dir / f"{cand_id}.json"
    with open(json_file, "w") as f:
        json.dump(p_data, f, indent=2)

    # Export KiCad PCB
    kicad_file = out_dir / f"{cand_id}.kicad_pcb"
    export_to_kicad_pcb(circuit, str(kicad_file))

    manifest_list.append({
        "placement_id": cand_id,
        "circuit_id": circuit.circuit_id,
        "topology": circuit.topology,
        "strategy": strategy,
        "json_file": str(json_file),
        "kicad_file": str(kicad_file),
        "hpwl_mm": hpwl,
        "critical_loop_area_mm2": loop_area
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate candidate placements")
    parser.add_argument("--circuits", default="data/circuits", help="Circuits directory")
    parser.add_argument("--output", default="data/placements", help="Placements output directory")
    parser.add_argument("--candidates", type=int, default=4, help="Candidates per circuit")
    parser.add_argument("--seed", type=int, default=42, help="Random seed")

    args = parser.parse_args()
    generate_placement_candidates(
        circuits_dir=args.circuits,
        output_dir=args.output,
        candidates_per_circuit=args.candidates,
        seed=args.seed
    )
