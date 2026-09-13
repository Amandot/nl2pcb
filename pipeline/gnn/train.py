"""
Training Script for NL2PCB GNN Placement Model (Phase 4).
Trains GraphSAGE / GAT on Phase 1 dataset to:
  1. Predict placement quality score (surrogate objective for NSGA-II)
  2. Propose relative component coordinates (warm start candidate generator)

Saves trained model checkpoints to checkpoints/gnn_placement.pt.
"""

import os
import sys
import time
import json
import argparse
from pathlib import Path
from typing import Dict, List, Tuple, Any
import numpy as np
import torch
import torch.nn as nn
from torch.optim import AdamW
from torch.optim.lr_scheduler import CosineAnnealingLR
from torch_geometric.data import Batch

from pipeline.gnn.dataset import CircuitPlacementDataset
from pipeline.gnn.models import GNNPlacementModel


def evaluate(
    model: GNNPlacementModel,
    val_loader: List[Any],
    device: str = "cpu"
) -> Dict[str, float]:
    """Evaluates placement scorer and proposer on validation set."""
    model.eval()
    score_errors = []
    coord_errors = []

    with torch.no_grad():
        for sample in val_loader:
            batch = sample.to(device)
            # 1. Scorer evaluation
            pred_score = model.score(batch).view(-1)
            target_score = batch.quality_score.view(-1).to(device)
            err = torch.abs(pred_score - target_score).mean().item()
            score_errors.append(err)

            # 2. Proposer evaluation (evaluated on heuristic placements)
            if hasattr(batch, "target_coords") and batch.strategy == "heuristic":
                pred_coords = model.propose(batch)
                target_coords = batch.target_coords.to(device)
                coord_err = torch.mean(torch.norm(pred_coords[:, :2] - target_coords[:, :2], dim=-1)).item()
                coord_errors.append(coord_err)

    mean_score_mae = float(np.mean(score_errors)) if score_errors else 0.0
    mean_coord_err = float(np.mean(coord_errors)) if coord_errors else 0.0

    return {
        "val_score_mae": round(mean_score_mae, 3),
        "val_coord_error": round(mean_coord_err, 4)
    }


