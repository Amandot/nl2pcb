import re
from pydantic import BaseModel, Field, model_validator
from typing import Optional, List, Union, Dict, Any


def _parse_voltage_volts(raw: Union[float, int, str]) -> Optional[float]:
    """Parses voltage values such as '3,3V', '3.3 volts', '3300 mV', or 12.0 into Volts."""
    if isinstance(raw, (int, float)):
        return float(raw)
    s = str(raw).strip().lower()
    if not s or s == "unknown":
        return None
    # Normalize European decimal comma (e.g. '3,3v' -> '3.3v')
    s = re.sub(r"(\d),(\d)", r"\1.\2", s)
    match = re.search(r"([-+]?\d+(?:\.\d+)?)\s*(mv|millivolts?|kv|kilovolts?|v(?:dc|ac)?|volts?)?", s)
    if not match:
        return None
    val = float(match.group(1))
    unit = (match.group(2) or "v").lower()
    if unit.startswith("mv") or unit.startswith("millivolt"):
        return val / 1000.0
    if unit.startswith("kv") or unit.startswith("kilovolt"):
        return val * 1000.0
    return val


class CircuitSpec(BaseModel):
    topology: str = Field(description="The topology of the circuit, e.g., 'buck', 'boost', 'ldo'")
    vin: Union[float, str] = Field(description="Input voltage")
    vout: Union[float, str] = Field(description="Output voltage")
    current: Union[float, str] = Field(description="Load current")
    frequency: Union[float, str] = Field(default="", description="Switching frequency")
    constraints: List[str] = Field(default_factory=list, description="Any specific constraints mentioned")
    packagePreferences: List[str] = Field(default_factory=list, description="Preferred packages")

    @model_validator(mode='after')
    def check_voltages(self) -> 'CircuitSpec':
        v_in = _parse_voltage_volts(self.vin)
        v_out = _parse_voltage_volts(self.vout)
        if v_in is None or v_out is None:
            return self

        topo = self.topology.lower()
        if "buck" in topo and v_out >= v_in:
            raise ValueError(f"For a buck converter, Vout ({v_out}V) must be less than Vin ({v_in}V).")
        if "boost" in topo and v_out <= v_in:
            raise ValueError(f"For a boost converter, Vout ({v_out}V) must be greater than Vin ({v_in}V).")
        if "ldo" in topo and v_out > v_in:
            raise ValueError(f"For an LDO regulator, Vout ({v_out}V) must not exceed Vin ({v_in}V).")
        return self

class ParseResponse(BaseModel):
    status: str = "ok"
    spec: Optional[CircuitSpec] = None
    question: Optional[str] = None


class ClarifyResponse(BaseModel):
    question: str


class NodePosition(BaseModel):
    x: float = 0.0
    y: float = 0.0

class Node(BaseModel):
    id: str
    label: str
    type: str = "component"
    value: Optional[str] = None
    footprint: Optional[str] = None
    tolerance: Optional[str] = None
    position: Optional[NodePosition] = None
    x: float = 0.0
    y: float = 0.0

class Edge(BaseModel):
    id: str
    source: str
    target: str
    source_pin: str = ""
    target_pin: str = ""
    netName: Optional[str] = None

class SchematicGraph(BaseModel):
    nodes: List[Node] = Field(default_factory=list)
    edges: List[Edge] = Field(default_factory=list)
    rawKicadSch: Optional[str] = None

class SynthesisJobStatus(BaseModel):
    job_id: str
    status: str
    graph: Optional[SchematicGraph] = None
    sch_url: Optional[str] = None
    pcb_url: Optional[str] = None

class PCBComponent3D(BaseModel):
    id: Optional[str] = None
    refDes: str
    type: str
    x: float
    y: float
    rotation: float
    side: str = "top"
    footprint: str = "SMD"

class RatsnestConnection(BaseModel):
    netName: str
    fromRefDes: str
    fromPadXY: List[float]
    toRefDes: str
    toPadXY: List[float]

class PCBLayout(BaseModel):
    width: float
    height: float
    components: List[PCBComponent3D]
    ratsnest: List[RatsnestConnection] = Field(default_factory=list)
    rawKicadPcb: Optional[str] = None

