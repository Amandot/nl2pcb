"""
Fast Inference Wrapper for CNN EMI Surrogate Model (Phase 5).
Exposes:
  1. predict_emi(layout_image) -> float (single layout evaluation)
  2. predict_emi_batch(layout_images) -> List[float] (high-speed batched population evaluation for NSGA-II)
  3. predict_emi_with_uncertainty(layout_image) -> Tuple[float, float] (epistemic confidence estimation)
  4. predict_emi_detailed(layout_image) -> Dict[str, float] (full physical predictions)
"""

import os
from pathlib import Path
from typing import Dict, List, Tuple, Any, Optional, Union
import numpy as np
import torch

from pipeline.cnn.models import LayoutResNet
from pipeline.rendering.rasterizer import LayoutRasterizer
from pipeline.topologies.base import CircuitSpec

_GLOBAL_CNN_CACHE: Dict[str, LayoutResNet] = {}
DEFAULT_CNN_CHECKPOINT = Path(__file__).resolve().parent.parent.parent / "checkpoints" / "cnn_surrogate.pt"
_GLOBAL_RASTERIZER = LayoutRasterizer(image_size=256)
_WARNED_MISSING_CNN = False


def is_cnn_checkpoint_available(checkpoint_path: Optional[Union[str, Path]] = None) -> bool:
    ckpt = Path(checkpoint_path) if checkpoint_path else DEFAULT_CNN_CHECKPOINT
    return ckpt.exists()


def load_cnn_model(
    checkpoint_path: Optional[Union[str, Path]] = None,
    device: str = "cpu"
) -> LayoutResNet:
    """Retrieves cached model or loads trained weights from checkpoint."""
    global _WARNED_MISSING_CNN
    ckpt = str(checkpoint_path or DEFAULT_CNN_CHECKPOINT)
    if ckpt in _GLOBAL_CNN_CACHE:
        return _GLOBAL_CNN_CACHE[ckpt]

    model = LayoutResNet(in_channels=4, base_channels=32).to(device)
    if os.path.exists(ckpt):
        try:
            state_dict = torch.load(ckpt, map_location=device)
            model.load_state_dict(state_dict)
            print(f"[+] Loaded CNN EMI surrogate checkpoint from {ckpt}")
        except Exception as e:
            print(f"[!] WARNING: Could not load CNN checkpoint {ckpt} ({e}). Using UNTRAINED initialized weights!")
    else:
        if not _WARNED_MISSING_CNN:
            print(f"[!] WARNING: CNN checkpoint {ckpt} NOT FOUND. Running with UNTRAINED LayoutResNet weights (emi_source=untrained_cnn)!")
            _WARNED_MISSING_CNN = True

    model.eval()
    _GLOBAL_CNN_CACHE[ckpt] = model
    return model


def _to_tensor(
    layout_input: Union[torch.Tensor, np.ndarray, str, Path, CircuitSpec, Dict[str, Any]],
    device: str = "cpu"
) -> torch.Tensor:
    """
    Converts diverse layout representations into normalized [1, 4, 256, 256] float32 tensor.
    """
    if isinstance(layout_input, torch.Tensor):
        t = layout_input.float().to(device)
        if t.dim() == 3:
            t = t.unsqueeze(0)
        return t

    elif isinstance(layout_input, np.ndarray):
        arr = layout_input.astype(np.float32)
        # If shape is [256, 256, 4], transpose to [4, 256, 256]
        if arr.ndim == 3 and arr.shape[2] == 4 and arr.shape[0] == 256:
            arr = np.transpose(arr, (2, 0, 1))
        t = torch.from_numpy(arr).float().to(device)
        if t.dim() == 3:
            t = t.unsqueeze(0)
        return t

    elif isinstance(layout_input, (str, Path)):
        p = Path(layout_input)
        if p.suffix == ".npy":
            arr = np.load(p).astype(np.float32)
            return _to_tensor(arr, device=device)
        elif p.suffix == ".json":
            # Load circuit spec and rasterize
            with open(p, "r") as f:
                data = json.load(f)
            spec = CircuitSpec.from_dict(data)
            tensor_np, _ = _GLOBAL_RASTERIZER.render(spec)
            return _to_tensor(tensor_np, device=device)
        else:
            raise ValueError(f"Unsupported file format for layout image: {p}")

    elif isinstance(layout_input, CircuitSpec):
        tensor_np, _ = _GLOBAL_RASTERIZER.render(layout_input)
        return _to_tensor(tensor_np, device=device)

    elif isinstance(layout_input, dict):
        spec = CircuitSpec.from_dict(layout_input)
        tensor_np, _ = _GLOBAL_RASTERIZER.render(spec)
        return _to_tensor(tensor_np, device=device)

    else:
        raise TypeError(f"Unsupported layout input type: {type(layout_input)}")


def predict_emi(
    layout_image: Union[torch.Tensor, np.ndarray, str, Path, CircuitSpec, Dict[str, Any]],
    model: Optional[LayoutResNet] = None,
    device: str = "cpu"
) -> float:
    """
    Predicts composite EMI penalty score in [0, 100] for a single layout.
    Lower is better (0 = clean/compliant, 100 = severe EMI).

    Args:
        layout_image: Layout tensor [4, 256, 256], .npy path, CircuitSpec, or JSON dict.
        model: Optional pre-loaded LayoutResNet.
        device: 'cpu' or 'cuda'.

    Returns:
        float emi_score in [0, 100].
    """
    if model is None:
        model = load_cnn_model(device=device)

    tensor = _to_tensor(layout_image, device=device)
    with torch.no_grad():
        score = model(tensor).item()
    return round(float(score), 2)


