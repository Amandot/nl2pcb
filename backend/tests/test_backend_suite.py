"""
Offline, GPU-free backend test suite (compatible with both pytest and unittest).
Covers Phase 1-5 fixes: health endpoint, CircuitSpec unit parsing, regex NLP parser,
atomic project persistence & layout invalidation, KiCad schematic export, job cancellation,
and synthesis template error handling.
"""

import asyncio
import unittest
from fastapi.testclient import TestClient

from backend.main import app
from backend.models import (
    CircuitSpec,
    OptimizationData,
    OptimizationMetrics,
    PCBComponent3D,
    PCBLayout,
    ProjectCreateRequest,
    ProjectUpdateRequest,
    SchematicGraph,
    Node,
    NodePosition,
    Edge,
)
from backend.nlp_parser import (
    regex_fallback_parse,
    is_under_confident,
    generate_clarification,
)
from backend import projects_service
from backend.export_service import generate_kicad_sch_sexpr
from backend.synthesis import generate_project_files


class BackendSuiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def test_health_is_cheap_and_ok(self):
        res = self.client.get("/health")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["service"], "nl2pcb-backend")

    def test_circuit_spec_parses_units_and_validates_topologies(self):
        spec = CircuitSpec(topology="buck", vin="12 volts", vout="3,3V", current="2A")
        self.assertEqual(spec.topology, "buck")

        spec_mv = CircuitSpec(topology="ldo", vin="5V", vout="3300 mV", current="0.5A")
        self.assertEqual(spec_mv.vout, "3300 mV")

        with self.assertRaises(ValueError):
            CircuitSpec(topology="buck", vin="5V", vout="12V", current="1A")

        with self.assertRaises(ValueError):
            CircuitSpec(topology="boost", vin="12V", vout="5V", current="1A")

        with self.assertRaises(ValueError):
            CircuitSpec(topology="ldo", vin="3.3V", vout="5V", current="1A")

    def test_regex_parser_step_down_up_and_missing_current(self):
        parsed_down = regex_fallback_parse("12V to 3.3V step-down converter at 2A")
        self.assertEqual(parsed_down["topology"], "buck")
        self.assertFalse(is_under_confident(parsed_down))

        parsed_up = regex_fallback_parse("3.7V to 5V step-up converter")
        self.assertEqual(parsed_up["topology"], "boost")
        self.assertEqual(parsed_up["current"], "unknown")
        self.assertTrue(is_under_confident(parsed_up))
        self.assertIn("load current", generate_clarification(parsed_up))

    def test_project_update_clears_stale_raw_kicad_pcb(self):
        created = projects_service.create_project(ProjectCreateRequest(name="Test Sync Project"))
        pid = created.id
        try:
            comp1 = PCBComponent3D(
                id="U1", refDes="U1", type="IC", x=10.0, y=10.0, rotation=0, side="top", footprint="SOT-23-6"
            )
            layout1 = PCBLayout(width=40.0, height=30.0, components=[comp1], rawKicadPcb="(kicad_pcb (version 2023))")
            opt1 = OptimizationData(
                layout=layout1,
                paretoFront=[],
                convergence=[],
                metrics=OptimizationMetrics(emiReductionPercent=10.0, traceLengthReductionPercent=12.0, placementTime=1.0),
            )
            projects_service.update_project(pid, ProjectUpdateRequest(optimization=opt1))

            # Move component while passing same stale rawKicadPcb -> backend should clear it
            comp2 = PCBComponent3D(
                id="U1", refDes="U1", type="IC", x=20.0, y=15.0, rotation=0, side="top", footprint="SOT-23-6"
            )
            layout2 = PCBLayout(width=40.0, height=30.0, components=[comp2], rawKicadPcb="(kicad_pcb (version 2023))")
            opt2 = OptimizationData(
                layout=layout2,
                paretoFront=[],
                convergence=[],
                metrics=opt1.metrics,
            )
            updated = projects_service.update_project(pid, ProjectUpdateRequest(optimization=opt2))
            self.assertIsNotNone(updated)
            self.assertIsNone(updated.optimization.layout.rawKicadPcb)
        finally:
            projects_service.delete_project(pid)

    def test_kicad_sch_exporter_has_lib_symbols_and_escapes(self):
        proj = projects_service.create_project(ProjectCreateRequest(name='Test "Quote" Board'))
        try:
            proj.schematic = SchematicGraph(
                nodes=[
                    Node(id="U1", label="U1", value='LDO "3.3V"', footprint="SOT-223", position=NodePosition(x=80, y=80)),
                    Node(id="C1", label="C1", value="10uF", footprint="C0805", position=NodePosition(x=240, y=80)),
                ],
                edges=[Edge(id="e1", source="U1", target="C1", netName="VOUT")],
            )
            sch = generate_kicad_sch_sexpr(proj)
            self.assertIn("(lib_symbols", sch)
            self.assertIn('(symbol "Device:SOT-223"', sch)
            self.assertIn('Test \\"Quote\\" Board', sch)
            self.assertIn('LDO \\"3.3V\\"', sch)
            self.assertIn('(label "VOUT"', sch)
        finally:
            projects_service.delete_project(proj.id)

    def test_synthesis_rejects_unknown_topology(self):
        spec = CircuitSpec(topology="quantum_flux", vin="5V", vout="3.3V", current="1A")
        with self.assertRaises(ValueError):
            asyncio.run(generate_project_files(spec, "test-job-invalid"))

    def test_examples_and_job_cancel_endpoint(self):
        res = self.client.get("/api/examples")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(res.json()), 5)

        cancel_404 = self.client.post("/api/jobs/nonexistent-job-id/cancel")
        self.assertEqual(cancel_404.status_code, 404)


if __name__ == "__main__":
    unittest.main()
