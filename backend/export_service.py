"""
Export Service for NL2PCB (Phase 7).
Serializes current project state to:
  - .kicad_sch (KiCad Schematic S-expression)
  - .kicad_pcb (KiCad PCB S-expression)
  - .json      (Full ProjectState JSON representation)
  - .png       (High-resolution composite rasterized layout preview)
"""

import io
import re
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Tuple, Dict, Any
import numpy as np
import subprocess
import hashlib
import tempfile
import os
from PIL import Image, ImageDraw

from backend.models import ProjectState, CircuitSpec as APICircuitSpec, PCBLayout
from pipeline.topologies.base import CircuitSpec, Component, Pin, Net
from pipeline.topologies import get_topology
from pipeline.generators.kicad_exporter import export_to_kicad_pcb
from pipeline.rendering.rasterizer import LayoutRasterizer


def _slugify(name: str) -> str:
    slug = re.sub(r"[^\w\-]+", "_", name.strip().lower())
    return slug or "project"


def _parse_number_unit(raw: Any, default: Optional[float] = None) -> Optional[float]:
    if raw is None:
        return default
    s = str(raw).lower().strip()
    m = re.search(r"[-+]?\d*\.?\d+", s)
    if not m:
        return default
    val = float(m.group(0))
    if "ma" in s and "max" not in s:
        val /= 1000.0
    elif "mhz" in s:
        val *= 1_000_000.0
    elif "khz" in s:
        val *= 1_000.0
    elif "mv" in s:
        val /= 1000.0
    return val


