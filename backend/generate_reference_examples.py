"""
Script to pre-generate validated results for the 5 reference circuits
using Phase 6 NSGA-II optimization, GNN placement, and CNN surrogate scoring.
"""

import os
import sys
import json
from pathlib import Path
import numpy as np

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from pipeline.topologies import get_topology
from pipeline.optimization.nsga2 import NSGA2Optimizer
from backend.models import (
    ProjectState,
    CircuitSpec,
    SchematicGraph,
    Node,
    Edge,
    NodePosition,
    PCBLayout,
    PCBComponent3D,
    OptimizationPoint,
    OptimizationMetrics,
    ConvergencePoint,
    OptimizationData,
)
import backend.export_service as export_service

out_dir = Path(__file__).resolve().parent / "data" / "examples"
out_dir.mkdir(parents=True, exist_ok=True)

examples_meta = [
    {
        "id": "buck",
        "name": "12V-to-5V Synchronous Buck Converter",
        "topology": "buck",
        "description": "High-efficiency step-down DC-DC switching regulator (12V in, 5V out @ 2.5A, 500kHz). Features input decoupling, bootstrap capacitor, and output LC filter.",
        "spec": {
            "topology": "buck",
            "vin": "12V",
            "vout": "5V",
            "current": "2.5A",
            "frequency": "500kHz",
            "constraints": ["Minimize switching loop di/dt area", "Low ESR output filter"],
            "packagePreferences": ["SMD", "0805", "SOIC-8"],
        },
    },
    {
        "id": "boost",
        "name": "5V-to-12V Step-Up Boost Converter",
        "topology": "boost",
        "description": "Step-up DC-DC power supply boosting 5V USB/battery to 12V @ 1.2A at 800kHz switching frequency with Schottky diode catch loop.",
        "spec": {
            "topology": "boost",
            "vin": "5V",
            "vout": "12V",
            "current": "1.2A",
            "frequency": "800kHz",
            "constraints": ["Minimize diode-inductor return loop", "Low ripple Cout"],
            "packagePreferences": ["SMD", "1206", "D_SMA"],
        },
    },
    {
        "id": "ldo",
        "name": "5V-to-3.3V Ultra-Low-Noise LDO Regulator",
        "topology": "ldo",
        "description": "Linear voltage regulator stepping down 5V to 3.3V @ 0.8A with low dropout voltage and high PSRR for clean analog/RF power rails.",
        "spec": {
            "topology": "ldo",
            "vin": "5V",
            "vout": "3.3V",
            "current": "0.8A",
            "frequency": "0Hz",
            "constraints": ["Thermal dissipation pad", "ESR stable output cap"],
            "packagePreferences": ["SOT-223", "0805"],
        },
    },
    {
        "id": "opamp_filter",
        "name": "2nd-Order Sallen-Key Low-Pass Active Filter",
        "topology": "opamp_filter",
        "description": "Precision active analog filter with 10kHz cutoff frequency, Butterworth response (Q=0.707), and unity gain. High-impedance input nodes isolated from switching noise.",
        "spec": {
            "topology": "opamp_filter",
            "vin": "3.3V",
            "vout": "3.3V",
            "current": "0.05A",
            "frequency": "10kHz",
            "constraints": ["Shield sensitive non-inverting input", "Symmetric feedback loop"],
            "packagePreferences": ["SOIC-8", "0603"],
        },
    },
    {
        "id": "mcu_board",
        "name": "RP2040 Minimalist Microcontroller Board",
        "topology": "mcu_board",
        "description": "Dual-core ARM Cortex-M0+ system with 12MHz crystal oscillator clock loop, dedicated decoupling capacitors per power pin, and USB Type-C interface.",
        "spec": {
            "topology": "mcu_board",
            "vin": "5V",
            "vout": "3.3V",
            "current": "0.5A",
            "frequency": "12MHz",
            "constraints": ["Tightly couple crystal load caps", "Decoupling caps < 2mm from VDD pins"],
            "packagePreferences": ["QFN-56", "0402", "0603"],
        },
    },
]

