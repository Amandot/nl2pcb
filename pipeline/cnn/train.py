"""
Training and Validation Script for CNN EMI Surrogate Model (Phase 5).
Trains LayoutResNet on OpenEMS-labeled PCB layout images, evaluates calibration
against the held-out test set, and saves model checkpoints.
"""

import os
import sys
import time
import json
import argparse
from pathlib import Path
from typing import Dict, Any, List, Tuple
import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import DataLoader
from torch.optim import AdamW
from torch.optim.lr_scheduler import CosineAnnealingLR

from pipeline.cnn.models import LayoutResNet
from pipeline.cnn.dataset import build_splits, EMILayoutDataset
from pipeline.cnn.calibration import CalibrationTracker, DriftDetector, CalibrationReport


def evaluate_model(
    model: LayoutResNet,
    dataset: EMILayoutDataset,
    device: str = "cpu"
) -> Tuple[CalibrationReport, np.ndarray, np.ndarray]:
    """Runs evaluation over a dataset and returns calibration report."""
    model.eval()
    loader = DataLoader(dataset, batch_size=8, shuffle=False)

    preds_score = []
    targets_score = []

    with torch.no_grad():
        for batch in loader:
            imgs = batch["image"].to(device)
            target = batch["emi_score"].view(-1).numpy()
            pred = model(imgs).view(-1).cpu().numpy()

            preds_score.extend(pred)
            targets_score.extend(target)

    preds_np = np.array(preds_score)
    targets_np = np.array(targets_score)
    report = CalibrationTracker.evaluate_predictions(preds_np, targets_np)
    return report, preds_np, targets_np


