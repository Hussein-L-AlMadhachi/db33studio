/**
 * The only place that talks HTTP. Every call unwraps the
 * `{ detail: { message, data } }` envelope and turns failures into ApiError.
 */

const configuredBase = import.meta.env.VITE_API_BASE;

/** Base URL for the API, `/api` unless VITE_API_BASE overrides it. */
export const apiBase: string =
  typeof configuredBase === 'string' && configuredBase.trim().length > 0
    ? configuredBase.replace(/\/$/, '')
    : '/api';

/** Requests abort after this long so a hung backend never freezes the UI. */
export const REQUEST_TIMEOUT_MS = 60_000;

export class ApiError extends Error {
  readonly code: string;
  readonly status: number;

  constructor(code: string, message: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.status = status;
  }
}

export type QueryValue = string | number | boolean | null | undefined;
export type QueryParams = Record<string, QueryValue>;

type HttpMethod = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';

interface RequestOptions {
  body?: unknown;
  query?: QueryParams;
}

async function readBody(response: Response): Promise<{ payload: unknown; raw: string }> {
  const raw = await response.text();
  if (raw.length === 0) return { payload: null, raw };
  try {
    return { payload: JSON.parse(raw) as unknown, raw };
  } catch {
    return { payload: null, raw };
  }
}

function asRecord(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function asText(value: unknown): string | null {
  return typeof value === 'string' && value.trim().length > 0 ? value : null;
}

/** Pulls `detail.errcode` / `detail.message` out of an error payload. */
/** Pulls `detail.errcode` / `detail.message` out of an error payload. */
function toApiError(
  payload: unknown,
  status: number,
  statusText: string,
  raw: string,
): ApiError {
  const root = asRecord(payload);
  const detail = asRecord(root?.detail);

  if (detail) {
    const code = asText(detail.errcode) ?? `Http${status}`;
    const message = asText(detail.message);
    if (message) return new ApiError(code, message, status);
  }

  const detailList = root?.detail;
  if (Array.isArray(detailList)) {
    const messages = detailList
      .map((item) => asText(asRecord(item)?.msg))
      .filter((item): item is string => item !== null);
    if (messages.length > 0) {
      return new ApiError('ValidationError', messages.join('; '), status);
    }
  }

  const simpleDetail = asText(detailList);
  if (simpleDetail) return new ApiError(`Http${status}`, simpleDetail, status);

  const fallback = raw.trim().slice(0, 800) || statusText || `request failed (${status})`;
  return new ApiError(`Http${status}`, fallback, status);
}


function unwrap<T>(payload: unknown): T {
  const detail = asRecord(asRecord(payload)?.detail);
  if (detail && 'data' in detail) return detail.data as T;
  return payload as T;
}

async function request<T>(
  method: HttpMethod,
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  const url = new URL(
    `${apiBase}${path.startsWith('/') ? path : `/${path}`}`,
    typeof window === 'undefined' ? 'http://localhost' : window.location.origin,
  );

  for (const [key, value] of Object.entries(options.query ?? {})) {
    if (value === null || value === undefined || value === '') continue;
    url.searchParams.set(key, String(value));
  }

  const headers: Record<string, string> = { Accept: 'application/json' };
  if (options.body !== undefined) headers['Content-Type'] = 'application/json';

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);

  let response: Response;
  try {
    response = await fetch(url.toString(), {
      method,
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: controller.signal,
    });
  } catch (error) {
    if (controller.signal.aborted) {
      throw new ApiError(
        'Timeout',
        `request timed out after ${REQUEST_TIMEOUT_MS / 1000}s`,
        0,
      );
    }
    const message = error instanceof Error ? error.message : 'network request failed';
    throw new ApiError('NetworkError', message, 0);
  } finally {
    clearTimeout(timer);
  }

  const { payload, raw } = await readBody(response);
  if (!response.ok) {
    throw toApiError(payload, response.status, response.statusText, raw);
  }
  return unwrap<T>(payload);
}

export function apiGet<T>(path: string, query?: QueryParams): Promise<T> {
  return request<T>('GET', path, { query });
}

export function apiPost<T>(path: string, body?: unknown, query?: QueryParams): Promise<T> {
  return request<T>('POST', path, { body, query });
}

export function apiPut<T>(path: string, body?: unknown): Promise<T> {
  return request<T>('PUT', path, { body });
}

export function apiPatch<T>(path: string, body?: unknown): Promise<T> {
  return request<T>('PATCH', path, { body });
}

export function apiDelete<T>(path: string, query?: QueryParams): Promise<T> {
  return request<T>('DELETE', path, { query });
}

/** Normalises anything thrown by the API layer into a readable message. */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return String(error);
}
