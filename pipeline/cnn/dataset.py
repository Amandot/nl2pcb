"""
Dataset Loader for Multi-Channel PCB Layout Images and OpenEMS EM Labels (Phase 5).
Loads (4, 256, 256) float32 layout tensors paired with ground-truth simulation labels:
  - emi_score [0, 100]
  - emi_dBuV_m
  - crosstalk_s21_dB
Provides stratified train, validation, and held-out test splits.
"""

import os
import json
from pathlib import Path
from typing import Dict, List, Tuple, Any, Optional
import numpy as np
import torch
from torch.utils.data import Dataset


class EMILayoutDataset(Dataset):
    """
    PyTorch Dataset for multi-channel layout tensors and OpenEMS electromagnetic labels.
    """
    def __init__(
        self,
        samples: List[Dict[str, Any]],
        augment: bool = False
    ):
        self.samples = samples
        self.augment = augment

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(self, idx: int) -> Dict[str, torch.Tensor]:
        item = self.samples[idx]
        npy_path = item["npy_path"]

        # Load [4, 256, 256] layout tensor
        img = np.load(npy_path).astype(np.float32)

        # Apply data augmentations (D4 symmetry group: flips + 90-deg rotations)
        if self.augment:
            if np.random.rand() > 0.5:
                img = np.flip(img, axis=2).copy()  # Horizontal flip
            if np.random.rand() > 0.5:
                img = np.flip(img, axis=1).copy()  # Vertical flip
            k = int(np.random.choice([0, 1, 2, 3]))
            if k > 0:
                img = np.rot90(img, k=k, axes=(1, 2)).copy()
            # Small sensor noise
            noise = np.random.normal(0.0, 0.01, img.shape).astype(np.float32)
            img = np.clip(img + noise, 0.0, 1.0)

        tensor_img = torch.from_numpy(img)

        return {
            "image": tensor_img,
            "emi_score": torch.tensor([float(item["emi_score"])], dtype=torch.float32),
            "emi_dBuV_m": torch.tensor([float(item["emi_dBuV_m"])], dtype=torch.float32),
            "crosstalk_s21_dB": torch.tensor([float(item["crosstalk_s21_dB"])], dtype=torch.float32),
            "placement_id": item["placement_id"],
            "topology": item["topology"],
            "strategy": item["strategy"]
        }


def build_splits(
    rendered_dir: str = "data/rendered",
    labels_file: str = "data/simulation/labels.json",
    train_ratio: float = 0.70,
    val_ratio: float = 0.16,
    test_ratio: float = 0.14,
    seed: int = 42
) -> Tuple[EMILayoutDataset, EMILayoutDataset, EMILayoutDataset, Dict[str, Any]]:
    """
    Builds stratified train, validation, and held-out test splits from OpenEMS-labeled subset.
    """
    r_path = Path(rendered_dir)
    l_path = Path(labels_file)

    if not l_path.exists():
        raise FileNotFoundError(f"OpenEMS labels file not found: {labels_file}")

    with open(l_path, "r") as f:
        labels_dict = json.load(f)

    # Collect matched samples with existing .npy tensor files
    matched_samples = []
    topologies = set()

    for pid, label_info in labels_dict.items():
        npy_file = r_path / f"{pid}.npy"
        if npy_file.exists():
            topo = label_info.get("topology", pid.split("_")[0])
            topologies.add(topo)
            matched_samples.append({
                "placement_id": pid,
                "npy_path": str(npy_file),
                "emi_score": float(label_info.get("emi_score", 50.0)),
                "emi_dBuV_m": float(label_info.get("emi_dBuV_m", 150.0)),
                "crosstalk_s21_dB": float(label_info.get("crosstalk_s21_dB", -20.0)),
                "topology": topo,
                "strategy": label_info.get("strategy", "heuristic")
            })

    if len(matched_samples) < 10:
        raise ValueError(f"Insufficient matched OpenEMS samples: found {len(matched_samples)}")

    # Stratify by topology to ensure all circuit types are represented in train, val, test
    rng = np.random.default_rng(seed)
    train_samples, val_samples, test_samples = [], [], []

    topo_groups: Dict[str, List[Dict[str, Any]]] = {}
    for s in matched_samples:
        topo_groups.setdefault(s["topology"], []).append(s)

    for topo, group in sorted(topo_groups.items()):
        indices = np.arange(len(group))
        rng.shuffle(indices)

        n = len(group)
        n_train = max(1, int(round(n * train_ratio)))
        n_val = max(1, int(round(n * val_ratio)))
        n_test = n - n_train - n_val
        if n_test <= 0:
            n_test = 1
            if n_train > 1:
                n_train -= 1

        for idx in indices[:n_train]:
            train_samples.append(group[idx])
        for idx in indices[n_train:n_train + n_val]:
            val_samples.append(group[idx])
        for idx in indices[n_train + n_val:]:
            test_samples.append(group[idx])

    train_ds = EMILayoutDataset(train_samples, augment=True)
    val_ds = EMILayoutDataset(val_samples, augment=False)
    test_ds = EMILayoutDataset(test_samples, augment=False)

    split_info = {
        "total_labeled": len(matched_samples),
        "train_count": len(train_samples),
        "val_count": len(val_samples),
        "test_count": len(test_samples),
        "topologies": sorted(list(topologies)),
        "held_out_test_ids": [s["placement_id"] for s in test_samples]
    }

    return train_ds, val_ds, test_ds, split_info
