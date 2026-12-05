/**
 * NL2PCB Client Implementation (formerly mockClient).
 * All mock bodies replaced with real fetch and WebSocket calls to the FastAPI backend,
 * maintaining backwards-compatible TypeScript interfaces and signatures.
 */

import {
  CircuitSpec,
  ProjectState,
  PipelineStage,
  SchematicGraph,
  OptimizationData,
  OptimizationPoint,
} from '../types';

export type JobStageResult =
  | { spec?: CircuitSpec; graph?: SchematicGraph }
  | OptimizationData;

export const BACKEND_URL =
  process.env.NEXT_PUBLIC_BACKEND_URL || 'http://localhost:8000';

// =========================================================================
// Types & Interfaces
// =========================================================================

export interface JobRunParams {
  project_id?: string;
  text?: string;
  spec?: CircuitSpec;
  params?: Record<string, unknown>;
  generations?: number;
  pop_size?: number;
  seed?: number;
}

export interface JobRunResponse {
  job_id: string;
  stage: string;
  status: string;
  project_id?: string;
}

export interface JobStatusResponse {
  job_id: string;
  project_id?: string;
  stage: string;
  status: 'pending' | 'running' | 'completed' | 'failed';
  progress: number;
  step: string;
  logs: string[];
  result?: JobStageResult;
  error?: string;
  created_at: string;
  updated_at: string;
}

export type ExportFormat = 'kicad_sch' | 'kicad_pcb' | 'json' | 'png';

export interface OptimizeRunParams {
  circuit_id?: string;
  topology?: string;
  spec?: CircuitSpec;
  generations?: number;
  pop_size?: number;
  seed?: number;
}

export interface OptimizeJobStatusResponse {
  job_id: string;
  status: 'pending' | 'running' | 'completed' | 'failed';
  generation: number;
  max_generations: number;
  current_fitness: number;
  convergence: { generation: number; fitness: number }[];
  pareto_front: OptimizationPoint[];
  result?: unknown;
  error?: string;
}

export interface ReferenceExample {
  id: string;
  name: string;
  topology: string;
  description: string;
  spec?: CircuitSpec;
}

export interface JobStreamHandlers {
  onInit?: (data: Record<string, unknown>) => void;
  onStatus?: (data: { progress: number; step: string }) => void;
  onLog?: (log: string) => void;
  onConvergence?: (point: { generation: number; fitness: number }) => void;
  onParetoFront?: (points: OptimizationPoint[]) => void;
  onComplete?: (result: JobStageResult | undefined) => void;
  onError?: (error: string, stage?: string) => void;
}

// =========================================================================
// 1. NLP Endpoints
// =========================================================================

export async function parseSpec(text: string): Promise<CircuitSpec> {
  const response = await fetch(`${BACKEND_URL}/api/nlp/parse`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text }),
  });

  if (!response.ok) {
    const errorData = await response.json().catch(() => null);
    throw new Error(
      errorData?.detail || 'NLP parse ambiguous: Failed to parse circuit specification.'
    );
  }

  const data = await response.json();
  return data.spec;
}

export async function clarifySpec(text: string): Promise<string> {
  const response = await fetch(`${BACKEND_URL}/api/nlp/clarify`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text }),
  });

  if (!response.ok) {
    const errorData = await response.json().catch(() => null);
    throw new Error(errorData?.detail || 'Failed to clarify specification.');
  }

  const data = await response.json();
  return data.question;
}

// =========================================================================
// 2. Project CRUD Endpoints
// =========================================================================

export async function listProjects(): Promise<ProjectState[]> {
  const response = await fetch(`${BACKEND_URL}/api/projects`);
  if (!response.ok) {
    const errorData = await response.json().catch(() => null);
    throw new Error(errorData?.detail || 'Failed to list projects.');
  }
  return response.json();
}

export async function getProject(projectId: string): Promise<ProjectState> {
  const response = await fetch(`${BACKEND_URL}/api/projects/${projectId}`);
  if (!response.ok) {
    const errorData = await response.json().catch(() => null);
    throw new Error(errorData?.detail || `Failed to fetch project ${projectId}.`);
  }
  return response.json();
}

export async function createProject(
  name: string,
  id?: string
): Promise<ProjectState> {
  const response = await fetch(`${BACKEND_URL}/api/projects`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name, id }),
  });
  if (!response.ok) {
    const errorData = await response.json().catch(() => null);
    throw new Error(errorData?.detail || 'Failed to create project.');
  }
  return response.json();
}

