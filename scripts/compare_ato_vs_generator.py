"""
Phase 4: atopile (.ato) vs Python Topology Generator Consistency Check.
Compares buck, boost, and ldo generated through:
  (a) Python topology generator (export_service.generate_circuit_for_topology)
  (b) .ato template via synthesis.py (ato build)

Reports component and netlist diffs in reports/ato_consistency.json without
silently fixing mismatches.
"""

import asyncio
import json
import sys
import uuid
from pathlib import Path
from typing import Any, Dict, List

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
if str(ROOT_DIR / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "backend"))

from backend.models import CircuitSpec as APICircuitSpec
from backend.export_service import generate_circuit_for_topology
from backend.synthesis import generate_project_files, run_atopile_build, parse_sexp

REPORT_PATH = ROOT_DIR / "reports" / "ato_consistency.json"

SPECS = {
    "buck": APICircuitSpec(topology="buck", vin="12V", vout="5V", current="2A", frequency="500kHz"),
    "boost": APICircuitSpec(topology="boost", vin="5V", vout="12V", current="1.2A", frequency="800kHz"),
    "ldo": APICircuitSpec(topology="ldo", vin="5V", vout="3.3V", current="0.5A", frequency=""),
}


def _classify_ref(ref: str) -> str:
    r = ref.upper()
    if r.startswith("U") or "IC" in r:
        return "IC"
    if r.startswith("C"):
        return "C"
    if r.startswith("L") or "IND" in r:
        return "L"
    if r.startswith("R"):
        return "R"
    if r.startswith("D"):
        return "D"
    if r.startswith("J"):
        return "CONN"
    return "OTHER"


async def _compare_one(topo: str, spec: APICircuitSpec) -> Dict[str, Any]:
    # (a) Python generator
    py_circ = generate_circuit_for_topology(topo, f"cmp_{topo}", spec, seed=42)
    py_comps = [
        {
            "refdes": c.refdes,
            "kind": _classify_ref(c.refdes),
            "value": c.value,
            "footprint": c.footprint,
        }
        for c in py_circ.components.values()
    ]
    py_nets = sorted(list(py_circ.nets.keys()))

    # (b) atopile template via synthesis.py
    job_id = f"ato_cmp_{topo}_{uuid.uuid4().hex[:8]}"
    ato_info: Dict[str, Any] = {}
    try:
        job_dir = await generate_project_files(spec, job_id)
        await asyncio.wait_for(run_atopile_build(job_dir), timeout=25.0)
        build_dir = Path(job_dir) / "build" / "default"
        net_file = build_dir / "default.net"
        sch_file = build_dir / "default.kicad_sch"

        if net_file.exists():
            graph = parse_sexp(str(net_file))
            source_file = str(net_file)
        elif sch_file.exists():
            graph = parse_sexp(str(sch_file))
            source_file = str(sch_file)
        else:
            # Check any .net file in build/
            found_nets = list((Path(job_dir) / "build").rglob("*.net"))
            if found_nets:
                graph = parse_sexp(str(found_nets[0]))
                source_file = str(found_nets[0])
            else:
                graph = None
                source_file = None

        ato_comps = [
            {"refdes": n.id, "kind": _classify_ref(n.id), "value": n.label, "footprint": n.footprint or n.type}
            for n in (graph.nodes if graph else [])
        ]
        ato_nets = sorted(list({e.id for e in (graph.edges if graph else [])}))
        ato_info = {
            "status": "ok",
            "source_file": source_file,
            "component_count": len(ato_comps),
            "components": ato_comps,
            "nets": ato_nets,
        }
    except asyncio.TimeoutError:
        ato_info = {
            "status": "unavailable",
            "error": "ato build timed out after 25s",
            "component_count": 0,
            "components": [],
            "nets": [],
        }
    except Exception as exc:
        ato_info = {
            "status": "failed",
            "error": str(exc),
            "component_count": 0,
            "components": [],
            "nets": [],
        }

    # Compute normalized diffs
    py_kinds: Dict[str, int] = {}
    for c in py_comps:
        py_kinds[c["kind"]] = py_kinds.get(c["kind"], 0) + 1

    ato_kinds: Dict[str, int] = {}
    for c in ato_info.get("components", []):
        ato_kinds[c["kind"]] = ato_kinds.get(c["kind"], 0) + 1

    kind_diff = {}
    for k in sorted(set(py_kinds.keys()) | set(ato_kinds.keys())):
        if py_kinds.get(k, 0) != ato_kinds.get(k, 0):
            kind_diff[k] = {"python_generator": py_kinds.get(k, 0), "atopile_template": ato_kinds.get(k, 0)}

    match = (ato_info["status"] == "ok") and (len(kind_diff) == 0) and (len(py_comps) == ato_info["component_count"])

    return {
        "topology": topo,
        "match": match,
        "python_generator": {
            "component_count": len(py_comps),
            "component_kinds": py_kinds,
            "components": py_comps,
            "nets": py_nets,
        },
        "atopile": ato_info,
        "diff": {
            "component_count_diff": len(py_comps) - ato_info["component_count"],
            "component_kinds_diff": kind_diff,
            "nets_only_in_python": sorted(list(set(n.lower() for n in py_nets) - set(n.lower() for n in ato_info.get("nets", [])))),
            "nets_only_in_atopile": sorted(list(set(n.lower() for n in ato_info.get("nets", [])) - set(n.lower() for n in py_nets))),
        },
    }


async def main_async() -> int:
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    results = {}
    for topo, spec in SPECS.items():
        print(f"[*] Comparing {topo}: Python generator vs atopile...")
        results[topo] = await _compare_one(topo, spec)
        print(f"    match={results[topo]['match']}, py_comps={results[topo]['python_generator']['component_count']}, ato_status={results[topo]['atopile']['status']}, ato_comps={results[topo]['atopile']['component_count']}")

    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        json.dump({"circuits": results}, f, indent=2)
    print(f"[+] Wrote {REPORT_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main_async()))