def predict_emi_batch(
    layout_images: Union[List[Any], torch.Tensor, np.ndarray],
    model: Optional[LayoutResNet] = None,
    device: str = "cpu",
    batch_size: int = 32
) -> List[float]:
    """
    High-throughput batched inference path for the NSGA-II optimization loop.
    Evaluates populations of candidate layouts per generation.

    Args:
        layout_images: List of tensors/arrays/paths, or single 4D tensor [B, 4, 256, 256].
        model: Optional pre-loaded LayoutResNet.
        device: 'cpu' or 'cuda'.
        batch_size: Chunk size for memory-friendly GPU/CPU batching.

    Returns:
        List of float emi_scores in [0, 100].
    """
    if model is None:
        model = load_cnn_model(device=device)

    # If already a 4D tensor
    if isinstance(layout_images, torch.Tensor) and layout_images.dim() == 4:
        all_tensors = layout_images.float().to(device)
    elif isinstance(layout_images, np.ndarray) and layout_images.ndim == 4:
        all_tensors = torch.from_numpy(layout_images).float().to(device)
    else:
        # List of items
        t_list = [_to_tensor(item, device=device).squeeze(0) for item in layout_images]
        if not t_list:
            return []
        all_tensors = torch.stack(t_list, dim=0)

    total_samples = all_tensors.size(0)
    scores = []

    with torch.no_grad():
        for i in range(0, total_samples, batch_size):
            chunk = all_tensors[i:i + batch_size]
            out = model(chunk).view(-1).cpu().numpy()
            scores.extend(out)

    return [round(float(s), 2) for s in scores]


def predict_emi_with_uncertainty(
    layout_image: Union[torch.Tensor, np.ndarray, str, Path, CircuitSpec, Dict[str, Any]],
    model: Optional[LayoutResNet] = None,
    num_mc_samples: int = 20,
    device: str = "cpu"
) -> Tuple[float, float]:
    """
    Predicts composite EMI score alongside epistemic uncertainty via Monte Carlo Dropout.
    Runs N stochastic forward passes (default N=20, configurable).

    Returns:
        Tuple of (predicted_score_mean, uncertainty_std).
    """
    if model is None:
        model = load_cnn_model(device=device)

    tensor = _to_tensor(layout_image, device=device)
    mean_t, unc_t = model.predict_with_uncertainty(tensor, num_mc_samples=num_mc_samples)
    return round(float(mean_t.item()), 2), round(float(unc_t.item()), 4)


def predict_emi_mc_batch(
    layout_images: Union[List[Any], torch.Tensor, np.ndarray],
    model: Optional[LayoutResNet] = None,
    num_mc_samples: int = 20,
    device: str = "cpu",
) -> List[Tuple[float, float]]:
    """
    Batched Monte Carlo Dropout uncertainty estimation for post-optimization triage.
    Runs `num_mc_samples` stochastic forward passes (dropout enabled) and returns
    [(mean_emi, std_emi), ...] per layout.
    """
    if model is None:
        model = load_cnn_model(device=device)

    if isinstance(layout_images, torch.Tensor) and layout_images.dim() == 4:
        all_tensors = layout_images.float().to(device)
    elif isinstance(layout_images, np.ndarray) and layout_images.ndim == 4:
        all_tensors = torch.from_numpy(layout_images).float().to(device)
    else:
        t_list = [_to_tensor(item, device=device).squeeze(0) for item in layout_images]
        if not t_list:
            return []
        all_tensors = torch.stack(t_list, dim=0)

    mean_t, std_t = model.predict_with_uncertainty(all_tensors, num_mc_samples=num_mc_samples)
    means = mean_t.view(-1).cpu().numpy()
    stds = std_t.view(-1).cpu().numpy()
    return [(round(float(m), 2), round(float(s), 4)) for m, s in zip(means, stds)]


def predict_emi_detailed(
    layout_image: Union[torch.Tensor, np.ndarray, str, Path, CircuitSpec, Dict[str, Any]],
    model: Optional[LayoutResNet] = None,
    device: str = "cpu"
) -> Dict[str, float]:
    """
    Predicts composite EMI score and detailed physical EM parameters:
      - emi_score: [0, 100]
      - emi_dBuV_m: Radiated electric field at 3m CISPR distance
      - crosstalk_s21_dB: S21 transmission coefficient
      - uncertainty: Epistemic uncertainty std
    """
    if model is None:
        model = load_cnn_model(device=device)

    tensor = _to_tensor(layout_image, device=device)
    with torch.no_grad():
        emi_score, rad_dBuV, xtalk_dB = model(tensor, return_physical_metrics=True)

    _, unc_val = predict_emi_with_uncertainty(tensor, model=model, device=device)

    return {
        "emi_score": round(float(emi_score.item()), 2),
        "emi_dBuV_m": round(float(rad_dBuV.item()), 2),
        "crosstalk_s21_dB": round(float(xtalk_dB.item()), 2),
        "uncertainty": unc_val
    }
