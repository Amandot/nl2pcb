"""
Fast Inference Wrapper for GNN Placement Model (Phase 4).
Provides high-performance scoring and proposal functions:
  1. propose_placement(graph) -> candidate_layout
  2. score_placement(graph, layout) -> float
  3. score_placements_batch(graph, layouts) -> List[float]

Optimized for ultra-fast repetitive execution inside the NSGA-II loop (Phase 6).
"""

import os
from pathlib import Path
from typing import Dict, List, Tuple, Any, Optional, Union
import numpy as np
import torch
from torch_geometric.data import Data, Batch

from pipeline.gnn.graph_builder import circuit_to_graph
from pipeline.gnn.models import GNNPlacementModel

# Global model cache to eliminate disk I/O during NSGA-II iterations
_GLOBAL_MODEL_CACHE: Dict[str, GNNPlacementModel] = {}
DEFAULT_CHECKPOINT_PATH = Path(__file__).resolve().parent.parent.parent / "checkpoints" / "gnn_placement.pt"


def get_or_load_model(
    checkpoint_path: Optional[Union[str, Path]] = None,
    architecture: str = "graphsage",
    device: str = "cpu"
) -> GNNPlacementModel:
    """Retrieves cached model or loads trained weights from checkpoint."""
    ckpt = str(checkpoint_path or DEFAULT_CHECKPOINT_PATH)
    if ckpt in _GLOBAL_MODEL_CACHE:
        return _GLOBAL_MODEL_CACHE[ckpt]

    model = GNNPlacementModel(architecture=architecture).to(device)
    if os.path.exists(ckpt):
        try:
            state_dict = torch.load(ckpt, map_location=device)
            model.load_state_dict(state_dict)
            print(f"[+] Loaded GNN placement model from {ckpt}")
        except Exception as e:
            print(f"[!] Warning: Could not load checkpoint {ckpt} ({e}). Using initialized weights.")
    else:
        print(f"[*] Checkpoint {ckpt} not found. Running with initialized model.")

    model.eval()
    _GLOBAL_MODEL_CACHE[ckpt] = model
    return model


def _ensure_graph_data(
    graph_or_circuit: Union[Data, Dict[str, Any], Any, str, Path],
    layout: Optional[Dict[str, Dict[str, float]]] = None,
    include_layout_in_x: bool = False
) -> Data:
    """Converts input (Data, dict, CircuitSpec, or path) into a PyG Data object."""
    if isinstance(graph_or_circuit, Data):
        # If it's already a Data object and we need to update layout
        if layout is not None and include_layout_in_x:
            data = graph_or_circuit.clone()
            bw, bh = float(data.board_size[0]), float(data.board_size[1])
            x_base = data.x[:, :24]
            layout_feats = []
            for ref in data.refdes_list:
                if ref in layout:
                    lx = float(layout[ref].get("x", 0.0))
                    ly = float(layout[ref].get("y", 0.0))
                    lrot = float(layout[ref].get("rotation", 0.0))
                    layout_feats.append([
                        np.clip(lx / bw, 0.0, 1.0),
                        np.clip(ly / bh, 0.0, 1.0),
                        (lrot % 360.0) / 360.0
                    ])
                else:
                    layout_feats.append([0.5, 0.5, 0.0])
            l_tensor = torch.tensor(layout_feats, dtype=torch.float32, device=data.x.device)
            data.x = torch.cat([x_base, l_tensor], dim=-1)
            return data
        return graph_or_circuit

    return circuit_to_graph(graph_or_circuit, layout=layout, include_layout_in_x=include_layout_in_x)


