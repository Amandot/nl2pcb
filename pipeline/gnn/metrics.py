"""
Fast Vectorized Layout Quality Metrics for NL2PCB.
Computes cheap physical and electrical quality signals for candidate PCB placements:
  1. Wirelength (HPWL): Half-Perimeter Wire Length across all nets
  2. Congestion: 2D spatial routing demand and component density variance
  3. Overlap Penalty: Bounding box overlap area with clearance rules
  4. Critical Loop Area: Primary magnetic radiation loop area
  5. Boundary Penalty: Violation of board edge clearance margins
  6. Composite Quality Score: Normalized scalar in [0, 100] (100 = optimal, 0 = invalid/severe EMI)
"""

import math
from typing import Dict, List, Tuple, Any, Optional, Union
import numpy as np


def compute_hpwl(
    circuit_data: Dict[str, Any],
    layout: Dict[str, Dict[str, float]]
) -> float:
    """
    Computes total Half-Perimeter Wire Length (HPWL) in mm across all nets.
    Vectorized and optimized for high-speed evaluation.
    """
    components = circuit_data.get("components", {})
    nets = circuit_data.get("nets", {})
    total_hpwl = 0.0

    for net_name, net in nets.items():
        pin_refs = net.get("pin_refs", [])
        if len(pin_refs) < 2:
            continue

        xs = []
        ys = []
        for p in pin_refs:
            ref = p[0] if isinstance(p, (list, tuple)) else p
            pnum = str(p[1]) if isinstance(p, (list, tuple)) and len(p) > 1 else ""
            if ref in layout:
                comp_layout = layout[ref]
                cx = float(comp_layout.get("x", 0.0))
                cy = float(comp_layout.get("y", 0.0))
                rot = float(comp_layout.get("rotation", 0.0))
                rad = math.radians(rot)
                cos_a = math.cos(rad)
                sin_a = math.sin(rad)

                # Locate pin offset if available
                comp_info = components.get(ref, {})
                pins = comp_info.get("pins", [])
                pin_found = False
                for pin in pins:
                    if str(pin.get("num", "")) == pnum:
                        dx = float(pin.get("dx_mm", 0.0))
                        dy = float(pin.get("dy_mm", 0.0))
                        px = cx + (dx * cos_a - dy * sin_a)
                        py = cy + (dx * sin_a + dy * cos_a)
                        xs.append(px)
                        ys.append(py)
                        pin_found = True
                        break
                if not pin_found:
                    xs.append(cx)
                    ys.append(cy)

        if len(xs) >= 2:
            net_hpwl = (max(xs) - min(xs)) + (max(ys) - min(ys))
            total_hpwl += net_hpwl

    return round(float(total_hpwl), 2)


def compute_congestion(
    circuit_data: Dict[str, Any],
    layout: Dict[str, Dict[str, float]],
    grid_bins: int = 8
) -> Dict[str, float]:
    """
    Estimates 2D routing demand and component density congestion using a spatial grid.
    Returns:
      - max_cell_congestion: Peak routing demand in any cell
      - avg_cell_congestion: Mean routing demand
      - congestion_variance: Variance of routing density across cells
    """
    bw = float(circuit_data.get("board_width_mm", 50.0))
    bh = float(circuit_data.get("board_height_mm", 40.0))
    nets = circuit_data.get("nets", {})

    grid = np.zeros((grid_bins, grid_bins), dtype=np.float32)
    bin_w = max(bw / grid_bins, 0.1)
    bin_h = max(bh / grid_bins, 0.1)

    for net_name, net in nets.items():
        pin_refs = net.get("pin_refs", [])
        if len(pin_refs) < 2:
            continue

        net_xs, net_ys = [], []
        for p in pin_refs:
            ref = p[0] if isinstance(p, (list, tuple)) else p
            if ref in layout:
                net_xs.append(float(layout[ref].get("x", 0.0)))
                net_ys.append(float(layout[ref].get("y", 0.0)))

        if len(net_xs) >= 2:
            min_gx = int(np.clip(min(net_xs) / bin_w, 0, grid_bins - 1))
            max_gx = int(np.clip(max(net_xs) / bin_w, 0, grid_bins - 1))
            min_gy = int(np.clip(min(net_ys) / bin_h, 0, grid_bins - 1))
            max_gy = int(np.clip(max(net_ys) / bin_h, 0, grid_bins - 1))

            # Weight by high-current / high-frequency requirement
            weight = 1.0
            if net.get("is_high_current", False):
                weight += 1.0
            if net.get("is_high_frequency", False):
                weight += 0.5

            grid[min_gy:max_gy + 1, min_gx:max_gx + 1] += (weight / max(1, (max_gx - min_gx + 1) * (max_gy - min_gy + 1)))

    return {
        "max_cell_congestion": round(float(np.max(grid)), 3),
        "avg_cell_congestion": round(float(np.mean(grid)), 3),
        "congestion_variance": round(float(np.var(grid)), 3)
    }


