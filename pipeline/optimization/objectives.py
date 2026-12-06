"""
Multi-Objective Fitness Evaluation for NSGA-II PCB Placement (Phase 6).
Evaluates the 4-dimensional objective vector:
  1. f1: CNN EMI Score (minimized, [0, 100])
  2. f2: Estimated Trace Length (HPWL in mm, minimized)
  3. f3: Board Area / Footprint Utilization (mm^2, minimized)
  4. f4: GNN Placement Inverted Quality Score (-gnn_score, minimized)

Includes hard constraint penalties for design rule (DRC) bounding box overlaps
and board boundary margin violations.
"""

from typing import Dict, List, Tuple, Any, Optional
import math
import numpy as np
import torch

from pipeline.topologies.base import CircuitSpec, Component
from pipeline.gnn.metrics import compute_hpwl, compute_overlap_penalty, compute_boundary_penalty
from pipeline.gnn.inference import score_placements_batch
from pipeline.cnn.inference import predict_emi_batch, DEFAULT_CNN_CHECKPOINT
from pipeline.rendering.rasterizer import LayoutRasterizer

_RASTERIZER = LayoutRasterizer(image_size=256)
_WARNED_ANALYTICAL_FALLBACK = False


class FitnessVector:
    """Multi-objective fitness representation for NSGA-II."""
    def __init__(
        self,
        emi_score: float,
        trace_length_mm: float,
        board_area_mm2: float,
        gnn_score: float,
        overlap_penalty: float = 0.0,
        boundary_penalty: float = 0.0
    ):
        self.emi_score = emi_score
        self.trace_length_mm = trace_length_mm
        self.board_area_mm2 = board_area_mm2
        self.gnn_score = gnn_score
        self.overlap_penalty = overlap_penalty
        self.boundary_penalty = boundary_penalty

        # Objective vector to MINIMIZE in Pareto dominance:
        # Penalties heavily inflate objectives when DRC constraints are violated
        drc_factor = 1.0 + (overlap_penalty * 2.0) + (boundary_penalty * 1.5)
        self.f1_emi = emi_score * drc_factor
        self.f2_trace = trace_length_mm * drc_factor
        self.f3_area = board_area_mm2 * drc_factor
        self.f4_gnn_inverted = (100.0 - gnn_score) * drc_factor

        # Scalar composite fitness in [0, 100] (higher is better) for single-objective tracking
        norm_emi = max(0.0, 100.0 - emi_score)
        norm_trace = max(0.0, 100.0 - min(trace_length_mm / 2.0, 100.0))
        norm_area = max(0.0, 100.0 - min(board_area_mm2 / 25.0, 100.0))
        norm_gnn = gnn_score
        base_scalar = (0.35 * norm_emi) + (0.25 * norm_trace) + (0.15 * norm_area) + (0.25 * norm_gnn)
        self.composite_fitness = max(0.0, base_scalar - (overlap_penalty * 20.0) - (boundary_penalty * 10.0))

    def as_array(self) -> np.ndarray:
        return np.array([self.f1_emi, self.f2_trace, self.f3_area, self.f4_gnn_inverted], dtype=np.float64)

    def dominates(self, other: "FitnessVector") -> bool:
        """Pareto dominance check: True if self dominates other."""
        a = self.as_array()
        b = other.as_array()
        return np.all(a <= b) and np.any(a < b)


