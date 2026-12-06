"""
Phase 3: Full Pipeline Validation on the 5 Reference Circuits.
Runs NLU -> Schematic -> NSGA-II Optimization (with 100-sample random-placement
mean baseline) -> FreeRouting (if available) -> kicad-cli DRC (if available)
for: buck, boost, ldo, opamp_filter, mcu_board.

Writes reports/validation_summary.json and reports/validation_summary.md.
Never hardcodes or estimates unavailable tools; records status="unavailable".
"""

import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List

import numpy as np

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
if str(ROOT_DIR / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "backend"))

from backend.gemini_nlp_service import GeminiNLPService
from backend.models import CircuitSpec as APICircuitSpec
from backend.export_service import generate_circuit_for_topology
from pipeline.generators.placement_generator import generate_random_placement
from pipeline.generators.kicad_exporter import export_to_kicad_pcb
from pipeline.gnn.metrics import compute_hpwl, compute_overlap_penalty, compute_boundary_penalty
from pipeline.optimization.objectives import evaluate_population_objectives
from pipeline.optimization.nsga2 import NSGA2Optimizer

REPORT_JSON = ROOT_DIR / "reports" / "validation_summary.json"
REPORT_MD = ROOT_DIR / "reports" / "validation_summary.md"

REFERENCE_PROMPTS = {
    "buck": "Design a 12V to 5V 2A synchronous buck converter switching at 500kHz",
    "boost": "Design a 5V to 12V 1.2A boost converter switching at 800kHz",
    "ldo": "Design a 5V to 3.3V 500mA low-noise LDO linear regulator",
    "opamp_filter": "Design a 10kHz Sallen-Key low-pass op-amp filter with 5V supply",
    "mcu_board": "Design an RP2040 MCU dev board with USB-C 5V input, 3.3V VDD, and 12MHz crystal",
}

BASELINE_SAMPLES = 100


def _compute_random_baseline(circuit_spec, samples: int = BASELINE_SAMPLES, seed: int = 42) -> Dict[str, Any]:
    """
    Single clearly defined baseline: 100 random valid-region placements, mean across samples.
    """
    rng = np.random.default_rng(seed)
    layouts: List[Dict[str, Dict[str, float]]] = []
    for _ in range(samples):
        placed = generate_random_placement(circuit_spec, rng)
        layouts.append({
            ref: {"x": comp.x, "y": comp.y, "rotation": comp.rotation}
            for ref, comp in placed.components.items()
        })

    fitnesses = evaluate_population_objectives(circuit_spec, layouts)
    return {
        "definition": f"random_placement_{samples}_samples_mean",
        "samples": samples,
        "mean_emi": round(float(np.mean([f.emi_score for f in fitnesses])), 2),
        "mean_hpwl_mm": round(float(np.mean([f.trace_length_mm for f in fitnesses])), 2),
        "mean_area_mm2": round(float(np.mean([f.board_area_mm2 for f in fitnesses])), 2),
    }


def _check_routing_and_drc(pcb_content: str) -> Dict[str, Any]:
    kicad_cli = shutil.which("kicad-cli")
    jar_path = Path("/opt/freerouting/freerouting.jar")
    if not jar_path.exists():
        jar_path = ROOT_DIR / "freerouting.jar"

    routing_result: Dict[str, Any]
    drc_result: Dict[str, Any]

    if not kicad_cli or not jar_path.exists():
        missing = []
        if not kicad_cli:
            missing.append("kicad-cli")
        if not jar_path.exists():
            missing.append("freerouting.jar")
        reason = f"Missing required tool(s): {', '.join(missing)}"
        routing_result = {
            "status": "unavailable",
            "reason": reason,
            "nets_routed": None,
            "total_nets": None,
            "completion_percent": None,
            "via_count": None,
            "runtime_s": None,
        }
        drc_result = {
            "status": "unavailable",
            "reason": "kicad-cli not installed" if not kicad_cli else "routed board unavailable",
            "passed": None,
            "violations_by_type": None,
        }
        return {"routing": routing_result, "drc": drc_result}

    with tempfile.TemporaryDirectory() as tmpdir:
        pcb_path = Path(tmpdir) / "board.kicad_pcb"
        dsn_path = Path(tmpdir) / "board.dsn"
        ses_path = Path(tmpdir) / "board.ses"
        drc_json = Path(tmpdir) / "drc.json"
        pcb_path.write_text(pcb_content, encoding="utf-8")

        t0 = time.perf_counter()
        try:
            subprocess.run([kicad_cli, "pcb", "export", "specctra", "--output", str(dsn_path), str(pcb_path)], check=True, capture_output=True)
            subprocess.run(["java", "-jar", str(jar_path), "-de", str(dsn_path), "-do", str(ses_path), "-mp", "15"], check=True, capture_output=True)
            rt = round(time.perf_counter() - t0, 3)
            routing_result = {"status": "ok", "runtime_s": rt, "via_count": None, "nets_routed": None, "total_nets": None, "completion_percent": None}
        except Exception as exc:
            routing_result = {"status": "failed", "reason": str(exc), "runtime_s": round(time.perf_counter() - t0, 3)}

        try:
            subprocess.run([kicad_cli, "pcb", "drc", "--format", "json", "--output", str(drc_json), str(pcb_path)], check=False, capture_output=True)
            if drc_json.exists():
                drc_data = json.loads(drc_json.read_text(encoding="utf-8"))
                viols = drc_data.get("violations", [])
                by_type: Dict[str, int] = {}
                for v in viols:
                    t = v.get("type", "unknown")
                    by_type[t] = by_type.get(t, 0) + 1
                drc_result = {"status": "ok", "passed": len(viols) == 0, "total_violations": len(viols), "violations_by_type": by_type}
            else:
                drc_result = {"status": "failed", "reason": "drc.json not generated"}
        except Exception as exc:
            drc_result = {"status": "failed", "reason": str(exc)}

    return {"routing": routing_result, "drc": drc_result}