export async function updateProject(
  projectId: string,
  updates: Partial<ProjectState>
): Promise<ProjectState> {
  const response = await fetch(`${BACKEND_URL}/api/projects/${projectId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(updates),
  });
  if (!response.ok) {
    const errorData = await response.json().catch(() => null);
    throw new Error(errorData?.detail || 'Failed to update project.');
  }
  return response.json();
}

export async function deleteProject(projectId: string): Promise<boolean> {
  const response = await fetch(`${BACKEND_URL}/api/projects/${projectId}`, {
    method: 'DELETE',
  });
  if (!response.ok) {
    const errorData = await response.json().catch(() => null);
    throw new Error(errorData?.detail || 'Failed to delete project.');
  }
  return true;
}

// =========================================================================
// 3. Stage Jobs & Live WebSocket Streaming with Auto-Polling Fallback
// =========================================================================

export async function spawnStageJob(
  stage: PipelineStage | 'optimization',
  params: JobRunParams
): Promise<JobRunResponse> {
  const response = await fetch(`${BACKEND_URL}/api/jobs/${stage}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });
  if (!response.ok) {
    const errorData = await response.json().catch(() => null);
    throw new Error(
      errorData?.detail || `Failed to spawn stage job for ${stage}.`
    );
  }
  return response.json();
}

export async function getJobStatus(jobId: string): Promise<JobStatusResponse> {
  const response = await fetch(`${BACKEND_URL}/api/jobs/${jobId}`);
  if (!response.ok) {
    const errorData = await response.json().catch(() => null);
    throw new Error(errorData?.detail || 'Failed to fetch job status.');
  }
  return response.json();
}

