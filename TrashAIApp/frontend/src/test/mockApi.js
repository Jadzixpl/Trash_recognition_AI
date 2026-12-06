import { vi } from "vitest";

/** Odpowiedź imitująca obiekt Response z fetch. */
export function jsonResponse(body, { status = 200, headers = {}, jsonError = false } = {}) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: new Headers(headers),
    json: jsonError ? async () => { throw new Error("invalid json"); } : async () => body,
    blob: async () => new Blob([JSON.stringify(body)]),
  };
}

/** Obietnica, którą test rozwiązuje ręcznie (do testowania stanów "ładowania"). */
export function deferred() {
  let resolve;
  let reject;
  const promise = new Promise((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

/**
 * Podmienia global fetch na router: klucz "METODA /ścieżka" (bez hosta i query).
 * Wartość: obiekt (JSON), funkcja ({method, path, url, options}) => wartość,
 * Error (odrzucenie), obiekt z jsonResponse() albo Promise.
 */
export function mockApi(routes = {}) {
  const fetchMock = vi.fn(async (url, options = {}) => {
    const method = (options.method || "GET").toUpperCase();
    const path = String(url).replace(/^https?:\/\/[^/]+/, "");
    const key = `${method} ${path.split("?")[0]}`;
    if (!(key in routes)) {
      throw new Error(`Brak mocka dla ${key}`);
    }
    let handler = routes[key];
    if (typeof handler === "function") {
      handler = handler({ method, path, url, options });
    }
    handler = await handler;
    if (handler instanceof Error) {
      throw handler;
    }
    if (handler && typeof handler.json === "function" && "ok" in handler) {
      return handler;
    }
    return jsonResponse(handler);
  });
  globalThis.fetch = fetchMock;
  return fetchMock;
}

export function callsTo(fetchMock, method, pathPrefix) {
  return fetchMock.mock.calls.filter(([url, options = {}]) => {
    const m = (options.method || "GET").toUpperCase();
    const path = String(url).replace(/^https?:\/\/[^/]+/, "");
    return m === method && path.startsWith(pathPrefix);
  });
}