def compute_overlap_penalty(
    circuit_data: Dict[str, Any],
    layout: Dict[str, Dict[str, float]],
    clearance_mm: float = 0.6
) -> float:
    """
    Computes total pairwise overlap area (mm^2) between component bounding boxes,
    including clearance margin. A valid DRC layout has overlap = 0.0.
    """
    components = circuit_data.get("components", {})
    boxes = []

    for ref, comp_layout in layout.items():
        comp_info = components.get(ref, {})
        w = float(comp_info.get("width_mm", 2.0))
        h = float(comp_info.get("height_mm", 2.0))
        rot = float(comp_layout.get("rotation", 0.0))
        if int(rot) % 180 != 0:
            w, h = h, w

        cx = float(comp_layout.get("x", 0.0))
        cy = float(comp_layout.get("y", 0.0))
        hw = (w / 2.0) + (clearance_mm / 2.0)
        hh = (h / 2.0) + (clearance_mm / 2.0)
        boxes.append((cx - hw, cy - hh, cx + hw, cy + hh))

    total_overlap_area = 0.0
    n = len(boxes)
    for i in range(n):
        b1 = boxes[i]
        for j in range(i + 1, n):
            b2 = boxes[j]
            dx = min(b1[2], b2[2]) - max(b1[0], b2[0])
            dy = min(b1[3], b2[3]) - max(b1[1], b2[1])
            if dx > 0.0 and dy > 0.0:
                total_overlap_area += (dx * dy)

    return round(float(total_overlap_area), 3)


def compute_boundary_penalty(
    circuit_data: Dict[str, Any],
    layout: Dict[str, Dict[str, float]],
    margin_mm: float = 2.0
) -> float:
    """Computes violation penalty if components exceed board perimeter."""
    bw = float(circuit_data.get("board_width_mm", 50.0))
    bh = float(circuit_data.get("board_height_mm", 40.0))
    components = circuit_data.get("components", {})
    penalty = 0.0

    for ref, comp_layout in layout.items():
        comp_info = components.get(ref, {})
        w = float(comp_info.get("width_mm", 2.0))
        h = float(comp_info.get("height_mm", 2.0))
        rot = float(comp_layout.get("rotation", 0.0))
        if int(rot) % 180 != 0:
            w, h = h, w

        cx = float(comp_layout.get("x", 0.0))
        cy = float(comp_layout.get("y", 0.0))
        hw, hh = w / 2.0, h / 2.0

        min_x = cx - hw
        max_x = cx + hw
        min_y = cy - hh
        max_y = cy + hh

        if min_x < margin_mm:
            penalty += (margin_mm - min_x) ** 2
        if max_x > (bw - margin_mm):
            penalty += (max_x - (bw - margin_mm)) ** 2
        if min_y < margin_mm:
            penalty += (margin_mm - min_y) ** 2
        if max_y > (bh - margin_mm):
            penalty += (max_y - (bh - margin_mm)) ** 2

    return round(float(penalty), 3)