export function getJobWebSocketUrl(jobId: string): string {
  const wsProto = BACKEND_URL.startsWith('https') ? 'wss' : 'ws';
  const cleanUrl = BACKEND_URL.replace(/^https?:\/\//, '');
  return `${wsProto}://${cleanUrl}/api/jobs/${jobId}/stream`;
}

/**
 * Connects to the real-time job stream via WebSocket with automatic
 * polling fallback if WebSockets are unavailable or unexpectedly close.
 *
 * Returns an unsubscribe/cleanup function.
 */
export function streamJob(
  jobId: string,
  handlers: JobStreamHandlers
): () => void {
  let isCleanedUp = false;
  let ws: WebSocket | null = null;
  let pollingInterval: NodeJS.Timeout | null = null;
  let hasReceivedTerminalEvent = false;

  const startPollingFallback = () => {
    if (isCleanedUp || hasReceivedTerminalEvent || pollingInterval) return;

    pollingInterval = setInterval(async () => {
      if (isCleanedUp || hasReceivedTerminalEvent) {
        if (pollingInterval) clearInterval(pollingInterval);
        return;
      }
      try {
        const status = await getJobStatus(jobId);
        if (handlers.onStatus) {
          handlers.onStatus({ progress: status.progress, step: status.step });
        }
        if (status.logs && handlers.onLog) {
          status.logs.forEach((log) => handlers.onLog?.(log));
        }
        if (status.status === 'completed') {
          hasReceivedTerminalEvent = true;
          if (pollingInterval) clearInterval(pollingInterval);
          handlers.onComplete?.(status.result);
        } else if (status.status === 'failed') {
          hasReceivedTerminalEvent = true;
          if (pollingInterval) clearInterval(pollingInterval);
          handlers.onError?.(status.error || 'Job failed', status.stage);
        }
      } catch {
        // Suppress temporary polling errors
      }
    }, 750);
  };

  try {
    const wsUrl = getJobWebSocketUrl(jobId);
    ws = new WebSocket(wsUrl);

    ws.onmessage = (event) => {
      if (isCleanedUp) return;
      try {
        const data = JSON.parse(event.data);
        switch (data.event) {
          case 'init':
            handlers.onInit?.(data);
            if (data.logs && Array.isArray(data.logs)) {
              data.logs.forEach((l: string) => handlers.onLog?.(l));
            }
            if (data.status === 'completed') {
              hasReceivedTerminalEvent = true;
              handlers.onComplete?.(data.result);
            } else if (data.status === 'failed') {
              hasReceivedTerminalEvent = true;
              handlers.onError?.(data.error || 'Job failed', data.stage);
            }
            break;
          case 'status':
            handlers.onStatus?.({
              progress: data.progress ?? 0,
              step: data.step ?? '',
            });
            break;
          case 'log':
            if (data.log) handlers.onLog?.(data.log);
            break;
          case 'convergence':
            if (data.point) handlers.onConvergence?.(data.point);
            break;
          case 'pareto_front':
            if (data.pareto_front) handlers.onParetoFront?.(data.pareto_front);
            break;
          case 'complete':
            hasReceivedTerminalEvent = true;
            handlers.onComplete?.(data.result);
            break;
          case 'error':
            hasReceivedTerminalEvent = true;
            handlers.onError?.(data.error || 'Stage error occurred', data.stage);
            break;
        }
      } catch (err) {
        console.error('Failed to parse WebSocket job event:', err);
      }
    };

    ws.onerror = () => {
      if (!hasReceivedTerminalEvent && !isCleanedUp) {
        startPollingFallback();
      }
    };

    ws.onclose = () => {
      if (!hasReceivedTerminalEvent && !isCleanedUp) {
        startPollingFallback();
      }
    };
  } catch {
    startPollingFallback();
  }

  return () => {
    isCleanedUp = true;
    if (ws) {
      try {
        ws.close();
      } catch {}
      ws = null;
    }
    if (pollingInterval) {
      clearInterval(pollingInterval);
      pollingInterval = null;
    }
  };
}

// =========================================================================
// 4. Export Endpoints
// =========================================================================

export function getExportUrl(format: ExportFormat, projectId?: string): string {
  const query = projectId ? `?project_id=${encodeURIComponent(projectId)}` : '';
  return `${BACKEND_URL}/api/export/${format}${query}`;
}

export async function exportProject(
  format: ExportFormat,
  projectId?: string,
  project?: ProjectState
): Promise<Blob> {
  const response = await fetch(`${BACKEND_URL}/api/export/${format}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project_id: projectId, project }),
  });
  if (!response.ok) {
    const errorData = await response.json().catch(() => null);
    throw new Error(
      errorData?.detail || `Failed to export project as ${format}.`
    );
  }
  return response.blob();
}

// =========================================================================
// 5. Optimization Endpoints (Backwards Compatibility)
// =========================================================================

export async function runOptimization(
  params: OptimizeRunParams
): Promise<{ job_id: string; status: string }> {
  const response = await fetch(`${BACKEND_URL}/api/optimize/run`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  });

  if (!response.ok) {
    const errorData = await response.json().catch(() => null);
    throw new Error(errorData?.detail || 'Failed to start optimization.');
  }

  return response.json();
}

export async function getOptimizationStatus(
  jobId: string
): Promise<OptimizeJobStatusResponse> {
  const response = await fetch(`${BACKEND_URL}/api/optimize/status/${jobId}`);
  if (!response.ok) {
    const errorData = await response.json().catch(() => null);
    throw new Error(
      errorData?.detail || 'Failed to fetch optimization status.'
    );
  }
  return response.json();
}

export function getOptimizationStreamUrl(jobId: string): string {
  return `${BACKEND_URL}/api/optimize/stream/${jobId}`;
}

// =========================================================================
// 6. Phase 8 Reference Circuits (5 Validated Topologies)
// =========================================================================

export async function listExamples(): Promise<ReferenceExample[]> {
  const response = await fetch(`${BACKEND_URL}/api/examples`);
  if (!response.ok) {
    const errorData = await response.json().catch(() => null);
    throw new Error(errorData?.detail || 'Failed to fetch reference examples.');
  }
  return response.json();
}

export async function getExample(exampleId: string): Promise<ProjectState> {
  const response = await fetch(`${BACKEND_URL}/api/examples/${exampleId}`);
  if (!response.ok) {
    const errorData = await response.json().catch(() => null);
    throw new Error(
      errorData?.detail || `Failed to fetch reference example '${exampleId}'.`
    );
  }
  return response.json();
}

export async function loadExample(
  exampleId: string,
  projectId?: string
): Promise<ProjectState> {
  const response = await fetch(`${BACKEND_URL}/api/examples/${exampleId}/load`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project_id: projectId }),
  });
  if (!response.ok) {
    const errorData = await response.json().catch(() => null);
    throw new Error(
      errorData?.detail || `Failed to load reference example '${exampleId}'.`
    );
  }
  return response.json();
}

// Default export container for backwards compatibility
export const mockClient = {
  parseSpec,
  clarifySpec,
  listProjects,
  getProject,
  createProject,
  updateProject,
  deleteProject,
  spawnStageJob,
  getJobStatus,
  getJobWebSocketUrl,
  streamJob,
  exportProject,
  getExportUrl,
  runOptimization,
  getOptimizationStatus,
  getOptimizationStreamUrl,
  listExamples,
  getExample,
  loadExample,
};

export default mockClient;
