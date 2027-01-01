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
  // So the API counts the visitor's address, not this server's.
  for (const name of [process.env.CLIENT_IP_HEADER || "x-forwarded-for", "x-request-id"]) {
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
