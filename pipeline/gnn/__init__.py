"""
GNN Placement Model Package for NL2PCB (Phase 4).
Exposes circuit graph representation, GraphSAGE & GAT neural models,
fast scoring / proposal functions, and dataset loading utilities.
"""

from pipeline.gnn.graph_builder import (
    circuit_to_graph,
    extract_node_features,
    extract_edge_features,
    COMPONENT_TYPES,
    NET_TYPES,
)
from pipeline.gnn.metrics import (
    compute_hpwl,
    compute_congestion,
    compute_overlap_penalty,
    compute_boundary_penalty,
    compute_critical_loop_area,
    compute_placement_quality_score,
)
from pipeline.gnn.models import (
    GNNPlacementModel,
    CircuitGraphSAGE,
    CircuitGAT,
    PlacementProposerHead,
    PlacementQualityScorerHead,
)
from pipeline.gnn.dataset import CircuitPlacementDataset
from pipeline.gnn.inference import (
    propose_placement,
    score_placement,
    score_placements_batch,
    get_or_load_model,
)

__all__ = [
    "circuit_to_graph",
    "extract_node_features",
    "extract_edge_features",
    "COMPONENT_TYPES",
    "NET_TYPES",
    "compute_hpwl",
    "compute_congestion",
    "compute_overlap_penalty",
    "compute_boundary_penalty",
    "compute_critical_loop_area",
    "compute_placement_quality_score",
    "GNNPlacementModel",
    "CircuitGraphSAGE",
    "CircuitGAT",
    "PlacementProposerHead",
    "PlacementQualityScorerHead",
    "CircuitPlacementDataset",
    "propose_placement",
    "score_placement",
    "score_placements_batch",
    "get_or_load_model",
]
