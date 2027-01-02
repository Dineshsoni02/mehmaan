import { newId } from "./browser";
import type { z } from "zod";

/** An answer from the API that the screen should explain. `code` maps to a text. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    readonly body: Record<string, unknown> = {},
  ) {
    super(code);
  }
}

type Options<T> = {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  /** Pass the same key to repeat a request safely. One is made if left out. */
  key?: string;
  schema?: z.ZodType<T>;
  signal?: AbortSignal;
};

const pause = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/**
 * One request. Changing requests carry an idempotency key, so when the network or the
 * server drops out this retries with the same key and the change still happens once.
 */
export async function api<T = unknown>(path: string, options: Options<T> = {}): Promise<T> {
  const method = options.method ?? (options.body === undefined ? "GET" : "POST");
  const headers: Record<string, string> = { "X-Requested-With": "mehmaan" };
  if (method !== "GET") headers["Idempotency-Key"] = options.key ?? newId();
  if (options.body !== undefined) headers["Content-Type"] = "application/json";

  for (let attempt = 0; ; attempt++) {
    const last = attempt === 2;
    let response: Response;
    try {
      response = await fetch(path, {
        method,
        headers,
        body: options.body === undefined ? undefined : JSON.stringify(options.body),
        cache: "no-store",
        signal: options.signal
          ? AbortSignal.any([options.signal, AbortSignal.timeout(10_000)])
          : AbortSignal.timeout(10_000),
      });
    } catch (error) {
      if (options.signal?.aborted) throw error;
      if (last) throw new ApiError(0, "offline");
      await pause(400 * 2 ** attempt);
      continue;
    }
    if (response.status >= 500 && !last) {
      await pause(400 * 2 ** attempt);
      continue;
    }
    const body: unknown = await response.json().catch(() => null);
    if (!response.ok) {
      const detail = (body && typeof body === "object" ? body : {}) as Record<string, unknown>;
      const code = typeof detail.code === "string" ? detail.code : "unavailable";
      throw new ApiError(response.status, code, detail);
    }
    return options.schema ? options.schema.parse(body) : (body as T);
  }
}
