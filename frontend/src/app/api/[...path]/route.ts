/**
 * Same-origin proxy to the FastAPI backend.
 *
 * The browser only ever talks to this origin, so the session cookie stays first-party and
 * Server-Sent Events stream straight through. The upstream is read from API_INTERNAL_URL at
 * request time, so one built image works locally, in Codespaces and on AWS.
 */

const HOP_BY_HOP = new Set([
  "connection",
  "keep-alive",
  "transfer-encoding",
  "te",
  "trailer",
  "upgrade",
  "proxy-authorization",
  "proxy-authenticate",
  "host",
  "content-length",
  "content-encoding",
]);

function upstreamBase(): string {
  const base = process.env.API_INTERNAL_URL ?? "http://127.0.0.1:8000";
  return base.replace(/\/+$/, "");
}

function forwardHeaders(source: Headers, extra: Record<string, string> = {}): Headers {
  const headers = new Headers();
  source.forEach((value, key) => {
    if (!HOP_BY_HOP.has(key.toLowerCase())) headers.set(key, value);
  });
  for (const [key, value] of Object.entries(extra)) headers.set(key, value);
  return headers;
}

async function proxy(request: Request): Promise<Response> {
  const incoming = new URL(request.url);
  const target = `${upstreamBase()}${incoming.pathname}${incoming.search}`;
  const forwardedFor = request.headers.get("x-forwarded-for");
  const headers = forwardHeaders(request.headers, {
    "x-forwarded-proto": incoming.protocol.replace(":", ""),
    "x-forwarded-host": incoming.host,
    ...(forwardedFor ? { "x-forwarded-for": forwardedFor } : {}),
  });
  const hasBody = request.method !== "GET" && request.method !== "HEAD";

  let upstream: Response;
  try {
    upstream = await fetch(target, {
      method: request.method,
      headers,
      body: hasBody ? request.body : undefined,
      redirect: "manual",
      signal: request.signal,
      cache: "no-store",
      // Required by Node's fetch to stream a request body.
      ...(hasBody ? { duplex: "half" } : {}),
    } as RequestInit);
  } catch (error) {
    if (request.signal.aborted) return new Response(null, { status: 499 });
    const detail = error instanceof Error ? error.message : "unreachable";
    return Response.json({ detail: `API unavailable: ${detail}` }, { status: 502 });
  }

  const responseHeaders = forwardHeaders(upstream.headers);
  // Headers.forEach joins multiple Set-Cookie values; restore them individually.
  responseHeaders.delete("set-cookie");
  for (const cookie of upstream.headers.getSetCookie()) responseHeaders.append("set-cookie", cookie);

  return new Response(upstream.body, {
    status: upstream.status,
    statusText: upstream.statusText,
    headers: responseHeaders,
  });
}

export const GET = proxy;
export const POST = proxy;
export const PUT = proxy;
export const PATCH = proxy;
export const DELETE = proxy;
