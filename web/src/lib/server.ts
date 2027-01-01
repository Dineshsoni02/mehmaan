import "server-only";
import { cookies, headers } from "next/headers";
import type { z } from "zod";

/** Read from the API while rendering on the server, as the person asking. Null when that
 *  fails for any reason: the page then loads in the browser, which can explain and retry. */
export async function serverGet<T>(path: string, schema: z.ZodType<T>): Promise<T | null> {
  const api = process.env.API_INTERNAL_URL;
  if (!api) return null;
  const incoming = await headers();
  const forward: Record<string, string> = { cookie: (await cookies()).toString() };
  // Passed on as it came. The API believes it only from the proxies it was told about.
  for (const name of ["x-forwarded-for", "x-request-id"]) {
    const value = incoming.get(name);
    if (value) forward[name] = value;
  }
  try {
    const response = await fetch(new URL(path, api), {
      headers: forward,
      cache: "no-store",
      signal: AbortSignal.timeout(3000),
    });
    return response.ok ? schema.parse(await response.json()) : null;
  } catch {
    return null;
  }
}