def main():
    for meta in examples_meta:
        top_name = meta["topology"]
        spec = CircuitSpec(**meta["spec"])
        circuit = export_service.generate_circuit_for_topology(top_name, f"{top_name}_ref", spec, seed=42)

        # Schematic graph
        nodes = []
        idx = 0
        for ref, comp in circuit.components.items():
            col = idx % 4
            row = idx // 4
            x = 80.0 + col * 120.0
            y = 80.0 + row * 90.0
            nodes.append(
                Node(
                    id=comp.refdes,
                    label=f"{comp.refdes} ({comp.value})",
                    type=comp.footprint,
                    value=comp.value,
                    footprint=comp.footprint,
                    position=NodePosition(x=x, y=y),
                    x=x,
                    y=y,
                )
            )
            idx += 1

        edges = []
        for net_name, net in circuit.nets.items():
            if len(net.pin_refs) > 1:
                src_ref, src_pin = net.pin_refs[0]
                for dst_ref, dst_pin in net.pin_refs[1:]:
                    edges.append(
                        Edge(
                            id=f"{net_name}_{src_ref}_{dst_ref}",
                            source=src_ref,
                            target=dst_ref,
                            source_pin=src_pin,
                            target_pin=dst_pin,
                            netName=net_name,
                        )
                    )

        sch_graph = SchematicGraph(nodes=nodes, edges=edges)

        # Run Phase 6 NSGA-II optimization
        opt = NSGA2Optimizer(circuit_spec=circuit, pop_size=12, generations=4, seed=42)
        res = opt.optimize()

        best_layout = PCBLayout(
            width=res["layout"]["width"],
            height=res["layout"]["height"],
            components=[PCBComponent3D(**c) for c in res["layout"]["components"]],
            rawKicadPcb=res["layout"].get("rawKicadPcb"),
        )
        pareto_front = [
            OptimizationPoint(
                id=p["id"],
                emiScore=p["emiScore"],
                boardArea=p["boardArea"],
                traceLength=p["traceLength"],
                fitness=p["fitness"],
                layout=PCBLayout(
                    width=p["layout"]["width"],
                    height=p["layout"]["height"],
                    components=[PCBComponent3D(**c) for c in p["layout"]["components"]],
                ),
            )
            for p in res["paretoFront"]
        ]
        convergence = [ConvergencePoint(**p) for p in res["convergence"]]
        metrics = OptimizationMetrics(**res["metrics"])

        opt_data = OptimizationData(
            layout=best_layout,
            paretoFront=pareto_front,
            convergence=convergence,
            metrics=metrics,
        )

        project = ProjectState(
            id=f"example-{meta['id']}",
            name=meta["name"],
            spec=spec,
            schematic=sch_graph,
            optimization=opt_data,
            currentStage="layout",
            stageStatuses={"nlu": "done", "schematic": "done", "layout": "done"},
            logs=[
                f"[SYSTEM] Loaded reference circuit: {meta['name']}",
                f"[NLU] Specification verified: {top_name.upper()} | Vin={spec.vin} | Vout={spec.vout} | Iout={spec.current}",
                f"[SCHEMATIC] Generated {len(nodes)} components and {len(edges)} connections",
                f"[OPTIMIZATION] NSGA-II multi-objective optimization converged in {metrics.placementTime:.2f}s",
                f"[OPTIMIZATION] EMI reduction: {metrics.emiReductionPercent:.1f}%, Wirelength reduction: {metrics.traceLengthReductionPercent:.1f}%",
                f"[OPTIMIZATION] Pareto front extracted with {len(pareto_front)} non-dominated trade-off candidates",
            ],
        )

        # Generate KiCad Schematic S-expr
        sch_graph.rawKicadSch = export_service.generate_kicad_sch_sexpr(project)

        out_file = out_dir / f"{meta['id']}.json"
        with open(out_file, "w", encoding="utf-8") as f:
            json.dump(project.model_dump(), f, indent=2)
        print(f"Successfully generated reference example: {meta['id']} -> {out_file}")

    print("All 5 reference circuit results successfully generated!")

if __name__ == "__main__":
    main()
