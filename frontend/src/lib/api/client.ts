import createClient, { type Middleware } from "openapi-fetch";

import type { paths } from "./schema";

/** Header the backend's CSRF guard requires on every cookie-authenticated write. */
export const CSRF_HEADER = { "x-requested-with": "agent-factory" } as const;

export class ApiError extends Error {
  readonly status: number;
  readonly detail: unknown;

  constructor(status: number, detail: unknown) {
    super(describeDetail(status, detail));
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

function describeDetail(status: number, detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const first = detail[0] as { msg?: string; loc?: unknown[] } | undefined;
    if (first?.msg) {
      const field = Array.isArray(first.loc) ? first.loc.slice(1).join(".") : "";
      return field ? `${field}: ${first.msg}` : first.msg;
    }
  }
  if (status === 401) return "Your session has ended. Sign in again.";
  if (status >= 500) return "The server hit an error. Try again in a moment.";
  return `Request failed (${status})`;
}

const throwOnError: Middleware = {
  async onResponse({ response }) {
    if (response.ok) return undefined;
    let detail: unknown = null;
    const text = await response.clone().text();
    try {
      detail = (JSON.parse(text) as { detail?: unknown }).detail ?? text;
    } catch {
      detail = text || null;
    }
    throw new ApiError(response.status, detail);
  },
};

export const api = createClient<paths>({ baseUrl: "", headers: CSRF_HEADER, credentials: "same-origin" });
api.use(throwOnError);

/** Unwrap an openapi-fetch result whose errors are already thrown by the middleware. */
export function unwrap<T>(result: { data?: T }): T {
  return result.data as T;
}
