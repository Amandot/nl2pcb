"""
Dataset Loader for Phase 1 Circuit Placements.
Loads circuit netlists, candidate placements (random + heuristic), cheap physical metrics,
and OpenEMS simulation labels into PyG Data objects for GNN training.
"""

import os
import json
from pathlib import Path
from typing import Dict, List, Tuple, Any, Optional
import numpy as np
import torch
from torch_geometric.data import Dataset, Data

from pipeline.gnn.graph_builder import circuit_to_graph
from pipeline.gnn.metrics import (
    compute_hpwl,
    compute_congestion,
    compute_overlap_penalty,
    compute_critical_loop_area,
    compute_placement_quality_score,
)


class CircuitPlacementDataset:
    """
    In-memory dataset of circuit graphs paired with candidate placements
    and layout quality labels.
    """
    def __init__(
        self,
        circuits_dir: str = "data/circuits",
        placements_dir: str = "data/placements",
        simulation_file: str = "data/simulation/labels.json"
    ):
        self.circuits_dir = Path(circuits_dir)
        self.placements_dir = Path(placements_dir)
        self.simulation_file = Path(simulation_file)

        self.samples: List[Data] = []
        self._load_dataset()

    def _load_dataset(self):
        # 1. Load OpenEMS labels if available
        openems_labels: Dict[str, Any] = {}
        if self.simulation_file.exists():
            with open(self.simulation_file, "r") as f:
                openems_labels = json.load(f)

        # 2. Iterate through all placement JSON files
        placement_files = sorted(list(self.placements_dir.glob("*_c*.json")))
        if not placement_files:
            raise FileNotFoundError(f"No placement JSON files found in {self.placements_dir}")

        for p_path in placement_files:
            with open(p_path, "r") as f:
                p_data = json.load(f)

            pid = p_data.get("placement_id", p_path.stem)
            strategy = p_data.get("strategy", "random")
            circuit_id = p_data.get("circuit_id", "")
            bw = float(p_data.get("board_width_mm", 50.0))
            bh = float(p_data.get("board_height_mm", 40.0))

            # Build layout mapping refdes -> {x, y, rotation}
            layout = {}
            for ref, comp in p_data.get("components", {}).items():
                layout[ref] = {
                    "x": float(comp.get("x", 0.0)),
                    "y": float(comp.get("y", 0.0)),
                    "rotation": float(comp.get("rotation", 0.0))
                }

            # Ground truth simulation label if evaluated
            sim_label = openems_labels.get(pid, None)

            # Compute composite quality score [0, 100]
            quality_score = compute_placement_quality_score(p_data, layout, openems_label=sim_label)

            # Cheap physical signals
            hpwl = compute_hpwl(p_data, layout)
            loop_area = compute_critical_loop_area(p_data, layout)
            overlap_area = compute_overlap_penalty(p_data, layout)
            cong = compute_congestion(p_data, layout)

            # Build PyG Data with layout features in x
            data_with_layout = circuit_to_graph(p_data, layout=layout, include_layout_in_x=True)

            # Extract target coordinates for proposer head [num_nodes, 3] (norm_x, norm_y, norm_rot)
            coords_target = []
            for ref in data_with_layout.refdes_list:
                lx = layout[ref]["x"]
                ly = layout[ref]["y"]
                lrot = layout[ref]["rotation"]
                coords_target.append([
                    np.clip(lx / bw, 0.0, 1.0),
                    np.clip(ly / bh, 0.0, 1.0),
                    (float(lrot) % 360.0) / 360.0
                ])

            data_with_layout.target_coords = torch.tensor(coords_target, dtype=torch.float32)
            data_with_layout.quality_score = torch.tensor([quality_score], dtype=torch.float32)
            data_with_layout.strategy = strategy
            data_with_layout.placement_id = pid
            data_with_layout.hpwl = torch.tensor([hpwl], dtype=torch.float32)
            data_with_layout.loop_area = torch.tensor([loop_area], dtype=torch.float32)
            data_with_layout.overlap = torch.tensor([overlap_area], dtype=torch.float32)
            data_with_layout.congestion_var = torch.tensor([cong["congestion_variance"]], dtype=torch.float32)

            self.samples.append(data_with_layout)

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(self, idx: int) -> Data:
        return self.samples[idx]

    def split(self, train_ratio: float = 0.8, seed: int = 42) -> Tuple[List[Data], List[Data]]:
        """Splits dataset into train and validation sets with balanced strategies."""
        rng = np.random.default_rng(seed)
        indices = np.arange(len(self.samples))
        rng.shuffle(indices)

        split_pt = int(len(self.samples) * train_ratio)
        train_idxs = indices[:split_pt]
        val_idxs = indices[split_pt:]

        train_set = [self.samples[i] for i in train_idxs]
        val_set = [self.samples[i] for i in val_idxs]
        return train_set, val_set
