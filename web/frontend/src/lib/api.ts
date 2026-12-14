import type { FramePayload, ProjectionEnvelope } from './types';

/** Session-scoped API token key shared by the fetch/WS layers and the token control. */
export const API_TOKEN_STORAGE_KEY = 'amr_api_token';
export const DEFAULT_API_TIMEOUT_MS = 30_000;

export class ApiError extends Error {
  constructor(public status: number, public detail: unknown) {
    super(describeDetail(detail) || `HTTP ${status}`);
    this.name = 'ApiError';
  }
}

function describeDetail(detail: unknown): string {
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        if (typeof item === 'string') return item;
        if (item && typeof item === 'object') {
          const record = item as Record<string, unknown>;
          const message = record.msg ?? record.message ?? record.detail;
          if (typeof message === 'string') return message;
          return safeStringify(item);
        }
        return item == null ? '' : String(item);
      })
      .filter(Boolean)
      .join(', ');
  }
  if (detail && typeof detail === 'object') return safeStringify(detail);
  if (detail == null) return '';
  return String(detail);
}

function safeStringify(value: unknown): string {
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
}

function parseJsonSafe(raw: string): unknown {
  const text = raw.trim();
  if (!text) return undefined;
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return undefined;
  }
}

function extractErrorDetail(payload: unknown, raw: string, response: Response): unknown {
  if (payload && typeof payload === 'object' && !Array.isArray(payload)) {
    const record = payload as Record<string, unknown>;
    if ('detail' in record) return record.detail;
    if ('message' in record) return record.message;
    if ('error' in record) return record.error;
  }
  const text = raw.trim();
  if (text) return text;
  return `HTTP ${response.status}${response.statusText ? ` ${response.statusText}` : ''}`;
}

function filenameFromDisposition(header: string | null): string | null {
  if (!header) return null;
  const utf8 = /filename\*=UTF-8''([^;]+)/i.exec(header);
  if (utf8?.[1]) {
    try {
      return decodeURIComponent(utf8[1].trim());
    } catch {
      return utf8[1].trim();
    }
  }
  const plain = /filename="?([^";]+)"?/i.exec(header);
  return plain?.[1]?.trim() ?? null;
}

function sanitizeFilename(name: string, fallback: string): string {
  const cleaned = name.replace(/[\\/:*?"<>|]+/g, '_').trim();
  return cleaned || fallback;
}

export function getApiToken(): string {
  if (typeof window === 'undefined') return '';
  try {
    return window.sessionStorage.getItem(API_TOKEN_STORAGE_KEY) ?? '';
  } catch {
    return '';
  }
}

export function setApiToken(token: string): void {
  if (typeof window === 'undefined') return;
  try {
    const trimmed = token.trim();
    if (trimmed) {
      window.sessionStorage.setItem(API_TOKEN_STORAGE_KEY, trimmed);
    } else {
      window.sessionStorage.removeItem(API_TOKEN_STORAGE_KEY);
    }
  } catch {
    // Storage can be unavailable (private mode / disabled cookies); callers still hold local state.
  }
}

export function clearApiToken(): void {
  if (typeof window === 'undefined') return;
  try {
    window.sessionStorage.removeItem(API_TOKEN_STORAGE_KEY);
  } catch {
    // ignore storage restriction
  }
}

export interface ApiRequestOptions {
  /** Abort the request after this many milliseconds (default 30s, <= 0 disables). */
  timeoutMs?: number;
}

export async function apiRequest<T = unknown>(
  path: string,
  params?: Record<string, string | number | boolean | null | undefined> | null,
  body?: unknown,
  method: string = body === undefined ? 'GET' : 'POST',
  options: ApiRequestOptions = {},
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

  const token = getApiToken();
  const headers: Record<string, string> = {};
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (token) headers.Authorization = `Bearer ${token}`;
  const request: RequestInit = {
    method,
    headers,
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  };

  const timeoutMs = options.timeoutMs ?? DEFAULT_API_TIMEOUT_MS;
  const controller = typeof AbortController === 'undefined' ? null : new AbortController();
  const timer = controller && timeoutMs > 0 ? setTimeout(() => controller.abort(), timeoutMs) : null;

  let response: Response;
  try {
    response = await fetch(path + query, controller ? { ...request, signal: controller.signal } : request);
  } catch (error) {
    if (controller?.signal.aborted) {
      throw new ApiError(
        0,
        `Request timed out after ${Math.round(timeoutMs / 1000)}s (${method} ${path}).`,
      );
    }
    throw error instanceof Error ? error : new Error(String(error));
  } finally {
    if (timer !== null) clearTimeout(timer);
  }

  let raw = '';
  try {
    raw = await response.text();
  } catch (error) {
    if (controller?.signal.aborted) {
      throw new ApiError(
        0,
        `Response timed out after ${Math.round(timeoutMs / 1000)}s (${method} ${path}).`,
      );
    }
    throw error instanceof Error ? error : new Error(String(error));
  }

  const payload = parseJsonSafe(raw);
  if (!response.ok) {
    throw new ApiError(response.status, extractErrorDetail(payload, raw, response));
  }
  if (payload === undefined) return undefined as T;
  return payload as T;
}

export interface DownloadOptions extends ApiRequestOptions {
  /** Override the filename advertised by Content-Disposition. */
  filename?: string;
}

/**
 * Download a protected artifact with the session API token attached.
 *
 * Raw `<a download>` links cannot carry the `Authorization` header, so an
 * unauthenticated deployment would persist the 401/403 JSON error body as the
 * "audit bundle". This helper validates `res.ok` before creating the blob URL
 * and surfaces the server detail as an `ApiError`.
 */
export async function downloadAuthenticatedFile(
  url: string,
  filename: string,
  options: DownloadOptions = {},
): Promise<string> {
  const token = getApiToken();
  const headers: Record<string, string> = { Accept: 'application/json, text/csv, */*' };
  if (token) headers.Authorization = `Bearer ${token}`;

  const timeoutMs = options.timeoutMs ?? DEFAULT_API_TIMEOUT_MS;
  const controller = typeof AbortController === 'undefined' ? null : new AbortController();
  const timer = controller && timeoutMs > 0 ? setTimeout(() => controller.abort(), timeoutMs) : null;

  let response: Response;
  try {
    response = await fetch(url, {
      method: 'GET',
      headers,
      credentials: 'same-origin',
      ...(controller ? { signal: controller.signal } : {}),
    });
  } catch (error) {
    if (controller?.signal.aborted) {
      throw new ApiError(0, `Download timed out after ${Math.round(timeoutMs / 1000)}s (${url}).`);
    }
    throw error instanceof Error ? error : new Error(String(error));
  } finally {
    if (timer !== null) clearTimeout(timer);
  }

  if (!response.ok) {
    let raw = '';
    try {
      raw = await response.text();
    } catch {
      raw = '';
    }
    const payload = parseJsonSafe(raw);
    throw new ApiError(response.status, extractErrorDetail(payload, raw, response));
  }

  const blob = await response.blob();
  const resolvedName = sanitizeFilename(
    options.filename ?? filenameFromDisposition(response.headers.get('content-disposition')) ?? filename,
    filename,
  );
  const objectUrl = URL.createObjectURL(blob);
  try {
    const anchor = document.createElement('a');
    anchor.href = objectUrl;
    anchor.download = resolvedName;
    anchor.rel = 'noopener';
    anchor.style.display = 'none';
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
  } finally {
    // Give the browser a tick to start the download before releasing the blob.
    setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
  }
  return resolvedName;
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
