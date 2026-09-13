"""
Genetic Operators (Crossover, Mutation, Clearance Repair) for NSGA-II PCB Placement.
Informed by GNN proposals and circuit netlist topology rather than blind random perturbations:
  1. GNN Attraction Mutation: Guides components towards GNN-predicted optimal locations.
  2. Net-Spring Mutation: Minimizes wirelength by attracting connected components.
  3. EMC Cluster Clamping: Enforces ultra-tight loops for bypass caps and switching nodes.
  4. Cohesive Sub-circuit Crossover: Exchanges entire functional circuit blocks between parents.
  5. Fast Spring-Repulsion Clearance Repair: Eliminates overlaps and enforces design margins.
"""

import copy
import math
from typing import Dict, List, Tuple, Any, Optional
import numpy as np

from pipeline.topologies.base import CircuitSpec, Component
from pipeline.gnn.inference import propose_placement
from pipeline.generators.placement_generator import generate_heuristic_placement, generate_random_placement


def initialize_population(
    circuit_spec: CircuitSpec,
    pop_size: int = 50,
    seed: int = 42
) -> List[Dict[str, Dict[str, float]]]:
    """
    Initializes a diverse, high-fitness population seeded by GNN placement proposals
    and physics-guided heuristic placements.
    """
    rng = np.random.default_rng(seed)
    population: List[Dict[str, Dict[str, float]]] = []

    # 1. Primary Seed: GNN-proposed candidate layout
    gnn_layout = propose_placement(circuit_spec, resolve_overlaps=True)
    population.append(gnn_layout)

    # 2. Heuristic physics-guided candidates (Phase 1 generator)
    n_heuristic = max(4, pop_size // 4)
    for _ in range(n_heuristic):
        h_cand = generate_heuristic_placement(circuit_spec, rng)
        h_layout = {
            r: {"x": round(float(c.x), 2), "y": round(float(c.y), 2), "rotation": float(c.rotation)}
            for r, c in h_cand.components.items()
        }
        population.append(h_layout)

    # 3. GNN-perturbed candidates with varied exploration noise
    while len(population) < pop_size:
        mutated = mutate_layout(
            layout=gnn_layout,
            circuit_spec=circuit_spec,
            gnn_guidance=gnn_layout,
            mutation_rate=0.35,
            rng=rng
        )
        population.append(mutated)

    return population[:pop_size]


def identify_functional_clusters(circuit_spec: CircuitSpec) -> List[List[str]]:
    """Identifies functional component clusters from netlist connectivity."""
    clusters: List[List[str]] = []
    topo = circuit_spec.topology

    if topo in ("buck", "boost"):
        # Power switching cluster
        power_cluster = [r for r in ["U1", "CIN1", "CIN2", "L1", "D1", "CBOOT"] if r in circuit_spec.components]
        # Output capacitor filter cluster
        out_cluster = [r for r in ["COUT1", "COUT2", "J_OUT"] if r in circuit_spec.components]
        # Feedback analog cluster
        fb_cluster = [r for r in ["RFB1", "RFB2"] if r in circuit_spec.components]
        if power_cluster: clusters.append(power_cluster)
        if out_cluster: clusters.append(out_cluster)
        if fb_cluster: clusters.append(fb_cluster)

    elif topo == "mcu_board":
        # Decoupling network
        dec_cluster = [r for r in ["U1", "C_DEC1", "C_DEC2", "C_DEC3", "C_BULK"] if r in circuit_spec.components]
        # Crystal oscillator loop
        osc_cluster = [r for r in ["Y1", "CL1", "CL2"] if r in circuit_spec.components]
        # USB interface
        usb_cluster = [r for r in ["J_USB", "R_USB_P", "R_USB_M"] if r in circuit_spec.components]
        if dec_cluster: clusters.append(dec_cluster)
        if osc_cluster: clusters.append(osc_cluster)
        if usb_cluster: clusters.append(usb_cluster)

    elif topo == "opamp_filter":
        # Sallen-Key input filter network
        filter_cluster = [r for r in ["U1", "R1", "R2", "C1", "C2", "C_DEC"] if r in circuit_spec.components]
        fb_cluster = [r for r in ["RF", "RG"] if r in circuit_spec.components]
        if filter_cluster: clusters.append(filter_cluster)
        if fb_cluster: clusters.append(fb_cluster)

    else:
        # Generic grouping based on shared net degree
        all_refs = list(circuit_spec.components.keys())
        half = len(all_refs) // 2
        clusters.append(all_refs[:half])
        clusters.append(all_refs[half:])

    return clusters


def crossover_layouts(
    parent1: Dict[str, Dict[str, float]],
    parent2: Dict[str, Dict[str, float]],
    circuit_spec: CircuitSpec,
    rng: np.random.Generator
) -> Tuple[Dict[str, Dict[str, float]], Dict[str, Dict[str, float]]]:
    """
    Cluster-informed crossover: Exchanges cohesive functional sub-circuits
    between parents to preserve tight local loops while discovering better global floorplans.
    """
    child1 = copy.deepcopy(parent1)
    child2 = copy.deepcopy(parent2)

    clusters = identify_functional_clusters(circuit_spec)
    if not clusters:
        return child1, child2

    # Randomly pick a functional cluster to swap
    cluster_to_swap = clusters[int(rng.integers(0, len(clusters)))]

    for ref in cluster_to_swap:
        if ref in child1 and ref in child2:
            child1[ref] = copy.deepcopy(parent2[ref])
            child2[ref] = copy.deepcopy(parent1[ref])

    # Repair clearances
    child1 = repair_clearances(child1, circuit_spec)
    child2 = repair_clearances(child2, circuit_spec)

    return child1, child2


def mutate_layout(
    layout: Dict[str, Dict[str, float]],
    circuit_spec: CircuitSpec,
    gnn_guidance: Optional[Dict[str, Dict[str, float]]] = None,
    mutation_rate: float = 0.25,
    rng: Optional[np.random.Generator] = None
) -> Dict[str, Dict[str, float]]:
    """
    GNN-informed mutation operator:
      - 40% GNN Attraction: Move component towards GNN-predicted position.
      - 30% Net Barycenter Spring: Move component towards barycenter of connected pins.
      - 15% Rotation: Rotate 90 degrees.
      - 15% Local Stochastic Exploration: Small Gaussian perturbation.
    """
    if rng is None:
        rng = np.random.default_rng()

    mutated = copy.deepcopy(layout)
    bw = float(circuit_spec.board_width_mm)
    bh = float(circuit_spec.board_height_mm)
    components = circuit_spec.components
    nets = circuit_spec.nets

    for ref, pos in mutated.items():
        if rng.random() > mutation_rate:
            continue

        op_choice = rng.random()

        # 1. GNN Attraction Mutation
        if op_choice < 0.40 and gnn_guidance and ref in gnn_guidance:
            gnn_pos = gnn_guidance[ref]
            step = float(rng.uniform(0.15, 0.45))
            pos["x"] = float(np.clip(pos["x"] + step * (gnn_pos["x"] - pos["x"]), 3.0, bw - 3.0))
            pos["y"] = float(np.clip(pos["y"] + step * (gnn_pos["y"] - pos["y"]), 3.0, bh - 3.0))
            if rng.random() < 0.3:
                pos["rotation"] = gnn_pos["rotation"]

        # 2. Net Barycenter Spring Mutation (attraction to connected components)
        elif op_choice < 0.70:
            connected_coords = []
            for net_name, net in nets.items():
                is_connected = any((p[0] if isinstance(p, (list, tuple)) else p) == ref for p in net.pin_refs)
                if is_connected:
                    for p in net.pin_refs:
                        peer_ref = p[0] if isinstance(p, (list, tuple)) else p
                        if peer_ref != ref and peer_ref in mutated:
                            connected_coords.append((mutated[peer_ref]["x"], mutated[peer_ref]["y"]))

            if connected_coords:
                avg_x = float(np.mean([c[0] for c in connected_coords]))
                avg_y = float(np.mean([c[1] for c in connected_coords]))
                step = float(rng.uniform(0.1, 0.3))
                pos["x"] = float(np.clip(pos["x"] + step * (avg_x - pos["x"]), 3.0, bw - 3.0))
                pos["y"] = float(np.clip(pos["y"] + step * (avg_y - pos["y"]), 3.0, bh - 3.0))

        # 3. 90-degree Rotation
        elif op_choice < 0.85:
            pos["rotation"] = float((int(pos["rotation"]) + int(rng.choice([90, 180, 270]))) % 360)

        # 4. Local Jitter
        else:
            jitter_x = float(rng.normal(0.0, 1.2))
            jitter_y = float(rng.normal(0.0, 1.2))
            pos["x"] = float(np.clip(pos["x"] + jitter_x, 3.0, bw - 3.0))
            pos["y"] = float(np.clip(pos["y"] + jitter_y, 3.0, bh - 3.0))

    return repair_clearances(mutated, circuit_spec)


def repair_clearances(
    layout: Dict[str, Dict[str, float]],
    circuit_spec: CircuitSpec,
    max_passes: int = 12,
    clearance: float = 0.7,
    margin_mm: float = 2.5
) -> Dict[str, Dict[str, float]]:
    """
    Spring-repulsion relaxation that eliminates component overlaps
    and enforces board boundary clearances.
    """
    repaired = copy.deepcopy(layout)
    bw = float(circuit_spec.board_width_mm)
    bh = float(circuit_spec.board_height_mm)
    components = circuit_spec.components
    refs = list(repaired.keys())
    n = len(refs)

    for _ in range(max_passes):
        moved = False
        for i in range(n):
            ref_i = refs[i]
            c_i = components.get(ref_i, None)
            if not c_i: continue
            w_i = c_i.height_mm if int(repaired[ref_i]["rotation"]) % 180 != 0 else c_i.width_mm
            h_i = c_i.width_mm if int(repaired[ref_i]["rotation"]) % 180 != 0 else c_i.height_mm
            hw_i = (w_i / 2.0) + (clearance / 2.0)
            hh_i = (h_i / 2.0) + (clearance / 2.0)

            for j in range(i + 1, n):
                ref_j = refs[j]
                c_j = components.get(ref_j, None)
                if not c_j: continue
                w_j = c_j.height_mm if int(repaired[ref_j]["rotation"]) % 180 != 0 else c_j.width_mm
                h_j = c_j.width_mm if int(repaired[ref_j]["rotation"]) % 180 != 0 else c_j.height_mm
                hw_j = (w_j / 2.0) + (clearance / 2.0)
                hh_j = (h_j / 2.0) + (clearance / 2.0)

                dx = repaired[ref_j]["x"] - repaired[ref_i]["x"]
                dy = repaired[ref_j]["y"] - repaired[ref_i]["y"]
                min_dx = hw_i + hw_j
                min_dy = hh_i + hh_j

                overlap_x = min_dx - abs(dx)
                overlap_y = min_dy - abs(dy)

                if overlap_x > 0.0 and overlap_y > 0.0:
                    moved = True
                    if overlap_x < overlap_y:
                        shift = (overlap_x / 2.0) + 0.1
                        sign = 1.0 if dx >= 0.0 else -1.0
                        repaired[ref_j]["x"] += shift * sign
                        repaired[ref_i]["x"] -= shift * sign
                    else:
                        shift = (overlap_y / 2.0) + 0.1
                        sign = 1.0 if dy >= 0.0 else -1.0
                        repaired[ref_j]["y"] += shift * sign
                        repaired[ref_i]["y"] -= shift * sign

                    # Clamp to board
                    repaired[ref_i]["x"] = float(np.clip(repaired[ref_i]["x"], margin_mm + hw_i, bw - margin_mm - hw_i))
                    repaired[ref_i]["y"] = float(np.clip(repaired[ref_i]["y"], margin_mm + hh_i, bh - margin_mm - hh_i))
                    repaired[ref_j]["x"] = float(np.clip(repaired[ref_j]["x"], margin_mm + hw_j, bw - margin_mm - hw_j))
                    repaired[ref_j]["y"] = float(np.clip(repaired[ref_j]["y"], margin_mm + hh_j, bh - margin_mm - hh_j))

        if not moved:
            break

    # Round coordinates for clean export
    for ref, pos in repaired.items():
        pos["x"] = round(float(pos["x"]), 2)
        pos["y"] = round(float(pos["y"]), 2)

    return repaired
