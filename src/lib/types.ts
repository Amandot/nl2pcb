export type PipelineStage = 'nlu' | 'schematic' | 'layout';

export type StageStatus = 'pending' | 'running' | 'done' | 'error';

export interface CircuitSpec {
  topology: string;
  vin: number | string;
  vout: number | string;
  current: number | string;
  frequency: number | string;
  constraints: string[];
  packagePreferences: string[];
}

export interface SchematicNode {
  id: string;
  type: 'R' | 'L' | 'C' | 'IC' | 'Connector' | string;
  label: string;
  value?: string;
  footprint?: string;
  tolerance?: string;
  position?: { x: number; y: number }; // For 2D graph layout
}

export interface SchematicEdge {
  id: string;
  source: string;
  target: string;
  netName?: string;
}

export interface SchematicGraph {
  nodes: SchematicNode[];
  edges: SchematicEdge[];
  rawKicadSch?: string;
}

export interface PCBComponent3D {
  id: string;
  refDes: string;
  type: string; // 'IC', 'R', 'C', 'L', etc.
  x: number;
  y: number;
  rotation: number;
  side: 'top' | 'bottom';
  footprint: string;
}

export interface RatsnestConnection {
  netName: string;
  fromRefDes: string;
  fromPadXY: [number, number];
  toRefDes: string;
  toPadXY: [number, number];
}

export interface PCBLayout {
  width: number;
  height: number;
  components: PCBComponent3D[];
  ratsnest?: RatsnestConnection[];
  rawKicadPcb?: string;
}

export interface BeforeAfterComparison {
  beforeEmi: number;
  afterEmi: number;
  emiReductionPercent: number;
  beforeTraceLength: number;
  afterTraceLength: number;
  traceLengthReductionPercent: number;
  beforeArea: number;
  afterArea: number;
  areaReductionPercent: number;
  nluLatency?: number;
  schematicLatency?: number;
  layoutLatency?: number;
  totalLatency?: number;
}

export interface OptimizationMetrics {
  emiReductionPercent: number;
  traceLengthReductionPercent: number;
  placementTime: number;
  areaReductionPercent?: number;
  beforeAfter?: BeforeAfterComparison;
}

export interface OptimizationPoint {
  id: string;
  emiScore: number;
  boardArea: number;
  traceLength: number;
  fitness: number;
  layout: PCBLayout; // The candidate layout for this point
  emi_cnn?: number | null;
  emi_std?: number | null;
  triage_status?: 'cnn_confident' | 'openems_verified' | 'uncertain_unverified' | string;
  emi_openems?: number | null;
  emi_source?: string;
}

export interface OptimizationData {
  layout: PCBLayout; // Best layout
  paretoFront: OptimizationPoint[];
  convergence: { generation: number; fitness: number }[];
  metrics: OptimizationMetrics;
}

export interface ProjectState {
  id: string;
  name: string;
  spec: CircuitSpec | null;
  schematic: SchematicGraph | null;
  optimization: OptimizationData | null;
  currentStage: PipelineStage;
  stageStatuses: Record<PipelineStage, StageStatus>;
  logs: string[];
}
