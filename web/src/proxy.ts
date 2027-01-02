import { NextResponse, type NextRequest } from "next/server";

/**
 * Two jobs:
 * 1. Send /api/* to the Python API, so the browser only ever talks to one origin
 *    (first-party cookies, no CORS). The address is read at run time, not baked
 *    into the build as `rewrites()` in next.config.ts would do.
 * 2. Give every page a Content-Security-Policy with a fresh nonce.
 */
export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;

  if (pathname.startsWith("/api/")) {
    const api = process.env.API_INTERNAL_URL;
    if (!api) return NextResponse.json({ code: "not_configured" }, { status: 503 });
    return NextResponse.rewrite(new URL(pathname + search, api));
  }

  const nonce = Buffer.from(crypto.randomUUID()).toString("base64");
  const dev = process.env.NODE_ENV === "development";
  const csp = [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${dev ? " 'unsafe-eval'" : ""}`,
    // Motion writes style attributes, which a nonce cannot cover.
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self'",
    `connect-src 'self'${dev ? " ws:" : ""}`,
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");

  const headers = new Headers(request.headers);
  headers.set("x-nonce", nonce);
  headers.set("Content-Security-Policy", csp);
  const response = NextResponse.next({ request: { headers } });
  response.headers.set("Content-Security-Policy", csp);
  return response;
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|dishes/|icon.svg).*)"],
};
