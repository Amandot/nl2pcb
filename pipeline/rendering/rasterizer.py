"""
PCB Layout Multi-Channel Rasterizer for CNN input.
Renders 256x256 multi-channel images with 4 standardized channels:
  Channel 0: Copper Top (F.Cu)
  Channel 1: Copper Bottom (B.Cu)
  Channel 2: Silkscreen (F.SilkS)
  Channel 3: Board Outline (Edge.Cuts)
Outputs .npy float32 arrays [4, 256, 256] and composite RGBA preview .png images.
"""

import os
import json
import math
import argparse
from pathlib import Path
from typing import Dict, Any, List, Tuple, Optional
import numpy as np
import cv2
from PIL import Image

from pipeline.topologies.base import CircuitSpec, Component, Pin


class LayoutRasterizer:
    """Rasterizes a placed CircuitSpec into standardized 256x256 4-channel layout tensors."""

    def __init__(self, image_size: int = 256, margin_mm: float = 3.0):
        self.image_size = image_size
        self.margin_mm = margin_mm

    def _get_transform(self, bw: float, bh: float):
        """Computes scale factor (pixels/mm) and offset to center the board isotropically."""
        usable_px = self.image_size - 2 * (self.margin_mm * (self.image_size / (max(bw, bh) + 2 * self.margin_mm)))
        scale = (self.image_size - 24) / max(bw, bh)  # Keep 12px border
        ox = (self.image_size - bw * scale) / 2.0
        oy = (self.image_size - bh * scale) / 2.0

        def mm_to_px(x_mm: float, y_mm: float) -> Tuple[int, int]:
            px = int(round(ox + x_mm * scale))
            py = int(round(oy + (bh - y_mm) * scale))  # Flip Y so (0,0) is bottom-left
            return (np.clip(px, 0, self.image_size - 1), np.clip(py, 0, self.image_size - 1))

        def mm_to_dist(d_mm: float) -> int:
            return max(1, int(round(d_mm * scale)))

        return mm_to_px, mm_to_dist

    def render(self, circuit: CircuitSpec, return_image: bool = True) -> Tuple[np.ndarray, Optional[Image.Image]]:
        """
        Renders the circuit placement into:
        1. Multi-channel array: shape (4, 256, 256) float32 in range [0.0, 1.0]
        2. Composite RGBA Image for human visualization & inspection (if return_image=True)
        """
        bw = circuit.board_width_mm
        bh = circuit.board_height_mm
        mm_to_px, mm_to_dist = self._get_transform(bw, bh)

        # 4 Channels: 0: F.Cu, 1: B.Cu, 2: F.SilkS, 3: Edge.Cuts
        ch_fcu = np.zeros((self.image_size, self.image_size), dtype=np.uint8)
        ch_bcu = np.zeros((self.image_size, self.image_size), dtype=np.uint8)
        ch_silk = np.zeros((self.image_size, self.image_size), dtype=np.uint8)
        ch_edge = np.zeros((self.image_size, self.image_size), dtype=np.uint8)

        # -------------------------------------------------------------
        # 1. Channel 3: Board Outline (Edge.Cuts)
        # -------------------------------------------------------------
        p_bl = mm_to_px(0.0, 0.0)
        p_br = mm_to_px(bw, 0.0)
        p_tr = mm_to_px(bw, bh)
        p_tl = mm_to_px(0.0, bh)
        outline_pts = np.array([p_bl, p_br, p_tr, p_tl], dtype=np.int32)
        cv2.polylines(ch_edge, [outline_pts], isClosed=True, color=255, thickness=mm_to_dist(0.2), lineType=cv2.LINE_AA)

        # -------------------------------------------------------------
        # 2. Channel 1: Copper Bottom (B.Cu)
        # Standard 2-layer PCB ground reference plane with thermal reliefs
        # -------------------------------------------------------------
        # Substrate ground pour (semi-solid fill inside board outline)
        cv2.fillPoly(ch_bcu, [outline_pts], color=160)
        # Antipad clearances around non-GND bottom pads / vias
        for comp in circuit.components.values():
            for pin in comp.pins:
                if pin.net != "GND":
                    rad = math.radians(comp.rotation)
                    ax = comp.x + (pin.dx_mm * math.cos(rad) - pin.dy_mm * math.sin(rad))
                    ay = comp.y + (pin.dx_mm * math.sin(rad) + pin.dy_mm * math.cos(rad))
                    cx, cy = mm_to_px(ax, ay)
                    clearance_r = mm_to_dist(max(pin.pad_w_mm, pin.pad_h_mm) * 0.7)
                    cv2.circle(ch_bcu, (cx, cy), clearance_r, color=0, thickness=-1)

        # -------------------------------------------------------------
        # 3. Channel 0: Copper Top (F.Cu) - Traces and SMD Component Pads
        # -------------------------------------------------------------
        # A. Routed Traces
        for net_name, net in circuit.nets.items():
            if len(net.pin_refs) < 2:
                continue
            # Get pin coordinates
            coords = []
            for r, pnum in net.pin_refs:
                if r in circuit.components:
                    c = circuit.components[r]
                    for p in c.pins:
                        if p.num == pnum:
                            rad = math.radians(c.rotation)
                            ax = c.x + (p.dx_mm * math.cos(rad) - p.dy_mm * math.sin(rad))
                            ay = c.y + (p.dx_mm * math.sin(rad) + p.dy_mm * math.cos(rad))
                            coords.append((ax, ay))
            trace_width_mm = 0.6 if (net.is_high_current or net.is_high_frequency) else 0.3
            t_thick = mm_to_dist(trace_width_mm)

            for i in range(len(coords) - 1):
                pt1 = mm_to_px(coords[i][0], coords[i][1])
                pt2 = mm_to_px(coords[i + 1][0], coords[i + 1][1])
                cv2.line(ch_fcu, pt1, pt2, color=255, thickness=t_thick, lineType=cv2.LINE_AA)

        # B. Component SMD Pads
        for comp in circuit.components.values():
            rad = math.radians(comp.rotation)
            cos_a = math.cos(rad)
            sin_a = math.sin(rad)

            for pin in comp.pins:
                # Rotate pin offset
                rx = pin.dx_mm * cos_a - pin.dy_mm * sin_a
                ry = pin.dx_mm * sin_a + pin.dy_mm * cos_a
                abs_x = comp.x + rx
                abs_y = comp.y + ry

                # Pad corners in local pad space
                pw = pin.pad_w_mm / 2.0
                ph = pin.pad_h_mm / 2.0
                local_corners = [(-pw, -ph), (pw, -ph), (pw, ph), (-pw, ph)]
                poly_pts = []
                for lx, ly in local_corners:
                    # Rotate local pad corner
                    px = abs_x + (lx * cos_a - ly * sin_a)
                    py = abs_y + (lx * sin_a + ly * cos_a)
                    poly_pts.append(mm_to_px(px, py))

                pts_np = np.array(poly_pts, dtype=np.int32)
                cv2.fillPoly(ch_fcu, [pts_np], color=255)

        # -------------------------------------------------------------
        # 4. Channel 2: Silkscreen (F.SilkS) - Component Outlines & Designators
        # -------------------------------------------------------------
        for refdes, comp in circuit.components.items():
            rad = math.radians(comp.rotation)
            cos_a = math.cos(rad)
            sin_a = math.sin(rad)

            # Component body outline rectangle
            hw = comp.width_mm / 2.0
            hh = comp.height_mm / 2.0
            box_corners = [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]
            box_pts = []
            for lx, ly in box_corners:
                px = comp.x + (lx * cos_a - ly * sin_a)
                py = comp.y + (lx * sin_a + ly * cos_a)
                box_pts.append(mm_to_px(px, py))

            cv2.polylines(ch_silk, [np.array(box_pts, dtype=np.int32)], isClosed=True, color=220, thickness=1, lineType=cv2.LINE_AA)

            # Pin 1 indicator dot
            if comp.pins:
                p1 = comp.pins[0]
                p1_x = comp.x + (p1.dx_mm * cos_a - p1.dy_mm * sin_a)
                p1_y = comp.y + (p1.dx_mm * sin_a + p1.dy_mm * cos_a)
                dot_pt = mm_to_px(p1_x, p1_y)
                cv2.circle(ch_silk, dot_pt, mm_to_dist(0.3), color=255, thickness=-1)

        # Stack into 4-channel tensor: shape (4, 256, 256) normalized to [0.0, 1.0]
        tensor = np.stack([ch_fcu, ch_bcu, ch_silk, ch_edge], axis=0).astype(np.float32) / 255.0

        if not return_image:
            return tensor, None

        # Build Composite RGBA Visualization for Human Inspection & UI
        # Color mapping:
        # F.Cu (Top Copper): Bright Amber/Red (230, 80, 40)
        # B.Cu (Bottom Ground): Deep Cyan/Blue (30, 100, 180)
        # F.SilkS (Silkscreen): Crisp White (245, 245, 245)
        # Edge.Cuts (Outline): High-vis Yellow (255, 215, 0)
        rgb = np.zeros((self.image_size, self.image_size, 3), dtype=np.uint8)
        # Dark PCB substrate background
        rgb[:, :] = [18, 28, 22]  # Dark solder-mask green

        # Blend Bottom Copper
        bcu_mask = ch_bcu > 0
        rgb[bcu_mask] = (rgb[bcu_mask] * 0.4 + np.array([20, 70, 130]) * 0.6).astype(np.uint8)

        # Blend Top Copper
        fcu_mask = ch_fcu > 0
        rgb[fcu_mask] = np.array([235, 75, 45], dtype=np.uint8)

        # Blend Silkscreen
        silk_mask = ch_silk > 50
        rgb[silk_mask] = np.array([245, 245, 245], dtype=np.uint8)

        # Blend Edge Cuts
        edge_mask = ch_edge > 0
        rgb[edge_mask] = np.array([255, 220, 30], dtype=np.uint8)

        rgba_img = Image.fromarray(rgb)

        return tensor, rgba_img