def evaluate_population_objectives(
    circuit_spec: CircuitSpec,
    population_layouts: List[Dict[str, Dict[str, float]]],
    cnn_batch_size: int = 32
) -> List[FitnessVector]:
    """
    Evaluates an entire generation population in high-speed batches.

    Steps:
      1. Vectorized HPWL, bounding box area, and DRC overlap calculation.
      2. High-speed batched GNN placement scoring (single PyG forward pass).
      3. Rasterizes layout images and evaluates CNN EMI surrogate in batched PyTorch pass.

    Returns:
        List of FitnessVector objects corresponding to population_layouts.
    """
    n_pop = len(population_layouts)
    if n_pop == 0:
        return []

    c_dict = circuit_spec.to_dict()
    bw = float(circuit_spec.board_width_mm)
    bh = float(circuit_spec.board_height_mm)
    base_board_area = bw * bh

    # 1. Cheap geometric & wiring metrics
    hpwl_list = []
    overlap_list = []
    boundary_list = []
    area_list = []

    for layout in population_layouts:
        hpwl = compute_hpwl(c_dict, layout)
        overlap = compute_overlap_penalty(c_dict, layout, clearance_mm=0.6)
        boundary = compute_boundary_penalty(c_dict, layout, margin_mm=2.0)

        # Compute tight bounding box area of placed components
        min_x = min((layout[r]["x"] - (circuit_spec.components[r].width_mm / 2.0)) for r in layout)
        max_x = max((layout[r]["x"] + (circuit_spec.components[r].width_mm / 2.0)) for r in layout)
        min_y = min((layout[r]["y"] - (circuit_spec.components[r].height_mm / 2.0)) for r in layout)
        max_y = max((layout[r]["y"] + (circuit_spec.components[r].height_mm / 2.0)) for r in layout)
        footprint_area = max(1.0, (max_x - min_x) * (max_y - min_y))

        hpwl_list.append(hpwl)
        overlap_list.append(overlap)
        boundary_list.append(boundary)
        area_list.append(min(footprint_area, base_board_area))

    # 2. Batched GNN Placement Quality Scores (sub-millisecond)
    gnn_scores = score_placements_batch(c_dict, population_layouts)

    # 3. Batched CNN EMI Surrogate Scoring
    # Rasterize layouts into 4-channel tensors [B, 4, 256, 256]
    rasterized_tensors = []
    for layout in population_layouts:
        # Create lightweight circuit copy with updated coordinates
        temp_spec = CircuitSpec(
            circuit_id=circuit_spec.circuit_id,
            topology=circuit_spec.topology,
            params=circuit_spec.params,
            components={
                ref: Component(
                    refdes=comp.refdes,
                    value=comp.value,
                    footprint=comp.footprint,
                    width_mm=comp.width_mm,
                    height_mm=comp.height_mm,
                    pins=comp.pins,
                    is_ic=comp.is_ic,
                    is_critical_em=comp.is_critical_em,
                    x=layout[ref]["x"],
                    y=layout[ref]["y"],
                    rotation=layout[ref]["rotation"]
                )
                for ref, comp in circuit_spec.components.items()
            },
            nets=circuit_spec.nets,
            board_width_mm=circuit_spec.board_width_mm,
            board_height_mm=circuit_spec.board_height_mm,
            layer_count=circuit_spec.layer_count
        )
        img_np, _ = _RASTERIZER.render(temp_spec, return_image=False)
        rasterized_tensors.append(img_np)

    batched_imgs = np.stack(rasterized_tensors, axis=0)  # [n_pop, 4, 256, 256]
    if DEFAULT_CNN_CHECKPOINT.exists():
        cnn_emi_scores = predict_emi_batch(batched_imgs, batch_size=cnn_batch_size)
    else:
        global _WARNED_ANALYTICAL_FALLBACK
        if not _WARNED_ANALYTICAL_FALLBACK:
            print(f"[!] WARNING: CNN checkpoint missing at {DEFAULT_CNN_CHECKPOINT}. Falling back to analytical EMI formula (emi_source=analytical_fallback)!")
            _WARNED_ANALYTICAL_FALLBACK = True
        # Physics-informed analytical EMI fallback when trained CNN checkpoint is absent:
        # Models loop inductance radiation from critical-EM component spacing and trace length.
        cnn_emi_scores = []
        crit_refs = [
            ref for ref, comp in circuit_spec.components.items()
            if comp.is_critical_em or comp.is_ic
        ]
        for i, layout in enumerate(population_layouts):
            hpwl = hpwl_list[i]
            area = area_list[i]
            crit_dist = 0.0
            if len(crit_refs) >= 2:
                xs = [layout[r]["x"] for r in crit_refs if r in layout]
                ys = [layout[r]["y"] for r in crit_refs if r in layout]
                if len(xs) >= 2:
                    crit_dist = ((max(xs) - min(xs)) ** 2 + (max(ys) - min(ys)) ** 2) ** 0.5
            # Normalize into realistic CISPR-32 dBuV/m range [26, 85]
            emi_est = 26.0 + min(30.0, hpwl * 0.14) + min(18.0, crit_dist * 0.45) + min(11.0, area / 220.0)
            cnn_emi_scores.append(float(np.clip(emi_est, 24.0, 88.0)))

    # Assemble FitnessVector instances
    results = []
    for i in range(n_pop):
        fv = FitnessVector(
            emi_score=cnn_emi_scores[i],
            trace_length_mm=hpwl_list[i],
            board_area_mm2=area_list[i],
            gnn_score=gnn_scores[i],
            overlap_penalty=overlap_list[i],
            boundary_penalty=boundary_list[i]
        )
        results.append(fv)

    return results