def train_gnn_model(
    circuits_dir: str = "data/circuits",
    placements_dir: str = "data/placements",
    simulation_file: str = "data/simulation/labels.json",
    output_dir: str = "checkpoints",
    architecture: str = "graphsage",
    epochs: int = 50,
    lr: float = 1e-3,
    hidden_channels: int = 64,
    num_layers: int = 3,
    train_ratio: float = 0.8,
    seed: int = 42,
    device: str = "cpu"
) -> Dict[str, Any]:
    """End-to-end training loop for GNN Placement Model."""
    torch.manual_seed(seed)
    np.random.seed(seed)

    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    print("=" * 70)
    print(f"       NL2PCB PHASE 4 — GNN PLACEMENT MODEL TRAINING ({architecture.upper()})")
    print("=" * 70)

    # 1. Load Dataset
    print(f"[*] Loading Phase 1 dataset from {placements_dir}...")
    dataset = CircuitPlacementDataset(
        circuits_dir=circuits_dir,
        placements_dir=placements_dir,
        simulation_file=simulation_file
    )
    train_data, val_data = dataset.split(train_ratio=train_ratio, seed=seed)
    print(f"[+] Dataset loaded: {len(dataset)} total placements ({len(train_data)} train, {len(val_data)} val)")

    # 2. Instantiate Model
    model = GNNPlacementModel(
        architecture=architecture,
        base_node_channels=24,
        layout_node_channels=27,
        edge_channels=12,
        hidden_channels=hidden_channels,
        num_layers=num_layers
    ).to(device)

    total_params = sum(p.numel() for p in model.parameters() if p.requires_grad)
    print(f"[+] Model instantiated: {total_params:,} trainable parameters")

    optimizer = AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    scheduler = CosineAnnealingLR(optimizer, T_max=epochs, eta_min=1e-5)
    criterion_score = nn.SmoothL1Loss()
    criterion_coords = nn.MSELoss()

    best_val_mae = float("inf")
    best_checkpoint_file = out_path / "gnn_placement.pt"
    history = []

    print("\n[*] Starting GNN training across epochs...")
    t_start = time.time()

    for epoch in range(1, epochs + 1):
        model.train()
        train_score_losses = []
        train_coord_losses = []

        # Shuffle training set
        indices = np.random.permutation(len(train_data))

        # Mini-batching: group 8 graph samples per batch
        batch_size = 8
        for i in range(0, len(indices), batch_size):
            batch_indices = indices[i:i + batch_size]
            batch_samples = [train_data[idx] for idx in batch_indices]
            batch = Batch.from_data_list(batch_samples).to(device)

            optimizer.zero_grad()

            # 1. Scorer loss
            pred_scores = model.score(batch).view(-1)
            target_scores = batch.quality_score.view(-1).to(device)
            loss_score = criterion_score(pred_scores, target_scores)

            # 2. Proposer loss on heuristic placements
            heuristic_nodes = []
            heuristic_targets = []
            node_offset = 0
            for s in batch_samples:
                num_n = s.x.size(0)
                if s.strategy == "heuristic" and hasattr(s, "target_coords"):
                    heuristic_nodes.extend(range(node_offset, node_offset + num_n))
                    heuristic_targets.append(s.target_coords)
                node_offset += num_n

            if heuristic_nodes and heuristic_targets:
                pred_coords = model.propose(batch)
                h_pred = pred_coords[heuristic_nodes, :2]
                h_target = torch.cat(heuristic_targets, dim=0).to(device)[:, :2]
                loss_coords = criterion_coords(h_pred, h_target)
            else:
                loss_coords = torch.tensor(0.0, device=device)

            # Combined multi-task objective
            loss_total = loss_score + (100.0 * loss_coords)
            loss_total.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=2.0)
            optimizer.step()

            train_score_losses.append(loss_score.item())
            if loss_coords.item() > 0.0:
                train_coord_losses.append(loss_coords.item())

        scheduler.step()

        # Validation evaluation
        metrics = evaluate(model, val_data, device=device)
        val_mae = metrics["val_score_mae"]
        val_coord = metrics["val_coord_error"]
        mean_train_loss = float(np.mean(train_score_losses))

        history.append({
            "epoch": epoch,
            "train_loss": round(mean_train_loss, 4),
            "val_score_mae": val_mae,
            "val_coord_err": val_coord
        })

        if epoch % 10 == 0 or epoch == 1 or epoch == epochs:
            print(f"  Epoch {epoch:02d}/{epochs:02d} | Train Loss: {mean_train_loss:.4f} | Val Score MAE: {val_mae:.2f} pts | Val Coord Err: {val_coord:.4f}")

        # Save best model
        if val_mae < best_val_mae:
            best_val_mae = val_mae
            torch.save(model.state_dict(), best_checkpoint_file)

    total_time = time.time() - t_start
    print(f"\n[+] Training completed in {total_time:.2f}s!")
    print(f"[+] Best Validation Quality Score MAE: {best_val_mae:.2f} points (out of 100)")
    print(f"[+] Checkpoint saved to {best_checkpoint_file}")

    # Save metadata
    metadata = {
        "architecture": architecture,
        "epochs": epochs,
        "best_val_mae": best_val_mae,
        "parameters": total_params,
        "hidden_channels": hidden_channels,
        "num_layers": num_layers,
        "training_time_s": round(total_time, 2),
        "total_samples": len(dataset),
        "train_samples": len(train_data),
        "val_samples": len(val_data),
        "history": history
    }
    meta_file = out_path / "gnn_metadata.json"
    with open(meta_file, "w") as f:
        json.dump(metadata, f, indent=2)
    print(f"[+] Training metadata saved to {meta_file}")

    return metadata


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Train GNN Placement Model for NL2PCB")
    parser.add_argument("--architecture", type=str, default="graphsage", choices=["graphsage", "gat"])
    parser.add_argument("--epochs", type=int, default=50)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--hidden-channels", type=int, default=64)
    parser.add_argument("--num-layers", type=int, default=3)
    parser.add_argument("--seed", type=int, default=42)

    args = parser.parse_args()
    train_gnn_model(
        architecture=args.architecture,
        epochs=args.epochs,
        lr=args.lr,
        hidden_channels=args.hidden_channels,
        num_layers=args.num_layers,
        seed=args.seed
    )
