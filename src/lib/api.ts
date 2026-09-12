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