def render_all_placements(
    placements_dir: str = "data/placements",
    output_dir: str = "data/rendered",
    image_size: int = 256
) -> List[Dict[str, Any]]:
    """Renders all candidate placements in placements_dir to .npy and .png files."""
    p_path = Path(placements_dir)
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    manifest_file = p_path / "manifest.json"
    if not manifest_file.exists():
        raise FileNotFoundError(f"Placements manifest not found at {manifest_file}. Run placement_generator first.")

    with open(manifest_file, "r") as f:
        p_manifest = json.load(f)

    placements_list = p_manifest["placements"]
    rasterizer = LayoutRasterizer(image_size=image_size)

    print(f"[*] Rendering {len(placements_list)} layout images ({image_size}x{image_size}, 4 channels)...")

    rendered_manifest = []

    for p_info in placements_list:
        p_file = Path(p_info["json_file"])
        with open(p_file, "r") as f:
            p_data = json.load(f)
        circuit = CircuitSpec.from_dict(p_data)
        pid = p_info["placement_id"]

        tensor, preview_img = rasterizer.render(circuit)

        # 1. Save multi-channel numpy array
        npy_file = out_path / f"{pid}.npy"
        np.save(npy_file, tensor)

        # 2. Save PNG preview
        png_file = out_path / f"{pid}.png"
        preview_img.save(png_file)

        rendered_manifest.append({
            "placement_id": pid,
            "circuit_id": p_info["circuit_id"],
            "topology": p_info["topology"],
            "strategy": p_info["strategy"],
            "npy_file": str(npy_file),
            "png_file": str(png_file),
            "tensor_shape": list(tensor.shape),
            "channels": ["copper_top", "copper_bottom", "silkscreen", "board_outline"]
        })

    # Save rendered manifest
    r_manifest_file = out_path / "manifest.json"
    with open(r_manifest_file, "w") as f:
        json.dump({
            "total_rendered": len(rendered_manifest),
            "resolution": [image_size, image_size],
            "channels": 4,
            "channel_order": ["F.Cu", "B.Cu", "F.SilkS", "Edge.Cuts"],
            "rendered": rendered_manifest
        }, f, indent=2)

    print(f"[+] Successfully rendered {len(rendered_manifest)} layouts to {output_dir}")
    print(f"[+] Render manifest saved to {r_manifest_file}")
    return rendered_manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Render layout images for CNN")
    parser.add_argument("--placements", default="data/placements", help="Placements directory")
    parser.add_argument("--output", default="data/rendered", help="Rendered output directory")
    parser.add_argument("--size", type=int, default=256, help="Image resolution")

    args = parser.parse_args()
    render_all_placements(
        placements_dir=args.placements,
        output_dir=args.output,
        image_size=args.size
    )