class OptimizationPoint(BaseModel):
    id: str
    emiScore: float
    boardArea: float
    traceLength: float
    fitness: float
    layout: PCBLayout
    emi_cnn: Optional[float] = None
    emi_std: Optional[float] = None
    triage_status: str = "uncertain_unverified"
    emi_openems: Optional[float] = None
    emi_source: str = "analytical_fallback"

class BeforeAfterComparison(BaseModel):
    beforeEmi: float
    afterEmi: float
    emiReductionPercent: float
    beforeTraceLength: float
    afterTraceLength: float
    traceLengthReductionPercent: float
    beforeArea: float
    afterArea: float
    areaReductionPercent: float
    nluLatency: Optional[float] = None
    schematicLatency: Optional[float] = None
    layoutLatency: Optional[float] = None
    totalLatency: Optional[float] = None

class OptimizationMetrics(BaseModel):
    emiReductionPercent: float
    traceLengthReductionPercent: float
    placementTime: float
    areaReductionPercent: Optional[float] = None
    beforeAfter: Optional[BeforeAfterComparison] = None

class ConvergencePoint(BaseModel):
    generation: int
    fitness: float

class OptimizationData(BaseModel):
    layout: PCBLayout
    paretoFront: List[OptimizationPoint]
    convergence: List[ConvergencePoint]
    metrics: OptimizationMetrics

class OptimizeRunRequest(BaseModel):
    circuit_id: Optional[str] = None
    topology: Optional[str] = "buck"
    spec: Optional[CircuitSpec] = None
    generations: int = 15
    pop_size: int = 32
    seed: int = 42

class OptimizeJobStatus(BaseModel):
    job_id: str
    status: str  # pending, running, completed, failed
    generation: int = 0
    max_generations: int = 15
    current_fitness: float = 0.0
    convergence: List[ConvergencePoint] = Field(default_factory=list)
    pareto_front: List[OptimizationPoint] = Field(default_factory=list)
    result: Optional[OptimizationData] = None
    error: Optional[str] = None


class ProjectState(BaseModel):
    id: str
    name: str = "Untitled Project"
    spec: Optional[CircuitSpec] = None
    schematic: Optional[SchematicGraph] = None
    optimization: Optional[OptimizationData] = None
    currentStage: str = "nlu"
    stageStatuses: Dict[str, str] = Field(default_factory=lambda: {
        "nlu": "pending",
        "schematic": "pending",
        "layout": "pending",
    })
    logs: List[str] = Field(default_factory=list)
    createdAt: Optional[str] = None
    updatedAt: Optional[str] = None


class ProjectCreateRequest(BaseModel):
    id: Optional[str] = None
    name: str = "Untitled Project"
    spec: Optional[CircuitSpec] = None
    schematic: Optional[SchematicGraph] = None
    optimization: Optional[OptimizationData] = None
    currentStage: Optional[str] = "nlu"
    stageStatuses: Optional[Dict[str, str]] = None
    logs: Optional[List[str]] = None


class ProjectUpdateRequest(BaseModel):
    name: Optional[str] = None
    spec: Optional[CircuitSpec] = None
    schematic: Optional[SchematicGraph] = None
    optimization: Optional[OptimizationData] = None
    currentStage: Optional[str] = None
    stageStatuses: Optional[Dict[str, str]] = None
    logs: Optional[List[str]] = None


class JobRunRequest(BaseModel):
    project_id: Optional[str] = None
    text: Optional[str] = None
    spec: Optional[CircuitSpec] = None
    params: Optional[Dict[str, Any]] = None
    generations: Optional[int] = None
    pop_size: Optional[int] = None
    seed: Optional[int] = None
    max_openems_candidates: Optional[int] = 3


class JobStatusResponse(BaseModel):
    job_id: str
    project_id: Optional[str] = None
    stage: str
    status: str
    progress: float = 0.0
    step: str = ""
    logs: List[str] = Field(default_factory=list)
    result: Optional[Any] = None
    error: Optional[str] = None
    created_at: str
    updated_at: str


class ExportRequest(BaseModel):
    project_id: Optional[str] = None
    project: Optional[ProjectState] = None