def main() -> int:
    REPORT_JSON.parent.mkdir(parents=True, exist_ok=True)
    summary: Dict[str, Any] = {
        "baseline_definition": f"random_placement_{BASELINE_SAMPLES}_samples_mean",
        "circuits": {},
    }

    md_lines = [
        "# NL2PCB Reference Circuits Validation Summary",
        "",
        f"**Baseline Definition:** Random placement ({BASELINE_SAMPLES} samples, mean)",
        "",
        "| Topology | NLU (s) | Schem (s) | Opt (s) | Baseline EMI → Opt EMI | Baseline HPWL → Opt HPWL | Baseline Area → Opt Area | Routing | `kicad-cli` DRC | Geom Overlap / Bound |",
        "|---|---:|---:|---:|---|---|---|----|---|---|",
    ]

    for topo_name, prompt in REFERENCE_PROMPTS.items():
        print(f"\n=== Validating {topo_name} ===")
        t_nlu0 = time.perf_counter()
        nlp_res = GeminiNLPService.parse(prompt)
        nlu_s = round(time.perf_counter() - t_nlu0, 3)

        if nlp_res.get("status") != "ok":
            summary["circuits"][topo_name] = {"status": "failed", "stage": "nlu", "reason": nlp_res}
            md_lines.append(f"| `{topo_name}` | {nlu_s} | - | - | FAILED | - | - | unavailable | unavailable | - |")
            continue

        spec = APICircuitSpec(**nlp_res["spec"])

        t_sch0 = time.perf_counter()
        circuit = generate_circuit_for_topology(topo_name, f"val_{topo_name}", spec, seed=42)
        sch_s = round(time.perf_counter() - t_sch0, 3)

        baseline = _compute_random_baseline(circuit, samples=BASELINE_SAMPLES, seed=42)

        t_opt0 = time.perf_counter()
        opt = NSGA2Optimizer(circuit_spec=circuit, pop_size=12, generations=8, seed=42)
        opt_res = opt.optimize()
        opt_s = round(time.perf_counter() - t_opt0, 3)

        ba = opt_res["metrics"]["beforeAfter"]
        opt_emi = ba["afterEmi"]
        opt_hpwl = ba["afterTraceLength"]
        opt_area = ba["afterArea"]

        layout_dict = {
            c["refDes"]: {"x": c["x"], "y": c["y"], "rotation": c["rotation"]}
            for c in opt_res["layout"]["components"]
        }
        c_dict = circuit.to_dict()
        geom_ov = round(float(compute_overlap_penalty(c_dict, layout_dict, clearance_mm=0.6)), 4)
        geom_bd = round(float(compute_boundary_penalty(c_dict, layout_dict, margin_mm=2.0)), 4)

        pcb_content = opt_res["layout"].get("rawKicadPcb") or export_to_kicad_pcb(circuit)
        eda_res = _check_routing_and_drc(pcb_content)

        emi_source = opt_res["paretoFront"][0].get("emi_source", "unknown") if opt_res.get("paretoFront") else "unknown"

        summary["circuits"][topo_name] = {
            "status": "partial" if eda_res["routing"]["status"] != "ok" or eda_res["drc"]["status"] != "ok" else "ok",
            "emi_source": emi_source,
            "stage_times_s": {
                "nlu": nlu_s,
                "schematic": sch_s,
                "layout_optimization": opt_s,
                "routing": eda_res["routing"].get("runtime_s"),
            },
            "baseline": baseline,
            "optimized": {
                "emi": opt_emi,
                "hpwl_mm": opt_hpwl,
                "area_mm2": opt_area,
                "fitness": opt_res["metrics"]["bestFitness"],
            },
            "geometric_drc": {
                "overlap_penalty": geom_ov,
                "boundary_penalty": geom_bd,
            },
            "routing": eda_res["routing"],
            "kicad_drc": eda_res["drc"],
        }

        r_str = eda_res["routing"]["status"]
        d_str = eda_res["drc"]["status"]
        md_lines.append(
            f"| `{topo_name}` | {nlu_s} | {sch_s} | {opt_s} | "
            f"{baseline['mean_emi']} → {opt_emi} ({emi_source}) | "
            f"{baseline['mean_hpwl_mm']}mm → {opt_hpwl}mm | "
            f"{baseline['mean_area_mm2']}mm² → {opt_area}mm² | "
            f"{r_str} | {d_str} | {geom_ov} / {geom_bd} |"
        )

    with open(REPORT_JSON, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    with open(REPORT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(md_lines) + "\n")

    print(f"\n[+] Wrote {REPORT_JSON} and {REPORT_MD}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
