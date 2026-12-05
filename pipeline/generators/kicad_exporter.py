"""
KiCad PCB File Exporter.
Exports CircuitSpec and component placements to native KiCad 7/8/9 (.kicad_pcb)
S-expression format, and integrates with pcbnew API when available.
"""

import math
from pathlib import Path
from typing import Dict, Any, Optional
import numpy as np

from pipeline.topologies.base import CircuitSpec, Component, Pin

# Try importing KiCad's native pcbnew API if installed
try:
    import pcbnew
    PCBNEW_AVAILABLE = True
except ImportError:
    pcbnew = None
    PCBNEW_AVAILABLE = False


def get_realistic_footprint(refdes: str, original_fp: str) -> str:
    """Provides a realistic KiCad footprint based on reference designator for 3D rendering."""
    if original_fp and ":" in original_fp:
        return original_fp
    
    if refdes.startswith("U") or refdes.startswith("IC"):
        return "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm"
    elif refdes.startswith("C"):
        return "Capacitor_SMD:C_0805_2012Metric"
    elif refdes.startswith("R"):
        return "Resistor_SMD:R_0805_2012Metric"
    elif refdes.startswith("L"):
        return "Inductor_SMD:L_1008_2520Metric"
    elif refdes.startswith("D"):
        return "Diode_SMD:D_SMA"
    elif refdes.startswith("Q"):
        return "Package_TO_SOT_SMD:SOT-23"
    elif refdes.startswith("J") or refdes.startswith("P"):
        return "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical"
    
    return "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm"


def export_to_kicad_pcb(circuit: CircuitSpec, output_filepath: Optional[str] = None) -> str:
    """
    Exports a placed circuit to a standard KiCad .kicad_pcb file or string.
    Uses pcbnew if present and a filepath is given, otherwise uses precise S-expression generation.
    """
    if output_filepath is not None:
        out_path = Path(output_filepath)
        out_path.parent.mkdir(parents=True, exist_ok=True)

        if PCBNEW_AVAILABLE:
            try:
                return _export_with_pcbnew(circuit, str(out_path))
            except Exception as e:
                print(f"[!] Warning: pcbnew export encountered {e}; falling back to S-expression writer.")

        return _export_sexpression_kicad_pcb(circuit, str(out_path))
    else:
        return _export_sexpression_kicad_pcb(circuit, None)


def _export_with_pcbnew(circuit: CircuitSpec, filepath: str) -> str:
    """Builds and saves KiCad board using the native pcbnew Python API."""
    board = pcbnew.BOARD()

    # Define board outline
    w = circuit.board_width_mm
    h = circuit.board_height_mm
    outline_points = [(0, 0), (w, 0), (w, h), (0, h), (0, 0)]
    for i in range(len(outline_points) - 1):
        x1, y1 = outline_points[i]
        x2, y2 = outline_points[i + 1]
        seg = pcbnew.PCB_SHAPE(board)
        seg.SetShape(pcbnew.SHAPE_T_SEGMENT)
        seg.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(x1), pcbnew.FromMM(y1)))
        seg.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(x2), pcbnew.FromMM(y2)))
        seg.SetLayer(pcbnew.Edge_Cuts)
        seg.SetWidth(pcbnew.FromMM(0.15))
        board.Add(seg)

    # Register Nets
    net_map = {}
    for idx, (net_name, net) in enumerate(circuit.nets.items(), start=1):
        net_obj = pcbnew.NETINFO_ITEM(board, net_name)
        board.Add(net_obj)
        net_map[net_name] = net_obj

    # Add Footprints
    for refdes, comp in circuit.components.items():
        fp = pcbnew.FOOTPRINT(board)
        fp_id_str = get_realistic_footprint(refdes, comp.footprint)
        if ":" in fp_id_str:
            lib_name, fp_name = fp_id_str.split(":", 1)
            fp.SetFPID(pcbnew.LIB_ID(lib_name, fp_name))
        fp.SetReference(refdes)
        fp.SetValue(comp.value)
        fp.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(comp.x), pcbnew.FromMM(comp.y)))
        fp.SetOrientationDegrees(comp.rotation)

        for p in comp.pins:
            pad = pcbnew.PAD(fp)
            pad.SetNumber(p.num)
            pad.SetName(p.name)
            pad.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(comp.x + p.dx_mm), pcbnew.FromMM(comp.y + p.dy_mm)))
            pad.SetSize(pcbnew.VECTOR2I(pcbnew.FromMM(p.pad_w_mm), pcbnew.FromMM(p.pad_h_mm)))
            pad.SetShape(pcbnew.PAD_SHAPE_RECT)
            if p.net in net_map:
                pad.SetNet(net_map[p.net])
            fp.Add(pad)

        board.Add(fp)

    pcbnew.SaveBoard(filepath, board)
    return filepath


