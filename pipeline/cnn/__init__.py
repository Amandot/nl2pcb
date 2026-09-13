"""
CNN EMI & Crosstalk Surrogate Model Package for NL2PCB (Phase 5).
Exposes LayoutResNet, calibration tracking, drift detection, and fast inference wrappers.
"""

from pipeline.cnn.models import LayoutResNet
from pipeline.cnn.dataset import EMILayoutDataset, build_splits
from pipeline.cnn.calibration import CalibrationTracker, DriftDetector, CalibrationReport
from pipeline.cnn.inference import (
    predict_emi,
    predict_emi_batch,
    predict_emi_with_uncertainty,
    predict_emi_detailed,
    load_cnn_model,
)

__all__ = [
    "LayoutResNet",
    "EMILayoutDataset",
    "build_splits",
    "CalibrationTracker",
    "DriftDetector",
    "CalibrationReport",
    "predict_emi",
    "predict_emi_batch",
    "predict_emi_with_uncertainty",
    "predict_emi_detailed",
    "load_cnn_model",
]
