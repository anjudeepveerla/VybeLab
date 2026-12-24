// Talking to the VybeLab API. Every response is JSON; errors come back as {"error": "..."}.

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export type ApiOptions = { method?: string; body?: unknown; isLogin?: boolean };

let onUnauthorized: (() => void) | null = null;
/** Called when a request comes back 401 (the session ended): the page shows its login screen. */
export function setUnauthorizedHandler(fn: () => void) {
  onUnauthorized = fn;
}

export async function api<T = any>(path: string, opts: ApiOptions = {}): Promise<T> {
  const headers: Record<string, string> = { "X-VybeLab": "1" };
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  let r: Response;
  try {
    r = await fetch(path, {
      method: opts.method || "GET",
      headers,
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
      credentials: "same-origin",
    });
  } catch {
    throw new ApiError(0, "VybeLab can't be reached. Check your internet connection and try again.");
  }
  let d: any = {};
  try {
    d = await r.json();
  } catch {
    /* not JSON */
  }
  if (r.status === 401 && !opts.isLogin) {
    onUnauthorized?.();
    throw new ApiError(401, d.error || "Please log in.");
  }
  if (!r.ok) throw new ApiError(r.status, d.error || "Something went wrong. Please try again.");
  return d as T;
}

export const post = <T = any>(path: string, body: unknown = {}) => api<T>(path, { method: "POST", body });

export type Me = { name: string; email: string | null; batch: string | null; username: string | null; first_name: string; role: "student" | "mentor" | "admin" };
