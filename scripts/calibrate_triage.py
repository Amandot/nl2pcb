"""
Phase 2: Offline Triage Threshold Calibration.
Calibrates MC Dropout std threshold (tau) on held-out layouts with real OpenEMS
ground-truth labels. Writes checkpoints/triage_calibration.json and reports/triage_report.json.

If checkpoints/cnn_surrogate.pt or held-out OpenEMS labels are missing, reports
{"status": "unavailable", ...} and stops without inventing labels.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
from scipy.stats import pearsonr, spearmanr

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from pipeline.cnn.inference import DEFAULT_CNN_CHECKPOINT, predict_emi_mc_batch

CALIB_PATH = ROOT_DIR / "checkpoints" / "triage_calibration.json"
REPORT_PATH = ROOT_DIR / "reports" / "triage_report.json"
SIM_LABELS_PATH = ROOT_DIR / "data" / "simulation" / "labels.json"
SIM_MANIFEST_PATH = ROOT_DIR / "data" / "simulation" / "manifest.json"


def _write_unavailable(reason: str) -> int:
    CALIB_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)

    calib_payload = {
        "status": "unavailable",
        "reason": reason,
        "tau": None,
        "correlation_pearson": None,
        "correlation_spearman": None,
    }
    report_payload = {
        "status": "unavailable",
        "reason": reason,
        "tau": None,
        "escalation_rate": None,
        "verified_candidates_count": 0,
        "verified_mae_db": None,
        "confident_sample_count": 0,
        "confident_sample_mae_db": None,
        "triage_meaningful": None,
    }
    with open(CALIB_PATH, "w", encoding="utf-8") as f:
        json.dump(calib_payload, f, indent=2)
    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        json.dump(report_payload, f, indent=2)

    print(f"[!] {reason}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Calibrate MC Dropout triage threshold tau.")
    parser.add_argument("--target-mae", type=float, default=3.0, help="Target MAE bound for confident predictions.")
    parser.add_argument("--mc-samples", type=int, default=20, help="Number of stochastic MC Dropout passes.")
    args = parser.parse_args()

    if not DEFAULT_CNN_CHECKPOINT.exists():
        return _write_unavailable(
            f"CNN checkpoint missing at {DEFAULT_CNN_CHECKPOINT}; cannot calibrate triage on untrained weights."
        )

    if not SIM_LABELS_PATH.exists() and not SIM_MANIFEST_PATH.exists():
        return _write_unavailable(
            f"No held-out OpenEMS ground-truth labels found at {SIM_LABELS_PATH} or {SIM_MANIFEST_PATH}. "
            "Run OpenEMS simulation dataset generation first."
        )

    # Load ground-truth OpenEMS labels
    entries: List[Dict[str, Any]] = []
    if SIM_LABELS_PATH.exists():
        with open(SIM_LABELS_PATH, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            for k, v in raw.items():
                if isinstance(v, dict) and v.get("openems_verified", False):
                    entries.append({"id": k, **v})
        elif isinstance(raw, list):
            entries = [e for e in raw if e.get("openems_verified", False)]

    if not entries:
        return _write_unavailable(
            "Simulation labels file exists but contains 0 OpenEMS-verified ground-truth layouts."
        )

    # Filter entries that have a layout json/npy file on disk
    valid_inputs = []
    gt_scores = []
    for e in entries:
        src = e.get("npy_file") or e.get("json_file")
        if src and Path(src).exists() and ("emi_score" in e or "emi_dBuV_m" in e):
            valid_inputs.append(src)
            gt_scores.append(float(e.get("emi_score", e.get("emi_dBuV_m"))))

    if len(valid_inputs) < 10:
        return _write_unavailable(
            f"Insufficient held-out OpenEMS-verified layouts ({len(valid_inputs)} < 10 required)."
        )

    preds = predict_emi_mc_batch(valid_inputs, num_mc_samples=args.mc_samples)
    means = np.array([p[0] for p in preds], dtype=np.float64)
    stds = np.array([p[1] for p in preds], dtype=np.float64)
    gts = np.array(gt_scores, dtype=np.float64)
    abs_err = np.abs(means - gts)

    r_pearson, p_pearson = pearsonr(stds, abs_err)
    r_spearman, p_spearman = spearmanr(stds, abs_err)
    triage_meaningful = bool(abs(r_pearson) >= 0.15 or abs(r_spearman) >= 0.15)

    # Pick largest tau such that MAE(abs_err[stds <= tau]) <= target_mae
    sorted_idx = np.argsort(stds)
    tau = float(stds[sorted_idx[0]])
    for k in range(1, len(sorted_idx) + 1):
        sub_err = abs_err[sorted_idx[:k]]
        if float(np.mean(sub_err)) <= args.target_mae:
            tau = float(stds[sorted_idx[k - 1]])

    confident_mask = stds <= tau
    uncertain_mask = ~confident_mask
    escalation_rate = float(np.mean(uncertain_mask))
    verified_mae = float(np.mean(abs_err[uncertain_mask])) if np.any(uncertain_mask) else 0.0
    confident_mae = float(np.mean(abs_err[confident_mask])) if np.any(confident_mask) else 0.0

    CALIB_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)

    calib_payload = {
        "status": "ok",
        "tau": round(tau, 4),
        "target_mae_db": args.target_mae,
        "mc_samples": args.mc_samples,
        "num_heldout_layouts": len(valid_inputs),
        "correlation_pearson": round(float(r_pearson), 4),
        "pearson_p_value": round(float(p_pearson), 6),
        "correlation_spearman": round(float(r_spearman), 4),
        "spearman_p_value": round(float(p_spearman), 6),
        "triage_meaningful": triage_meaningful,
    }
    report_payload = {
        "status": "ok",
        "tau": round(tau, 4),
        "escalation_rate": round(escalation_rate, 4),
        "verified_candidates_count": int(np.sum(uncertain_mask)),
        "verified_mae_db": round(verified_mae, 4),
        "confident_sample_count": int(np.sum(confident_mask)),
        "confident_sample_mae_db": round(confident_mae, 4),
        "triage_meaningful": triage_meaningful,
        "note": (
            "Std correlates with error; triage is meaningful."
            if triage_meaningful
            else "Std does NOT correlate meaningfully with error (r near zero); triage is not meaningful."
        ),
    }
    with open(CALIB_PATH, "w", encoding="utf-8") as f:
        json.dump(calib_payload, f, indent=2)
    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        json.dump(report_payload, f, indent=2)

    print(json.dumps(report_payload, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