def generate_circuit_for_topology(
    topology_name: str,
    circuit_id: str,
    spec: Optional[Any] = None,
    seed: int = 42
) -> CircuitSpec:
    """Instantiates a valid parameterized CircuitSpec for any topology."""
    try:
        topo = get_topology(topology_name)
    except Exception:
        topo = get_topology("buck")

    rng = np.random.default_rng(seed)
    params = topo.sample_parameters(rng)

    if spec:
        vin_val = _parse_number_unit(getattr(spec, "vin", None))
        vout_val = _parse_number_unit(getattr(spec, "vout", None))
        curr_val = _parse_number_unit(getattr(spec, "current", None))
        freq_val = _parse_number_unit(getattr(spec, "frequency", None))

        if vin_val is not None and vin_val > 0:
            params["vin_v"] = vin_val
        if vout_val is not None and vout_val > 0:
            params["vout_v"] = vout_val
        if curr_val is not None and curr_val > 0:
            params["iout_a"] = curr_val
        if freq_val is not None and freq_val > 0:
            params["fsw_hz"] = int(freq_val)

        # Recalculate electrical component values so they match the requested spec
        tname = topology_name.lower()
        if tname == "buck":
            vin = float(params.get("vin_v", 12.0))
            vout = float(params.get("vout_v", 5.0))
            iout = float(params.get("iout_a", 2.0))
            fsw = max(50_000, int(params.get("fsw_hz", 500_000)))
            duty = min(0.95, max(0.05, vout / max(vin, 0.1)))
            delta_il = max(0.2, 0.3 * iout)
            l_uh = max(0.5, ((max(vin - vout, 0.2)) * duty) / (fsw * delta_il) * 1e6)
            std_l = [1.0, 1.5, 2.2, 3.3, 4.7, 6.8, 10.0, 15.0, 22.0, 33.0, 47.0]
            params["duty_cycle"] = round(duty, 3)
            params["inductor_uh"] = min(std_l, key=lambda x: abs(x - l_uh))
            delta_vout = max(0.01, 0.02 * vout)
            cout_uf = delta_il / (8 * fsw * delta_vout) * 1e6
            params["cout_uf"] = max(10.0, min(100.0, round(cout_uf, 0)))
            r2_k = 10.0
            r1_k = max(0.1, round(r2_k * (vout / 0.8 - 1.0), 2))
            params["r1_kohm"] = r1_k
            params["r2_kohm"] = r2_k
        elif tname == "boost":
            vin = float(params.get("vin_v", 5.0))
            vout = float(params.get("vout_v", 12.0))
            iout = float(params.get("iout_a", 1.0))
            fsw = max(50_000, int(params.get("fsw_hz", 800_000)))
            duty = min(0.9, max(0.1, 1.0 - (vin / max(vout, 0.1))))
            i_in_avg = iout / max(0.1, 1.0 - duty)
            delta_il = max(0.1, 0.3 * i_in_avg)
            l_uh = (vin * duty) / (fsw * delta_il) * 1e6
            std_l = [2.2, 3.3, 4.7, 6.8, 10.0, 15.0, 22.0, 33.0, 47.0]
            params["duty_cycle"] = round(duty, 3)
            params["inductor_uh"] = min(std_l, key=lambda x: abs(x - l_uh))
            delta_vout = max(0.01, 0.015 * vout)
            cout_uf = (iout * duty) / (fsw * delta_vout) * 1e6
            params["cout_uf"] = max(10.0, min(100.0, round(cout_uf, 0)))
            r2_k = 10.0
            r1_k = max(0.1, round(r2_k * (vout / 1.22 - 1.0), 2))
            params["r1_kohm"] = r1_k
            params["r2_kohm"] = r2_k
        elif tname == "ldo":
            vin = float(params.get("vin_v", 5.0))
            vout = float(params.get("vout_v", 3.3))
            iout = float(params.get("iout_a", 0.5))
            params["vdrop_v"] = round(max(0.0, vin - vout), 2)
            params["power_loss_w"] = round(max(0.0, vin - vout) * iout, 2)
            if params.get("is_adjustable") and vout > 1.25:
                params["r1_kohm"] = 1.0
                params["r2_kohm"] = round(1.0 * (vout / 1.25 - 1.0), 2)
        elif tname == "opamp_filter":
            if freq_val is not None and freq_val > 0:
                fc = int(freq_val)
                params["cutoff_freq_hz"] = fc
                std_caps_nf = [0.47, 1.0, 2.2, 4.7, 10.0, 22.0, 47.0]
                c_approx_nf = (1.0 / (2.0 * np.pi * fc * 10000.0)) * 1e9
                c_val_nf = min(std_caps_nf, key=lambda x: abs(x - c_approx_nf))
                r_ohm = 1.0 / (2.0 * np.pi * fc * (c_val_nf * 1e-9))
                params["c1_nf"] = c_val_nf
                params["c2_nf"] = c_val_nf
                params["r1_kohm"] = round(r_ohm / 1000.0, 2)
                params["r2_kohm"] = round(r_ohm / 1000.0, 2)
            if vin_val is not None and vin_val > 0:
                params["vcc_v"] = vin_val
        elif tname == "mcu_board":
            if vout_val is not None and vout_val > 0:
                params["vdd_v"] = vout_val
            if freq_val is not None and freq_val > 0:
                params["osc_freq_hz"] = int(freq_val)

    return topo.build_circuit(circuit_id, params)


def _escape_sexpr(value: Any) -> str:
    """Escapes a string for safe inclusion inside KiCad S-expression quotes."""
    s = str(value if value is not None else "")
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\r", " ").replace("\n", " ")


def _snap_grid(val: float, grid: float = 2.54) -> float:
    return round(val / grid) * grid