def _export_sexpression_kicad_pcb(circuit: CircuitSpec, filepath: str) -> str:
    """
    Generates standard KiCad 7/8/9 compatible S-expression .kicad_pcb file.
    Contains board outline (Edge.Cuts), nets, footprints, pads, and silkscreen.
    """
    bw = circuit.board_width_mm
    bh = circuit.board_height_mm

    # Assign integer net IDs (0 is always unconnected "")
    net_names = [""] + list(circuit.nets.keys())
    net_id_map = {name: i for i, name in enumerate(net_names)}

    lines = [
        "(kicad_pcb (version 20211014) (generator \"nl2pcb_pipeline\")",
        "  (general",
        "    (thickness 1.6)",
        "  )",
        "  (paper \"A4\")",
        "  (layers",
        "    (0 \"F.Cu\" signal)",
        "    (31 \"B.Cu\" signal)",
        "    (36 \"B.SilkS\" user \"B.Silkscreen\")",
        "    (37 \"F.SilkS\" user \"F.Silkscreen\")",
        "    (44 \"Edge.Cuts\" user)",
        "  )",
        "  (setup",
        "    (pad_to_mask_clearance 0.05)",
        "    (pcbplotparams",
        "      (layerselection 0x00010fc_ffffffff)",
        "      (plotframeref false)",
        "      (viasonmask false)",
        "      (mode 1)",
        "      (usegerberextensions false)",
        "      (usegerberattributes true)",
        "      (usegerberadvancedattributes true)",
        "      (creategerberjobfile true)",
        "    )",
        "  )"
    ]

    # Write Nets
    for name in net_names:
        nid = net_id_map[name]
        lines.append(f"  (net {nid} \"{name}\")")

    # Write Board Outline (Edge.Cuts)
    corners = [(0.0, 0.0), (bw, 0.0), (bw, bh), (0.0, bh), (0.0, 0.0)]
    for i in range(len(corners) - 1):
        x1, y1 = corners[i]
        x2, y2 = corners[i + 1]
        lines.append(
            f"  (gr_line (start {x1:.3f} {y1:.3f}) (end {x2:.3f} {y2:.3f}) "
            f"(stroke (width 0.15) (type solid)) (layer \"Edge.Cuts\"))"
        )

    # Write Footprints
    for refdes, comp in circuit.components.items():
        cx = comp.x
        cy = comp.y
        rot = comp.rotation

        real_fp = get_realistic_footprint(refdes, comp.footprint)
        lines.append(f"  (footprint \"{real_fp}\" (layer \"F.Cu\")")
        lines.append(f"    (at {cx:.3f} {cy:.3f} {rot:.1f})")
        lines.append(f"    (descr \"{comp.description}\")")
        lines.append(f"    (property \"Reference\" \"{refdes}\" (at 0 {-comp.height_mm/2 - 1.0:.2f} 0) (layer \"F.SilkS\") (effects (font (size 0.8 0.8) (thickness 0.12))))")
        lines.append(f"    (property \"Value\" \"{comp.value}\" (at 0 {comp.height_mm/2 + 1.0:.2f} 0) (layer \"F.SilkS\") (effects (font (size 0.8 0.8) (thickness 0.12))))")

        # Footprint boundary box on Silkscreen
        hw = comp.width_mm / 2.0
        hh = comp.height_mm / 2.0
        lines.append(f"    (fp_rect (start {-hw:.3f} {-hh:.3f}) (end {hw:.3f} {hh:.3f}) (stroke (width 0.12) (type solid)) (fill none) (layer \"F.SilkS\"))")

        # Pads
        for pin in comp.pins:
            px = pin.dx_mm
            py = pin.dy_mm
            nid = net_id_map.get(pin.net, 0)
            lines.append(
                f"    (pad \"{pin.num}\" smd rect (at {px:.3f} {py:.3f} {rot:.1f}) "
                f"(size {pin.pad_w_mm:.3f} {pin.pad_h_mm:.3f}) "
                f"(layers \"F.Cu\" \"F.Paste\" \"F.Mask\") "
                f"(net {nid} \"{pin.net}\"))"
            )

        lines.append("  )")

    # Write synthetic routed traces / Manhattan connectivity segments
    for net_name, net in circuit.nets.items():
        if len(net.pin_refs) < 2 or net_name in ("", "GND"):
            continue
        nid = net_id_map.get(net_name, 0)
        # Find coordinates of all pins on this net
        coords = []
        for r, pnum in net.pin_refs:
            if r in circuit.components:
                c = circuit.components[r]
                for p in c.pins:
                    if p.num == pnum:
                        # compute abs pos
                        rad = math.radians(c.rotation)
                        ax = c.x + (p.dx_mm * math.cos(rad) - p.dy_mm * math.sin(rad))
                        ay = c.y + (p.dx_mm * math.sin(rad) + p.dy_mm * math.cos(rad))
                        coords.append((ax, ay))
        # Chain adjacent pins with copper segments
        for i in range(len(coords) - 1):
            p1x, p1y = coords[i]
            p2x, p2y = coords[i + 1]
            trace_w = 0.5 if (net.is_high_current or net.is_high_frequency) else 0.25
            lines.append(
                f"  (segment (start {p1x:.3f} {p1y:.3f}) (end {p2x:.3f} {p2y:.3f}) "
                f"(width {trace_w:.2f}) (layer \"F.Cu\") (net {nid}))"
            )

    lines.append(")")
    content = "\n".join(lines) + "\n"

    if filepath is not None:
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(content)
        return filepath

    return content
