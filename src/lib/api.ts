import { CircuitSpec } from './types';

const BACKEND_URL = process.env.NEXT_PUBLIC_BACKEND_URL || 'http://localhost:8000';

export async function parseSpec(text: string): Promise<CircuitSpec> {
  const response = await fetch(`${BACKEND_URL}/api/nlp/parse`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ text }),
  });

  if (!response.ok) {
    const errorData = await response.json().catch(() => null);
    throw new Error(errorData?.detail || 'Failed to parse spec');
  }

  const data = await response.json();
  return data.spec;
}

export async function clarifySpec(text: string): Promise<string> {
  const response = await fetch(`${BACKEND_URL}/api/nlp/clarify`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ text }),
  });

  if (!response.ok) {
    const errorData = await response.json().catch(() => null);
    throw new Error(errorData?.detail || 'Failed to clarify spec');
  }

  const data = await response.json();
  return data.question;
}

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
  pareto_front: any[];
  result?: any;
  error?: string;
}

export async function runOptimization(params: OptimizeRunParams): Promise<{ job_id: string; status: string }> {
  const response = await fetch(`${BACKEND_URL}/api/optimize/run`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(params),
  });

  if (!response.ok) {
    const errorData = await response.json().catch(() => null);
    throw new Error(errorData?.detail || 'Failed to start optimization');
  }

  return response.json();
}

export async function getOptimizationStatus(jobId: string): Promise<OptimizeJobStatusResponse> {
  const response = await fetch(`${BACKEND_URL}/api/optimize/status/${jobId}`);
  if (!response.ok) {
    const errorData = await response.json().catch(() => null);
    throw new Error(errorData?.detail || 'Failed to fetch optimization status');
  }
  return response.json();
}

export function getOptimizationStreamUrl(jobId: string): string {
  return `${BACKEND_URL}/api/optimize/stream/${jobId}`;
}