def compute_critical_loop_area(
    circuit_data: Dict[str, Any],
    layout: Dict[str, Dict[str, float]]
) -> float:
    """
    Computes enclosed polygon area (mm^2) of the primary switching / clock loop.
    Direct indicator of high di/dt magnetic radiation (E_rad ~ f^2 * I_rf * A_loop).
    """
    topo = circuit_data.get("topology", "")
    crit_refs = []
    if topo == "buck":
        crit_refs = ["CIN1", "U1", "D1", "L1"]
    elif topo == "boost":
        crit_refs = ["U1", "D1", "COUT1"]
    elif topo == "mcu_board":
        crit_refs = ["U1", "Y1", "CL1", "CL2"]
    elif topo == "opamp_filter":
        crit_refs = ["U1", "R1", "R2", "C1", "C2"]
    else:  # ldo
        crit_refs = ["CIN1", "U1", "COUT1"]

    coords = []
    for ref in crit_refs:
        if ref in layout:
            coords.append((float(layout[ref].get("x", 0.0)), float(layout[ref].get("y", 0.0))))

    if len(coords) < 3:
        if len(coords) == 2:
            dx = abs(coords[0][0] - coords[1][0])
            dy = abs(coords[0][1] - coords[1][1])
            return round(dx * dy + 1.0, 2)
        return 10.0

    n = len(coords)
    area = 0.0
    for i in range(n):
        j = (i + 1) % n
        area += coords[i][0] * coords[j][1]
        area -= coords[j][0] * coords[i][1]
    return round(float(abs(area) / 2.0), 2)


def compute_placement_quality_score(
    circuit_data: Dict[str, Any],
    layout: Dict[str, Dict[str, float]],
    openems_label: Optional[Dict[str, Any]] = None
) -> float:
    """
    Calculates a composite placement quality score in [0, 100].
    Higher is better:
      - 100 = Optimal layout (minimal wirelength, zero overlap, minimal loop area, low congestion)
      - 0 = Severe DRC violations, excessive overlap, or extreme EMI radiation.

    Calibrated against Phase 1 dataset and OpenEMS simulation ground-truth.
    """
    bw = float(circuit_data.get("board_width_mm", 50.0))
    bh = float(circuit_data.get("board_height_mm", 40.0))
    perimeter = 2.0 * (bw + bh)

    # 1. Wirelength score (40 points max)
    hpwl = compute_hpwl(circuit_data, layout)
    # Ideal heuristic HPWL is ~0.8-1.5x perimeter, bad random HPWL is >3.0x perimeter
    norm_hpwl = hpwl / max(perimeter, 1.0)
    score_hpwl = float(np.clip(40.0 - (norm_hpwl - 0.8) * 18.0, 5.0, 40.0))

    # 2. Critical loop area score (25 points max)
    loop_area = compute_critical_loop_area(circuit_data, layout)
    # Compact loops are < 25 mm^2, bad loops are > 150 mm^2
    score_loop = float(np.clip(25.0 - (loop_area / 120.0) * 20.0, 2.0, 25.0))

    # 3. Congestion score (15 points max)
    cong = compute_congestion(circuit_data, layout)
    cong_var = cong["congestion_variance"]
    score_cong = float(np.clip(15.0 - (cong_var / 5.0) * 8.0, 2.0, 15.0))

    # 4. Overlap & Boundary DRC penalties (up to -50 points deduction)
    overlap_area = compute_overlap_penalty(circuit_data, layout)
    boundary_pen = compute_boundary_penalty(circuit_data, layout)
    drc_penalty = (overlap_area * 15.0) + (boundary_pen * 2.0)

    # 5. Base composite score [0, 100]
    base_score = (score_hpwl + score_loop + score_cong + 20.0) - drc_penalty
    total_score = float(np.clip(base_score, 0.0, 100.0))

    # If OpenEMS ground-truth emi_score is supplied, blend with physical label
    if openems_label is not None and "emi_score" in openems_label:
        # Note: OpenEMS emi_score is penalty [0-100] (0 = best, 100 = worst),
        # so quality is (100 - openems_emi_score)
        openems_quality = 100.0 - float(openems_label["emi_score"])
        total_score = 0.5 * total_score + 0.5 * openems_quality

    return round(float(total_score), 2)