def train_cnn_surrogate(
    rendered_dir: str = "data/rendered",
    labels_file: str = "data/simulation/labels.json",
    output_dir: str = "checkpoints",
    epochs: int = 60,
    batch_size: int = 8,
    lr: float = 1e-3,
    dropout_p: float = 0.2,
    seed: int = 42,
    device: str = "cpu"
) -> Dict[str, Any]:
    """End-to-end training and calibration workflow."""
    torch.manual_seed(seed)
    np.random.seed(seed)

    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    print("=" * 70)
    print("      NL2PCB PHASE 5 — CNN EMI/CROSSTALK SURROGATE MODEL TRAINING      ")
    print("=" * 70)

    # 1. Prepare Stratified Train, Val, and Held-out Test Splits
    print(f"[*] Loading OpenEMS labels and layout images from {rendered_dir}...")
    train_ds, val_ds, test_ds, split_info = build_splits(
        rendered_dir=rendered_dir,
        labels_file=labels_file,
        train_ratio=0.70,
        val_ratio=0.16,
        test_ratio=0.14,
        seed=seed
    )
    print(f"[+] Dataset Split Summary:")
    print(f"    • Train set:    {len(train_ds)} samples (with flips, rotations, and jitter augmentation)")
    print(f"    • Val set:      {len(val_ds)} samples")
    print(f"    • Held-out Test:{len(test_ds)} samples (completely held out for calibration)")
    print(f"    • Topologies:   {split_info['topologies']}")

    # 2. Instantiate Compact LayoutResNet
    model = LayoutResNet(in_channels=4, base_channels=32, dropout_p=dropout_p).to(device)
    total_params = sum(p.numel() for p in model.parameters() if p.requires_grad)
    print(f"[+] Instantiated LayoutResNet: {total_params:,} trainable parameters")

    train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True)
    optimizer = AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    scheduler = CosineAnnealingLR(optimizer, T_max=epochs, eta_min=1e-5)

    criterion_score = nn.SmoothL1Loss()
    criterion_rad = nn.MSELoss()
    criterion_xtalk = nn.MSELoss()

    best_val_mae = float("inf")
    best_checkpoint_file = out_path / "cnn_surrogate.pt"
    history = []

    print("\n[*] Starting training loop...")
    t_start = time.time()

    for epoch in range(1, epochs + 1):
        model.train()
        train_losses = []

        for batch in train_loader:
            imgs = batch["image"].to(device)
            target_score = batch["emi_score"].to(device)
            target_rad = batch["emi_dBuV_m"].to(device)
            target_xtalk = batch["crosstalk_s21_dB"].to(device)

            optimizer.zero_grad()

            pred_score, pred_rad, pred_xtalk = model(imgs, return_physical_metrics=True)

            loss_score = criterion_score(pred_score, target_score)
            loss_rad = criterion_rad(pred_rad / 100.0, target_rad / 100.0)
            loss_xtalk = criterion_xtalk(pred_xtalk / 50.0, target_xtalk / 50.0)

            total_loss = loss_score + (5.0 * loss_rad) + (5.0 * loss_xtalk)
            total_loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=2.0)
            optimizer.step()

            train_losses.append(total_loss.item())

        scheduler.step()

        # Validation evaluation
        val_report, _, _ = evaluate_model(model, val_ds, device=device)
        train_loss_avg = float(np.mean(train_losses))

        history.append({
            "epoch": epoch,
            "train_loss": round(train_loss_avg, 4),
            "val_mae": round(val_report.mae, 3),
            "val_rmse": round(val_report.rmse, 3),
            "val_r2": round(val_report.r2, 4)
        })

        if epoch % 10 == 0 or epoch == 1 or epoch == epochs:
            print(f"  Epoch {epoch:02d}/{epochs:02d} | Train Loss: {train_loss_avg:.4f} | Val MAE: {val_report.mae:.2f} pts | Val R²: {val_report.r2:.3f}")

        # Save best model
        if val_report.mae < best_val_mae:
            best_val_mae = val_report.mae
            torch.save(model.state_dict(), best_checkpoint_file)

    training_time = time.time() - t_start
    print(f"\n[+] Training completed in {training_time:.2f}s!")
    print(f"[+] Best Validation MAE: {best_val_mae:.2f} points")

    # 3. Comprehensive Calibration on Held-out Test Set
    print("\n" + "=" * 70)
    print("      HELD-OUT TEST SET EVALUATION & CALIBRATION ANALYSIS       ")
    print("=" * 70)
    # Load best checkpoint
    model.load_state_dict(torch.load(best_checkpoint_file, map_location=device))
    test_report, test_preds, test_targets = evaluate_model(model, test_ds, device=device)

    print(f"  • Held-out Test Samples: {test_report.num_samples}")
    print(f"  • Test Mean Absolute Error (MAE): {test_report.mae:.2f} points (out of 100)")
    print(f"  • Test Root Mean Squared Error (RMSE): {test_report.rmse:.2f} points")
    print(f"  • Pearson Correlation (r): {test_report.pearson_r:.3f}")
    print(f"  • R² Determination Coefficient: {test_report.r2:.3f}")
    print(f"  • Expected Calibration Error (ECE): {test_report.ece:.3f}")
    print(f"  • Max Prediction Error: {test_report.max_error:.2f} points")
    print(f"  • Optimizer Drift Detected: {test_report.drift_detected}")

    # 4. Log Calibration Report
    detector = DriftDetector(log_file=str(out_path / "cnn_calibration_log.json"))
    detector.log_agreement(
        stage="held_out_test_evaluation",
        report=test_report,
        metadata={
            "held_out_ids": split_info["held_out_test_ids"],
            "test_predictions": [round(float(p), 2) for p in test_preds],
            "test_targets": [round(float(t), 2) for t in test_targets]
        }
    )
    print(f"[+] Calibration log saved to {out_path / 'cnn_calibration_log.json'}")

    # 5. Save Metadata
    metadata = {
        "model_type": "LayoutResNet",
        "parameters": total_params,
        "epochs": epochs,
        "training_time_s": round(training_time, 2),
        "split_info": split_info,
        "best_val_mae": round(best_val_mae, 3),
        "test_metrics": test_report.to_dict(),
        "checkpoint": str(best_checkpoint_file),
        "history": history
    }
    meta_file = out_path / "cnn_metadata.json"
    with open(meta_file, "w") as f:
        json.dump(metadata, f, indent=2)
    print(f"[+] Training metadata saved to {meta_file}")

    return metadata


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Train CNN EMI Surrogate for NL2PCB")
    parser.add_argument("--epochs", type=int, default=60)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--seed", type=int, default=42)

    args = parser.parse_args()
    train_cnn_surrogate(
        epochs=args.epochs,
        batch_size=args.batch_size,
        lr=args.lr,
        seed=args.seed
    )
