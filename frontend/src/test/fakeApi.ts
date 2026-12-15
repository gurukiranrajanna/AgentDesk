import { vi } from "vitest";

// Request bodies in tests are free-form JSON that each test reads field by field.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Body = any;

type Handler = unknown | ((body: Body, url: URL) => unknown);

export interface FakeCall {
  method: string;
  path: string;
  body: Body;
  headers: Record<string, string>;
}

/** Thrown by a handler to answer with an API error. */
export class Reply {
  constructor(
    readonly status: number,
    readonly body: unknown = {},
  ) {}
}

export function apiError(status: number, message: string, details: { field?: string; message: string }[] = []) {
  return new Reply(status, { error: { code: "error", message, details } });
}

/**
 * Replace fetch with a table of "METHOD /path" handlers. A handler is the JSON to answer with, a function of
 * the request body, or a Reply for errors. Unknown requests fail the test with a 404 naming the route.
 */
export function fakeApi(routes: Record<string, Handler>) {
  const calls: FakeCall[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = new URL(String(input), "http://127.0.0.1");
    const method = (init.method ?? "GET").toUpperCase();
    const body = init.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ method, path: url.pathname + url.search, body, headers: (init.headers ?? {}) as Record<string, string> });
    const key = [`${method} ${url.pathname}${url.search}`, `${method} ${url.pathname}`].find((k) => k in routes);
    if (!key) return json(404, { error: { code: "not_found", message: `No fake for ${method} ${url.pathname}${url.search}` } });
    let handler = routes[key];
    try {
      if (typeof handler === "function") handler = await (handler as (b: Body, u: URL) => unknown)(body, url);
    } catch (e) {
      if (e instanceof Reply) handler = e;
      else throw e;
    }
    if (handler instanceof Reply) return json(handler.status, handler.body);
    if (handler === undefined) return new Response(null, { status: 204 });
    return json(method === "POST" ? 201 : 200, handler);
  });
  vi.stubGlobal("fetch", fetchMock);
  return { calls, fetchMock, routes };
}

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}
