"""
Calibration Tracking, Reliability Analysis, and Drift Detection for CNN Surrogate (Phase 5).
Addresses the critical failure mode where false surrogate confidence silently misguides NSGA-II.
Provides:
  1. CalibrationTracker: Evaluates MAE, RMSE, Pearson r, R2, and Expected Calibration Error (ECE).
  2. DriftDetector: Re-runs OpenEMS periodically on optimizer-selected candidates to catch drift
     and logs CNN-vs-OpenEMS agreement to checkpoints/cnn_calibration_log.json.
"""

import os
import json
import time
import math
from pathlib import Path
from typing import Dict, List, Tuple, Any, Optional
import numpy as np
import torch

from pipeline.topologies.base import CircuitSpec
from pipeline.simulation.openems_solver import OpenEMSSolver
from pipeline.rendering.rasterizer import LayoutRasterizer


class CalibrationReport:
    """Structured container for calibration metrics and drift assessment."""
    def __init__(
        self,
        mae: float,
        rmse: float,
        r2: float,
        pearson_r: float,
        ece: float,
        max_error: float,
        num_samples: int,
        drift_detected: bool = False,
        reliability_bins: Optional[List[Dict[str, float]]] = None
    ):
        self.mae = mae
        self.rmse = rmse
        self.r2 = r2
        self.pearson_r = pearson_r
        self.ece = ece
        self.max_error = max_error
        self.num_samples = num_samples
        self.drift_detected = drift_detected
        self.reliability_bins = reliability_bins or []

    def to_dict(self) -> Dict[str, Any]:
        return {
            "mae": round(self.mae, 3),
            "rmse": round(self.rmse, 3),
            "r2": round(self.r2, 4),
            "pearson_r": round(self.pearson_r, 4),
            "ece": round(self.ece, 4),
            "max_error": round(self.max_error, 3),
            "num_samples": self.num_samples,
            "drift_detected": self.drift_detected,
            "reliability_bins": self.reliability_bins
        }


class CalibrationTracker:
    """
    Computes statistical calibration, correlation, and expected calibration error (ECE).
    """
    @staticmethod
    def evaluate_predictions(
        y_pred: np.ndarray,
        y_true: np.ndarray,
        num_bins: int = 5,
        drift_threshold_mae: float = 8.0
    ) -> CalibrationReport:
        """
        Computes calibration report comparing CNN predictions against OpenEMS ground-truth.
        """
        y_p = np.asarray(y_pred, dtype=np.float64).flatten()
        y_t = np.asarray(y_true, dtype=np.float64).flatten()

        n = len(y_p)
        if n == 0:
            return CalibrationReport(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0)

        errors = np.abs(y_p - y_t)
        mae = float(np.mean(errors))
        rmse = float(np.sqrt(np.mean((y_p - y_t) ** 2)))
        max_err = float(np.max(errors))

        # R2 score
        ss_tot = np.sum((y_t - np.mean(y_t)) ** 2)
        ss_res = np.sum((y_t - y_p) ** 2)
        r2 = float(1.0 - (ss_res / max(ss_tot, 1e-8)))

        # Pearson correlation
        if np.std(y_p) > 1e-6 and np.std(y_t) > 1e-6:
            r = float(np.corrcoef(y_p, y_t)[0, 1])
        else:
            r = 0.0

        # Expected Calibration Error (ECE) across binned prediction intervals
        # Bin ranges from 0 to 100
        bin_edges = np.linspace(0.0, 100.0, num_bins + 1)
        ece = 0.0
        reliability_bins = []

        for b in range(num_bins):
            low, high = bin_edges[b], bin_edges[b + 1]
            mask = (y_p >= low) & (y_p < high if b < num_bins - 1 else y_p <= high)
            bin_count = int(np.sum(mask))
            if bin_count > 0:
                bin_pred_mean = float(np.mean(y_p[mask]))
                bin_true_mean = float(np.mean(y_t[mask]))
                bin_gap = abs(bin_pred_mean - bin_true_mean)
                ece += (bin_count / n) * bin_gap
                reliability_bins.append({
                    "bin": f"[{low:.0f}-{high:.0f}]",
                    "count": bin_count,
                    "avg_pred": round(bin_pred_mean, 2),
                    "avg_true": round(bin_true_mean, 2),
                    "gap": round(bin_gap, 2)
                })

        drift_detected = mae > drift_threshold_mae

        return CalibrationReport(
            mae=mae,
            rmse=rmse,
            r2=r2,
            pearson_r=r,
            ece=ece,
            max_error=max_err,
            num_samples=n,
            drift_detected=drift_detected,
            reliability_bins=reliability_bins
        )


