import os
import json
import uuid
import asyncio
import sexpdata
from typing import Dict, List
from backend.models import CircuitSpec, SchematicGraph, SynthesisJobStatus, Node, Edge

JOBS: Dict[str, SynthesisJobStatus] = {}

def get_job(job_id: str) -> SynthesisJobStatus:
    return JOBS.get(job_id)

def create_job() -> str:
    job_id = str(uuid.uuid4())
    JOBS[job_id] = SynthesisJobStatus(job_id=job_id, status="pending")
    return job_id

async def generate_project_files(spec: CircuitSpec, job_id: str) -> str:
    job_dir = os.path.join(os.path.dirname(__file__), "jobs", job_id)
    os.makedirs(job_dir, exist_ok=True)
    
    # Write ato.yaml
    ato_yaml_content = """ato-version: ^0.2.69
paths:
  src: .
builds:
  default:
    entry: main.ato:Main
"""
    with open(os.path.join(job_dir, "ato.yaml"), "w", encoding="utf-8") as f:
        f.write(ato_yaml_content)
        
    # Write main.ato
    topo = spec.topology.lower()
    if "buck" in topo:
        template = "buck.ato"
        template_class = "BuckConverter"
    elif "boost" in topo:
        template = "boost.ato"
        template_class = "BoostConverter"
    elif "ldo" in topo:
        template = "ldo.ato"
        template_class = "LDO"
    else:
        raise ValueError(
            f"Synthesis template missing: No .ato template available for topology '{spec.topology}'. Supported .ato templates: buck, boost, ldo."
        )
        
    main_ato_content = f"""import {template_class} from "../../templates/{template}"

module Main:
    circuit = new {template_class}
"""
    with open(os.path.join(job_dir, "main.ato"), "w", encoding="utf-8") as f:
        f.write(main_ato_content)
    
    return job_dir

async def run_atopile_build(job_dir: str):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["ATO_NONINTERACTIVE"] = "1"
    
    process = await asyncio.create_subprocess_shell(
        "ato build --build-dir build",
        cwd=job_dir,
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE
    )
    stdout, stderr = await process.communicate()
    if process.returncode != 0:
        out = stdout.decode('utf-8', errors='ignore')
        err = stderr.decode('utf-8', errors='ignore')
        raise Exception(f"atopile build failed. stdout: {out}, stderr: {err}")

def parse_sexp(filepath: str) -> SchematicGraph:
    with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
        content = f.read()
    
    try:
        data = sexpdata.loads(content)
    except Exception:
        return SchematicGraph(nodes=[], edges=[])

    nodes: List[Node] = []
    edges: List[Edge] = []
    
    def find_list_by_name(lst, name):
        return [item for item in lst if isinstance(item, list) and len(item) > 0 and isinstance(item[0], sexpdata.Symbol) and item[0].value() == name]

    if not isinstance(data, list):
        return SchematicGraph(nodes=[], edges=[])

    components = find_list_by_name(data, "components")
    if components:
        comps = find_list_by_name(components[0], "comp")
        for comp in comps:
            ref = ""
            val = ""
            for item in comp[1:]:
                if isinstance(item, list) and isinstance(item[0], sexpdata.Symbol):
                    if item[0].value() == "ref":
                        ref = item[1]
                    elif item[0].value() == "value":
                        val = item[1]
            if ref:
                nodes.append(Node(id=ref, label=val, type="component"))
    
    nets = find_list_by_name(data, "nets")
    if nets:
        net_list = find_list_by_name(nets[0], "net")
        for net in net_list:
            net_name = ""
            connected_nodes = []
            for item in net[1:]:
                if isinstance(item, list) and isinstance(item[0], sexpdata.Symbol):
                    if item[0].value() == "name":
                        net_name = item[1]
                    elif item[0].value() == "node":
                        # (node (ref "R1") (pin "1") (pintype "passive"))
                        ref = ""
                        pin = ""
                        for prop in item[1:]:
                            if isinstance(prop, list) and isinstance(prop[0], sexpdata.Symbol):
                                if prop[0].value() == "ref":
                                    ref = prop[1]
                                elif prop[0].value() == "pin":
                                    pin = prop[1]
                        if ref:
                            connected_nodes.append((ref, pin))
            
            # create edges between all nodes in this net (star topology from first node)
            if net_name and len(connected_nodes) > 1:
                source, source_pin = connected_nodes[0]
                for target, target_pin in connected_nodes[1:]:
                    edges.append(Edge(
                        id=net_name,
                        source=source,
                        target=target,
                        source_pin=source_pin,
                        target_pin=target_pin
                    ))

    return SchematicGraph(nodes=nodes, edges=edges)


async def synthesis_worker(spec: CircuitSpec, job_id: str):
    job = JOBS[job_id]
    try:
        job.status = "generating_files"
        job_dir = await generate_project_files(spec, job_id)
        
        job.status = "building"
        await run_atopile_build(job_dir)
        
        build_dir = os.path.join(job_dir, "build", "default")
        net_file = os.path.join(build_dir, "default.net")
        sch_file = os.path.join(build_dir, "default.kicad_sch")
        pcb_file = os.path.join(build_dir, "default.kicad_pcb")
        
        if os.path.exists(net_file):
            job.graph = parse_sexp(net_file)
        elif os.path.exists(sch_file):
            job.graph = parse_sexp(sch_file)
        else:
            job.graph = SchematicGraph(nodes=[], edges=[])

        if os.path.exists(sch_file):
            job.sch_url = f"/jobs/{job_id}/build/default/default.kicad_sch"
            
        if os.path.exists(pcb_file):
            job.pcb_url = f"/jobs/{job_id}/build/default/default.kicad_pcb"
            
        job.status = "completed"
    except Exception as e:
        job.status = f"failed: {str(e)}"
