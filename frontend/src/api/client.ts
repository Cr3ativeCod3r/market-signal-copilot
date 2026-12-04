/**
 * The only place the app talks HTTP. Every failure becomes a `ProblemError`
 * carrying the server's RFC 9457 Problem Details, so screens show what the
 * API said instead of a generic message.
 */

export interface ProblemDetails {
  type?: string;
  title: string;
  status: number;
  detail?: string;
  errors?: { loc: (string | number)[]; msg: string }[];
}

export class ProblemError extends Error {
  readonly problem: ProblemDetails;
  /** Seconds the server asked us to wait (503 load shedding), if any. */
  readonly retryAfter: number | null;

  constructor(problem: ProblemDetails, retryAfter: number | null = null) {
    super(problem.detail ?? problem.title);
    this.name = "ProblemError";
    this.problem = problem;
    this.retryAfter = retryAfter;
  }

  get status(): number {
    return this.problem.status;
  }
}

export interface ApiResponse<T> {
  data: T;
  etag: string | null;
}

type Query = Record<string, string | number | boolean | null | undefined>;

function url(path: string, query?: Query): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value !== null && value !== undefined && value !== "") params.set(key, String(value));
  }
  const qs = params.toString();
  return qs ? `${path}?${qs}` : path;
}

export async function toProblem(response: Response): Promise<ProblemError> {
  let problem: ProblemDetails = { title: response.statusText || "Request failed", status: response.status };
  try {
    const body: unknown = await response.json();
    if (body && typeof body === "object" && "status" in body && "title" in body) {
      problem = body as ProblemDetails;
    }
  } catch {
    // Not JSON (a proxy error page, say): keep the status line.
  }
  const header = response.headers.get("Retry-After");
  const retryAfter = header !== null && /^\d+$/.test(header) ? Number(header) : null;
  return new ProblemError(problem, retryAfter);
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "DELETE";
  query?: Query;
  body?: unknown;
  headers?: Record<string, string>;
  signal?: AbortSignal;
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<ApiResponse<T>> {
  const headers: Record<string, string> = { Accept: "application/json", ...options.headers };
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  const init: RequestInit = { method: options.method ?? "GET", headers };
  if (options.body !== undefined) init.body = JSON.stringify(options.body);
  if (options.signal) init.signal = options.signal;
  const response = await fetch(url(path, options.query), init);
  if (!response.ok) throw await toProblem(response);
  const data = (response.status === 204 ? null : await response.json()) as T;
  return { data, etag: response.headers.get("ETag") };
}

export async function get<T>(path: string, query?: Query, signal?: AbortSignal): Promise<T> {
  const options: RequestOptions = { query };
  if (signal) options.signal = signal;
  return (await request<T>(path, options)).data;
}

/** Client errors won't succeed on retry; only network failures and 5xx may. */
export function shouldRetry(failureCount: number, error: unknown): boolean {
  if (error instanceof ProblemError && error.status < 500) return false;
  return failureCount < 2;
}