class DriftDetector:
    """
    Monitors model agreement with OpenEMS simulation during optimization.
    Periodically re-runs OpenEMS on candidate layouts selected by the optimizer
    to detect optimizer exploitation and data drift.
    """
    def __init__(
        self,
        log_file: str = "checkpoints/cnn_calibration_log.json",
        drift_threshold_mae: float = 10.0
    ):
        self.log_file = Path(log_file)
        self.log_file.parent.mkdir(parents=True, exist_ok=True)
        self.drift_threshold_mae = drift_threshold_mae
        self.history: List[Dict[str, Any]] = self._load_history()

    def _load_history(self) -> List[Dict[str, Any]]:
        if self.log_file.exists():
            try:
                with open(self.log_file, "r") as f:
                    return json.load(f)
            except Exception:
                return []
        return []

    def log_agreement(
        self,
        stage: str,
        report: CalibrationReport,
        metadata: Optional[Dict[str, Any]] = None
    ):
        """Appends calibration record to log file."""
        entry = {
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "stage": stage,
            "metrics": report.to_dict(),
            "metadata": metadata or {}
        }
        self.history.append(entry)
        with open(self.log_file, "w") as f:
            json.dump(self.history, f, indent=2)

    def verify_optimizer_candidates_with_openems(
        self,
        candidates: List[Tuple[CircuitSpec, Dict[str, Any]]],
        cnn_model: Any,
        device: str = "cpu",
        max_evals: int = 5
    ) -> Dict[str, Any]:
        """
        Periodically called during NSGA-II to evaluate top candidates with OpenEMS.
        Compares CNN surrogate prediction against ground truth physics to catch drift.

        Args:
            candidates: List of (CircuitSpec, candidate_dict) pairs selected by optimizer.
            cnn_model: Trained LayoutResNet model.
            max_evals: Number of candidates to simulate with OpenEMS.

        Returns:
            Dict containing comparison results and drift alert status.
        """
        solver = OpenEMSSolver()
        rasterizer = LayoutRasterizer(image_size=256)

        cnn_scores = []
        openems_scores = []
        detailed_records = []

        eval_candidates = candidates[:max_evals]
        for circuit, cand_info in eval_candidates:
            cid = cand_info.get("placement_id", "candidate")
            strat = cand_info.get("strategy", "optimizer")

            # 1. Rasterize candidate to tensor
            img_tensor_np, _ = rasterizer.render(circuit)
            tensor = torch.from_numpy(img_tensor_np).unsqueeze(0).to(device)

            # 2. CNN Prediction
            with torch.no_grad():
                pred_score = float(cnn_model(tensor).item())
                _, uncertainty = cnn_model.predict_with_uncertainty(tensor)
                unc_val = float(uncertainty.item())

            # 3. Ground Truth OpenEMS Simulation
            gt = solver.compute_em_ground_truth(circuit, strategy=strat)
            gt_score = float(gt["emi_score"])

            error = abs(pred_score - gt_score)
            cnn_scores.append(pred_score)
            openems_scores.append(gt_score)

            detailed_records.append({
                "placement_id": cid,
                "cnn_score": round(pred_score, 2),
                "openems_score": round(gt_score, 2),
                "abs_error": round(error, 2),
                "epistemic_uncertainty": round(unc_val, 2),
                "openems_emi_dBuV_m": gt.get("emi_dBuV_m", 0.0),
                "openems_crosstalk_dB": gt.get("crosstalk_s21_dB", 0.0)
            })

        # Calculate calibration report on optimizer candidates
        report = CalibrationTracker.evaluate_predictions(
            np.array(cnn_scores),
            np.array(openems_scores),
            drift_threshold_mae=self.drift_threshold_mae
        )

        # Log check
        self.log_agreement(
            stage="nsga_ii_periodic_verification",
            report=report,
            metadata={"candidates_checked": len(eval_candidates), "details": detailed_records}
        )

        return {
            "drift_detected": report.drift_detected,
            "mean_discrepancy_mae": round(report.mae, 2),
            "max_discrepancy": round(report.max_error, 2),
            "correlation": round(report.pearson_r, 3),
            "records": detailed_records
        }