def propose_placement(
    graph: Union[Data, Dict[str, Any], Any, str, Path],
    model: Optional[GNNPlacementModel] = None,
    margin_mm: float = 3.5,
    resolve_overlaps: bool = True
) -> Dict[str, Dict[str, float]]:
    """
    Proposes an initial candidate PCB placement using the trained GNN.

    Args:
        graph: Circuit representation (PyG Data, CircuitSpec, JSON dict, or file path).
        model: Optional pre-loaded GNNPlacementModel.
        margin_mm: Board boundary margin in mm.
        resolve_overlaps: If True, applies quick local push-out to resolve any bounding box overlaps.

    Returns:
        candidate_layout: Dict mapping refdes -> {"x": float, "y": float, "rotation": float}
    """
    data = _ensure_graph_data(graph, include_layout_in_x=False)
    if model is None:
        model = get_or_load_model()

    bw = float(data.board_size[0])
    bh = float(data.board_size[1])
    refdes_list = data.refdes_list
    comp_sizes = data.component_sizes.cpu().numpy()

    with torch.no_grad():
        pred_coords = model.propose(data).cpu().numpy()  # [num_nodes, 3]

    candidate_layout: Dict[str, Dict[str, float]] = {}

    for idx, ref in enumerate(refdes_list):
        norm_x, norm_y, norm_rot = pred_coords[idx]
        w, h = comp_sizes[idx]

        # Map normalized rotation to nearest 90-degree increment
        rot_deg = round(norm_rot * 4.0) % 4 * 90.0
        if int(rot_deg) % 180 != 0:
            hw, hh = h / 2.0, w / 2.0
        else:
            hw, hh = w / 2.0, h / 2.0

        # Scale [0, 1] relative positions to board dimensions within margins
        min_x = margin_mm + hw
        max_x = max(bw - margin_mm - hw, min_x)
        min_y = margin_mm + hh
        max_y = max(bh - margin_mm - hh, min_y)

        x_mm = min_x + norm_x * (max_x - min_x)
        y_mm = min_y + norm_y * (max_y - min_y)

        candidate_layout[ref] = {
            "x": round(float(x_mm), 2),
            "y": round(float(y_mm), 2),
            "rotation": float(rot_deg)
        }

    # Optional fast local overlap clearance resolution
    if resolve_overlaps:
        candidate_layout = _fast_overlap_resolution(candidate_layout, comp_sizes, refdes_list, bw, bh, margin_mm)

    return candidate_layout


def score_placement(
    graph: Union[Data, Dict[str, Any], Any, str, Path],
    layout: Dict[str, Dict[str, float]],
    model: Optional[GNNPlacementModel] = None
) -> float:
    """
    Scores a candidate placement layout using the GNN placement model.
    Optimized for single-sample inference in < 1 ms.

    Args:
        graph: Circuit representation (PyG Data, CircuitSpec, JSON dict, or file path).
        layout: Candidate layout mapping refdes -> {"x": float, "y": float, "rotation": float}.
        model: Optional pre-loaded GNNPlacementModel.

    Returns:
        score: Continuous placement quality score in [0, 100] (higher is better).
    """
    data = _ensure_graph_data(graph, layout=layout, include_layout_in_x=True)
    if model is None:
        model = get_or_load_model()

    with torch.no_grad():
        score_tensor = model.score(data)
        score_val = float(score_tensor.item())

    return round(score_val, 2)


def score_placements_batch(
    graph: Union[Data, Dict[str, Any], Any, str, Path],
    layouts: List[Dict[str, Dict[str, float]]],
    model: Optional[GNNPlacementModel] = None
) -> List[float]:
    """
    High-throughput batch placement evaluation for the NSGA-II optimization loop.
    Evaluates an entire population of candidate layouts (e.g. 100 layouts) in a single
    vectorized GNN forward pass in < 5 ms.

    Args:
        graph: Base circuit representation.
        layouts: List of candidate layouts to evaluate.
        model: Optional pre-loaded GNNPlacementModel.

    Returns:
        scores: List of float scores in [0, 100] corresponding to each layout.
    """
    if not layouts:
        return []

    base_data = _ensure_graph_data(graph, include_layout_in_x=False)
    if model is None:
        model = get_or_load_model()

    bw = float(base_data.board_size[0])
    bh = float(base_data.board_size[1])
    num_nodes = base_data.x.size(0)
    x_base = base_data.x[:, :24]
    refdes_list = base_data.refdes_list

    # Construct batch of Data objects sharing the base topology
    batch_list = []
    for layout in layouts:
        layout_feats = []
        for ref in refdes_list:
            if ref in layout:
                lx = float(layout[ref].get("x", 0.0))
                ly = float(layout[ref].get("y", 0.0))
                lrot = float(layout[ref].get("rotation", 0.0))
                layout_feats.append([
                    np.clip(lx / bw, 0.0, 1.0),
                    np.clip(ly / bh, 0.0, 1.0),
                    (lrot % 360.0) / 360.0
                ])
            else:
                layout_feats.append([0.5, 0.5, 0.0])

        l_tensor = torch.tensor(layout_feats, dtype=torch.float32, device=x_base.device)
        x_with_layout = torch.cat([x_base, l_tensor], dim=-1)

        d = Data(
            x=x_with_layout,
            edge_index=base_data.edge_index,
            edge_attr=base_data.edge_attr
        )
        batch_list.append(d)

    batched_data = Batch.from_data_list(batch_list)

    with torch.no_grad():
        scores_tensor = model.score(batched_data)  # [num_layouts, 1]
        scores_np = scores_tensor.view(-1).cpu().numpy()

    return [round(float(s), 2) for s in scores_np]


