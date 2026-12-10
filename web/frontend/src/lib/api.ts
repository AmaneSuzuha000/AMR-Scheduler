import type { FramePayload, ProjectionEnvelope } from './types';

export class ApiError extends Error {
  constructor(public status: number, public detail: unknown) {
    super(typeof detail === 'string' ? detail : Array.isArray(detail)
      ? detail.map((item: { msg?: string }) => item.msg ?? '').join(', ')
      : `HTTP ${status}`);
  }
}

export async function apiRequest<T = unknown>(
  path: string,
  params?: Record<string, string | number | boolean | null | undefined> | null,
  body?: unknown,
  method: string = body === undefined ? 'GET' : 'POST',
): Promise<T> {
  let query = '';
  if (params) {
    const sp = new URLSearchParams();
    for (const [k, v] of Object.entries(params)) {
      if (v !== undefined && v !== null && v !== '') {
        sp.set(k, String(v));
      }
    }
    const qs = sp.toString();
    if (qs) query = `?${qs}`;
  }

  const token = typeof window !== 'undefined' ? window.sessionStorage.getItem('amr_api_token') : null;
  const headers: Record<string, string> = {};
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (token) headers.Authorization = `Bearer ${token}`;
  const options: RequestInit = { method, headers, ...(body === undefined ? {} : { body: JSON.stringify(body) }) };

  const response = await fetch(path + query, options);
  const data = await response.json();
  if (!response.ok) {
    throw new ApiError(response.status, data.detail);
  }
  return data as T;
}

export async function fetchPinnedProjection<T>(
  name: 'gantt' | 'bottleneck' | 'custody',
  frame: FramePayload,
  filters: Record<string, string | number | undefined> = {},
): Promise<ProjectionEnvelope<T>> {
  const expected = {
    session_id: frame.session_id,
    state_revision: frame.state_revision,
    frame_seq: frame.frame_seq,
  };
  const result = await apiRequest<ProjectionEnvelope<T>>(`/api/${name}`, {
    ...filters,
    ...expected,
  });
  if (
    result.session_id !== expected.session_id ||
    result.state_revision !== expected.state_revision ||
    result.frame_seq !== expected.frame_seq
  ) {
    throw new Error('The projection does not match the selected frame.');
  }
  return result;
}
