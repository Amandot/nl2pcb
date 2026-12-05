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
        try:
            if hasattr(spec, "vin") and spec.vin:
                vin_val = float(str(spec.vin).lower().replace("v", "").strip())
                params["vin_v"] = vin_val
            if hasattr(spec, "vout") and spec.vout:
                vout_val = float(str(spec.vout).lower().replace("v", "").strip())
                params["vout_v"] = vout_val
            if hasattr(spec, "current") and spec.current:
                curr_val = float(str(spec.current).lower().replace("a", "").strip())
                params["iout_a"] = curr_val
            if hasattr(spec, "frequency") and spec.frequency:
                f_str = str(spec.frequency).lower()
                if "k" in f_str:
                    params["fsw_hz"] = int(float(f_str.replace("khz", "").replace("k", "")) * 1000)
                elif "m" in f_str:
                    params["fsw_hz"] = int(float(f_str.replace("mhz", "").replace("m", "")) * 1000000)
        except Exception:
            pass

    return topo.build_circuit(circuit_id, params)


def generate_kicad_sch_sexpr(project: ProjectState) -> str:
    """Generates standard KiCad 7/8/9 .kicad_sch S-expression format."""
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    sch_uuid = str(uuid.uuid4())
    title = project.name or "NL2PCB Schematic"

    lines = [
        "(kicad_sch",
        '  (version 20230121)',
        '  (generator "nl2pcb")',
        '  (generator_version "1.0")',
        f'  (uuid "{sch_uuid}")',
        '  (paper "A4")',
        '  (title_block',
        f'    (title "{title}")',
        f'    (date "{now_str}")',
        '    (company "NL2PCB Automated AI Synthesizer")',
        '  )',
    ]

    # Collect nodes and edges
    nodes = project.schematic.nodes if project.schematic else []
    edges = project.schematic.edges if project.schematic else []

    # If no schematic graph nodes, generate from topology if spec exists
    if not nodes and project.spec:
        try:
            circ = generate_circuit_for_topology(project.spec.topology, f"{project.spec.topology}_export", project.spec)
            idx = 0
            for ref, comp in circ.components.items():
                x = 50.0 + (idx % 4) * 40.0
                y = 50.0 + (idx // 4) * 35.0
                lines.append(f'  (symbol (lib_id "Device:{comp.footprint}") (at {x:.2f} {y:.2f} 0) (unit 1)')
                lines.append('    (in_bom yes) (on_board yes) (dnp no)')
                lines.append(f'    (uuid "{uuid.uuid4()}")')
                lines.append(f'    (property "Reference" "{comp.refdes}" (at {x:.2f} {y-3.0:.2f} 0) (effects (font (size 1.27 1.27))))')
                lines.append(f'    (property "Value" "{comp.value}" (at {x:.2f} {y+3.0:.2f} 0) (effects (font (size 1.27 1.27))))')
                lines.append(f'    (property "Footprint" "{comp.footprint}" (at {x:.2f} {y:.2f} 0) (effects (font (size 1.27 1.27)) (hide yes)))')
                lines.append('  )')
                idx += 1
            lines.append(")")
            return "\n".join(lines)
        except Exception:
            pass

    # Use existing nodes
    for idx, node in enumerate(nodes):
        x = node.position.x if node.position else (50.0 + (idx % 4) * 45.0)
        y = node.position.y if node.position else (50.0 + (idx // 4) * 40.0)
        val = node.value or node.label or "Unknown"
        fp = node.footprint or "SMD"
        lines.append(f'  (symbol (lib_id "Device:{fp}") (at {x:.2f} {y:.2f} 0) (unit 1)')
        lines.append('    (in_bom yes) (on_board yes) (dnp no)')
        lines.append(f'    (uuid "{uuid.uuid4()}")')
        lines.append(f'    (property "Reference" "{node.id}" (at {x:.2f} {y-3.0:.2f} 0) (effects (font (size 1.27 1.27))))')
        lines.append(f'    (property "Value" "{val}" (at {x:.2f} {y+3.0:.2f} 0) (effects (font (size 1.27 1.27))))')
        lines.append(f'    (property "Footprint" "{fp}" (at {x:.2f} {y:.2f} 0) (effects (font (size 1.27 1.27)) (hide yes)))')
        lines.append('  )')

    # Add wire connections for edges
    node_coords = {
        n.id: (n.position.x if n.position else (50.0 + (i % 4) * 45.0),
               n.position.y if n.position else (50.0 + (i // 4) * 40.0))
        for i, n in enumerate(nodes)
    }
    for edge in edges:
        if edge.source in node_coords and edge.target in node_coords:
            p1 = node_coords[edge.source]
            p2 = node_coords[edge.target]
            lines.append(f'  (wire (pts (xy {p1[0]:.2f} {p1[1]:.2f}) (xy {p2[0]:.2f} {p2[1]:.2f})) (stroke (width 0) (type default)) (uuid "{uuid.uuid4()}"))')

    lines.append(")")
    return "\n".join(lines)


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