def _fast_overlap_resolution(
    layout: Dict[str, Dict[str, float]],
    comp_sizes: np.ndarray,
    refdes_list: List[str],
    board_w: float,
    board_h: float,
    margin_mm: float,
    max_passes: int = 15,
    clearance: float = 0.8
) -> Dict[str, Dict[str, float]]:
    """
    Lightweight spring/repulsion relaxation to resolve bounding box overlaps
    while respecting board boundaries.
    """
    coords = {ref: [layout[ref]["x"], layout[ref]["y"], layout[ref]["rotation"]] for ref in refdes_list}
    n = len(refdes_list)

    for _ in range(max_passes):
        moved = False
        for i in range(n):
            ref_i = refdes_list[i]
            w_i, h_i = comp_sizes[i]
            rot_i = coords[ref_i][2]
            if int(rot_i) % 180 != 0:
                w_i, h_i = h_i, w_i
            hw_i, hh_i = (w_i / 2.0) + (clearance / 2.0), (h_i / 2.0) + (clearance / 2.0)

            for j in range(i + 1, n):
                ref_j = refdes_list[j]
                w_j, h_j = comp_sizes[j]
                rot_j = coords[ref_j][2]
                if int(rot_j) % 180 != 0:
                    w_j, h_j = h_j, w_j
                hw_j, hh_j = (w_j / 2.0) + (clearance / 2.0), (h_j / 2.0) + (clearance / 2.0)

                dx = coords[ref_j][0] - coords[ref_i][0]
                dy = coords[ref_j][1] - coords[ref_i][1]
                min_dx = hw_i + hw_j
                min_dy = hh_i + hh_j

                overlap_x = min_dx - abs(dx)
                overlap_y = min_dy - abs(dy)

                if overlap_x > 0.0 and overlap_y > 0.0:
                    moved = True
                    # Push along axis of minimum overlap
                    if overlap_x < overlap_y:
                        shift = (overlap_x / 2.0) + 0.1
                        sign = 1.0 if dx >= 0.0 else -1.0
                        coords[ref_j][0] += shift * sign
                        coords[ref_i][0] -= shift * sign
                    else:
                        shift = (overlap_y / 2.0) + 0.1
                        sign = 1.0 if dy >= 0.0 else -1.0
                        coords[ref_j][1] += shift * sign
                        coords[ref_i][1] -= shift * sign

                    # Clamp to board limits
                    coords[ref_i][0] = float(np.clip(coords[ref_i][0], margin_mm + hw_i, board_w - margin_mm - hw_i))
                    coords[ref_i][1] = float(np.clip(coords[ref_i][1], margin_mm + hh_i, board_h - margin_mm - hh_i))
                    coords[ref_j][0] += 0.0
                    coords[ref_j][0] = float(np.clip(coords[ref_j][0], margin_mm + hw_j, board_w - margin_mm - hw_j))
                    coords[ref_j][1] = float(np.clip(coords[ref_j][1], margin_mm + hh_j, board_h - margin_mm - hh_j))

        if not moved:
            break

    result = {}
    for ref, (x, y, rot) in coords.items():
        result[ref] = {
            "x": round(float(x), 2),
            "y": round(float(y), 2),
            "rotation": float(rot)
        }
    return result