def generate_kicad_sch_sexpr(project: ProjectState) -> str:
    """Generates standard KiCad 7/8/9 .kicad_sch S-expression format with lib_symbols."""
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    sch_uuid = str(uuid.uuid4())
    title = _escape_sexpr(project.name or "NL2PCB Schematic")

    # Collect nodes and edges
    nodes = list(project.schematic.nodes) if project.schematic else []
    edges = list(project.schematic.edges) if project.schematic else []

    # Normalize into a uniform list of dicts: {id, ref, value, footprint, x, y}
    items: List[Dict[str, Any]] = []
    if not nodes and project.spec:
        try:
            circ = generate_circuit_for_topology(
                project.spec.topology, f"{project.spec.topology}_export", project.spec
            )
            for idx, (_, comp) in enumerate(circ.components.items()):
                items.append(
                    {
                        "id": comp.refdes,
                        "ref": comp.refdes,
                        "value": comp.value,
                        "footprint": comp.footprint or "SMD",
                        "x": _snap_grid(50.8 + (idx % 4) * 38.1),
                        "y": _snap_grid(50.8 + (idx // 4) * 30.48),
                    }
                )
        except Exception:
            pass
    else:
        for idx, node in enumerate(nodes):
            # ReactFlow node positions are in px (~80..600); map cleanly to A4 mm coordinates
            raw_x = node.position.x if node.position else (80.0 + (idx % 4) * 120.0)
            raw_y = node.position.y if node.position else (80.0 + (idx // 4) * 90.0)
            mm_x = _snap_grid(35.56 + (raw_x * 0.25))
            mm_y = _snap_grid(35.56 + (raw_y * 0.25))
            items.append(
                {
                    "id": node.id,
                    "ref": node.id,
                    "value": node.value or node.label or "Unknown",
                    "footprint": node.footprint or "SMD",
                    "x": mm_x,
                    "y": mm_y,
                }
            )

    unique_fps = sorted({str(it["footprint"]) for it in items})

    lines = [
        "(kicad_sch",
        "  (version 20230121)",
        '  (generator "nl2pcb")',
        '  (generator_version "1.0")',
        f'  (uuid "{sch_uuid}")',
        '  (paper "A4")',
        "  (title_block",
        f'    (title "{title}")',
        f'    (date "{now_str}")',
        '    (company "NL2PCB Automated AI Synthesizer")',
        "  )",
        "  (lib_symbols",
    ]

    for fp in unique_fps:
        esc_fp = _escape_sexpr(fp)
        lines.extend(
            [
                f'    (symbol "Device:{esc_fp}" (pin_numbers hide) (pin_names (offset 0)) (in_bom yes) (on_board yes)',
                '      (property "Reference" "U" (at 0 2.54 0) (effects (font (size 1.27 1.27))))',
                f'      (property "Value" "{esc_fp}" (at 0 -2.54 0) (effects (font (size 1.27 1.27))))',
                f'      (symbol "{esc_fp}_0_1"',
                "        (rectangle (start -2.54 2.54) (end 2.54 -2.54) (stroke (width 0.254) (type default)) (fill (type background)))",
                "      )",
                f'      (symbol "{esc_fp}_1_1"',
                '        (pin passive line (at -5.08 0 0) (length 2.54) (name "1") (number "1"))',
                '        (pin passive line (at 5.08 0 180) (length 2.54) (name "2") (number "2"))',
                "      )",
                "    )",
            ]
        )

    lines.append("  )")

    node_pins: Dict[str, Tuple[Tuple[float, float], Tuple[float, float]]] = {}
    for it in items:
        x = it["x"]
        y = it["y"]
        esc_fp = _escape_sexpr(it["footprint"])
        esc_ref = _escape_sexpr(it["ref"])
        esc_val = _escape_sexpr(it["value"])
        lines.extend(
            [
                f'  (symbol (lib_id "Device:{esc_fp}") (at {x:.2f} {y:.2f} 0) (unit 1)',
                "    (in_bom yes) (on_board yes) (dnp no)",
                f'    (uuid "{uuid.uuid4()}")',
                f'    (property "Reference" "{esc_ref}" (at {x:.2f} {y - 3.81:.2f} 0) (effects (font (size 1.27 1.27))))',
                f'    (property "Value" "{esc_val}" (at {x:.2f} {y + 3.81:.2f} 0) (effects (font (size 1.27 1.27))))',
                f'    (property "Footprint" "{esc_fp}" (at {x:.2f} {y:.2f} 0) (effects (font (size 1.27 1.27)) (hide yes)))',
                '    (pin "1" (uuid "' + str(uuid.uuid4()) + '"))',
                '    (pin "2" (uuid "' + str(uuid.uuid4()) + '"))',
                "  )",
            ]
        )
        node_pins[str(it["id"])] = ((x - 5.08, y), (x + 5.08, y))

    # Add orthogonal wire connections between pin endpoints
    for edge in edges:
        if edge.source in node_pins and edge.target in node_pins:
            p1 = node_pins[edge.source][1]  # right pin of source
            p2 = node_pins[edge.target][0]  # left pin of target
            mid_x = _snap_grid((p1[0] + p2[0]) / 2.0)
            if abs(p1[1] - p2[1]) < 0.01:
                lines.append(
                    f'  (wire (pts (xy {p1[0]:.2f} {p1[1]:.2f}) (xy {p2[0]:.2f} {p2[1]:.2f})) (stroke (width 0) (type default)) (uuid "{uuid.uuid4()}"))'
                )
            else:
                lines.append(
                    f'  (wire (pts (xy {p1[0]:.2f} {p1[1]:.2f}) (xy {mid_x:.2f} {p1[1]:.2f})) (stroke (width 0) (type default)) (uuid "{uuid.uuid4()}"))'
                )
                lines.append(
                    f'  (wire (pts (xy {mid_x:.2f} {p1[1]:.2f}) (xy {mid_x:.2f} {p2[1]:.2f})) (stroke (width 0) (type default)) (uuid "{uuid.uuid4()}"))'
                )
                lines.append(
                    f'  (wire (pts (xy {mid_x:.2f} {p2[1]:.2f}) (xy {p2[0]:.2f} {p2[1]:.2f})) (stroke (width 0) (type default)) (uuid "{uuid.uuid4()}"))'
                )
            if edge.netName:
                esc_net = _escape_sexpr(edge.netName)
                lines.append(
                    f'  (label "{esc_net}" (at {mid_x:.2f} {p1[1]:.2f} 0) (effects (font (size 1.27 1.27))) (uuid "{uuid.uuid4()}"))'
                )

    lines.append(")")
    return "\n".join(lines)


def validate_kicad_sch_erc(sch_content: str) -> Dict[str, Any]:
    """Runs `kicad-cli sch erc` on a schematic string when kicad-cli is installed."""
    import shutil
    if not shutil.which("kicad-cli"):
        return {"available": False, "passed": None, "message": "kicad-cli not installed"}

    with tempfile.TemporaryDirectory() as tmpdir:
        sch_path = os.path.join(tmpdir, "check.kicad_sch")
        rpt_path = os.path.join(tmpdir, "erc.json")
        with open(sch_path, "w", encoding="utf-8") as f:
            f.write(sch_content)
        proc = subprocess.run(
            ["kicad-cli", "sch", "erc", "--format", "json", "--output", rpt_path, sch_path],
            capture_output=True,
            text=True,
        )
        return {
            "available": True,
            "passed": proc.returncode == 0,
            "returncode": proc.returncode,
            "stderr": proc.stderr.strip(),
        }


def export_kicad_sch(project: ProjectState) -> Tuple[str, str, str]:
    """Returns (content_str, filename, media_type)."""
    filename = f"{_slugify(project.name)}.kicad_sch"
    media_type = "application/x-kicad-schematic"

    if project.schematic and project.schematic.rawKicadSch:
        return project.schematic.rawKicadSch, filename, media_type

    sch_content = generate_kicad_sch_sexpr(project)
    return sch_content, filename, media_type


def export_kicad_pcb(project: ProjectState) -> Tuple[str, str, str]:
    """Returns (content_str, filename, media_type)."""
    filename = f"{_slugify(project.name)}.kicad_pcb"
    media_type = "application/x-kicad-pcb"

    if (
        project.optimization
        and project.optimization.layout
        and project.optimization.layout.rawKicadPcb
    ):
        return project.optimization.layout.rawKicadPcb, filename, media_type

    topology_name = project.spec.topology if project.spec else "buck"
    circuit = generate_circuit_for_topology(topology_name, f"{topology_name}_export", project.spec)

    # If components are in optimization layout, update positions
    if project.optimization and project.optimization.layout:
        for c in project.optimization.layout.components:
            if c.refDes in circuit.components:
                circuit.components[c.refDes].x = c.x
                circuit.components[c.refDes].y = c.y
                circuit.components[c.refDes].rotation = c.rotation

    pcb_content = export_to_kicad_pcb(circuit)
    return pcb_content, filename, media_type


def export_json(project: ProjectState) -> Tuple[str, str, str]:
    """Returns (content_str, filename, media_type)."""
    filename = f"{_slugify(project.name)}.json"
    media_type = "application/json"
    content = json.dumps(project.model_dump(), indent=2)
    return content, filename, media_type


def export_png(project: ProjectState) -> Tuple[bytes, str, str]:
    """Renders layout and returns (png_bytes, filename, media_type)."""
    filename = f"{_slugify(project.name)}.png"
    media_type = "image/png"

    topology_name = project.spec.topology if project.spec else "buck"
    circuit = generate_circuit_for_topology(topology_name, f"{topology_name}_export", project.spec)

    if project.optimization and project.optimization.layout:
        for c in project.optimization.layout.components:
            if c.refDes in circuit.components:
                circuit.components[c.refDes].x = c.x
                circuit.components[c.refDes].y = c.y
                circuit.components[c.refDes].rotation = c.rotation

    rasterizer = LayoutRasterizer(image_size=512)
    try:
        _, img = rasterizer.render(circuit, return_image=True)
        if img is not None:
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            return buf.getvalue(), filename, media_type
    except Exception as e:
        print(f"[!] Warning: LayoutRasterizer render failed: {e}. Generating fallback canvas.")

    # Fallback rendered canvas
    img = Image.new("RGBA", (512, 512), (18, 18, 20, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([20, 20, 492, 492], outline=(60, 60, 65), width=2)
    draw.text((40, 40), f"NL2PCB Layout Preview: {project.name}", fill=(220, 220, 220))
    draw.text((40, 70), f"Topology: {topology_name.upper()}", fill=(160, 160, 165))
    draw.text((40, 100), f"Stage: {project.currentStage.upper()}", fill=(100, 200, 120))

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue(), filename, media_type


def export_glb(project: ProjectState) -> Tuple[bytes, str, str]:
    """Returns (glb_bytes, filename, media_type)."""
    filename = f"{_slugify(project.name)}.glb"
    media_type = "model/gltf-binary"
    
    pcb_content, _, _ = export_kicad_pcb(project)
    
    # Cache based on PCB content hash
    content_hash = hashlib.sha256(pcb_content.encode('utf-8')).hexdigest()
    cache_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "rendered")
    os.makedirs(cache_dir, exist_ok=True)
    cache_file = os.path.join(cache_dir, f"{content_hash}.glb")
    
    if os.path.exists(cache_file):
        with open(cache_file, "rb") as f:
            return f.read(), filename, media_type

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_pcb = os.path.join(tmpdir, "board.kicad_pcb")
        tmp_glb = os.path.join(tmpdir, "board.glb")
        
        with open(tmp_pcb, "w", encoding="utf-8") as f:
            f.write(pcb_content)
            
        try:
            subprocess.run([
                "kicad-cli", "pcb", "export", "glb",
                "--output", tmp_glb,
                "--include-tracks", "--include-zones", "--include-pads", "--include-silkscreen",
                "--subst-models",
                tmp_pcb
            ], check=True, capture_output=True)
            
            with open(tmp_glb, "rb") as f:
                glb_bytes = f.read()
                
            # Save to cache
            with open(cache_file, "wb") as f:
                f.write(glb_bytes)
                
            return glb_bytes, filename, media_type
        except subprocess.CalledProcessError as e:
            raise Exception(f"kicad-cli export failed: {e.stderr.decode('utf-8', errors='ignore')}")

