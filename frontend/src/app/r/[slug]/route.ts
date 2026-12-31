import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";

const NO_CACHE_HEADERS: Record<string, string> = {
  "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
  Pragma: "no-cache",
  Expires: "0",
  "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "no-referrer",
};

const SLUG_PATTERN = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const GOOGLE_REGIONAL_HOST_RE = /^(?:www\.|maps\.)?google\.(?:com|co\.[a-z]{2}|com\.[a-z]{2}|[a-z]{2,3})$/i;

function resolveBackendOrigin(requestUrl: string): string | null {
  const raw = process.env.BACKEND_URL || process.env.NEXT_PUBLIC_API_URL || "";
  const trimmed = raw.trim().replace(/\/+$/, "");

  if (!trimmed || trimmed.startsWith("/")) {
    return null;
  }

  const withoutPrefix = trimmed.replace(/\/api\/v1\/?$/, "");
  try {
    const target = new URL(withoutPrefix);
    const req = new URL(requestUrl);
    if (target.host === req.host) {
      return null;
    }
    return `${target.protocol}//${target.host}`;
  } catch {
    return null;
  }
}

function isSafeGoogleRedirectUrl(rawUrl: string): boolean {
  try {
    const parsed = new URL(rawUrl);
    if (parsed.protocol !== "https:") return false;
    if (parsed.username || parsed.password) return false;
    const host = parsed.hostname.toLowerCase().replace(/\.$/, "");
    const path = parsed.pathname || "/";

    if (host === "g.page") return path.startsWith("/r/") && path.length > 3;
    if (host === "maps.app.goo.gl") return path.length > 1;
    if (host === "goo.gl") return path.startsWith("/maps");
    if (host === "search.google.com") {
      return path.startsWith("/local/writereview") && Boolean(parsed.searchParams.get("placeid")?.trim());
    }
    return GOOGLE_REGIONAL_HOST_RE.test(host);
  } catch {
    return false;
  }
}

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function renderStatusHtml(title: string, message: string, status: number): NextResponse {
  const safeTitle = escapeHtml(title);
  const safeMessage = escapeHtml(message);
  const html = `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>${safeTitle}</title>
  <style>
    * { box-sizing: border-box; }
    body { margin: 0; min-height: 100vh; display: flex; align-items: center; justify-content: center; padding: 1.5rem; background: #f8fafc; color: #0f172a; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
    .card { width: 100%; max-width: 400px; background: #ffffff; border: 1px solid #e2e8f0; border-radius: 1.25rem; padding: 2rem; text-align: center; box-shadow: 0 4px 16px rgba(15, 23, 42, 0.05); }
    h1 { margin: 0 0 0.75rem; font-size: 1.25rem; font-weight: 700; color: #0f172a; }
    p { margin: 0 0 1.25rem; font-size: 0.9rem; line-height: 1.5; color: #475569; }
    a { display: inline-block; padding: 0.65rem 1.25rem; border-radius: 0.75rem; background: #0f172a; color: #ffffff; text-decoration: none; font-size: 0.85rem; font-weight: 600; }
  </style>
</head>
<body>
  <main class="card">
    <h1>${safeTitle}</h1>
    <p>${safeMessage}</p>
    <a href="">Try Again</a>
  </main>
</body>
</html>`;

  return new NextResponse(html, {
    status,
    headers: {
      ...NO_CACHE_HEADERS,
      "Content-Type": "text/html; charset=utf-8",
    },
  });
}

function redirectNoCache(location: string): NextResponse {
  const response = NextResponse.redirect(location, 302);
  for (const [key, value] of Object.entries(NO_CACHE_HEADERS)) {
    response.headers.set(key, value);
  }
  return response;
}

async function handleResolve(
  request: NextRequest,
  context: { params: { slug: string } | Promise<{ slug: string }> },
  track: boolean
): Promise<NextResponse> {
  const resolvedParams = await Promise.resolve(context.params);
  const slug = (resolvedParams?.slug || "").trim();

  if (!slug || slug.length > 120 || !SLUG_PATTERN.test(slug)) {
    return renderStatusHtml(
      "Restaurant Not Found",
      "This QR code link is invalid or not associated with an active restaurant.",
      404
    );
  }

  const backendOrigin = resolveBackendOrigin(request.url);
  if (!backendOrigin) {
    return renderStatusHtml(
      "Service Temporarily Unavailable",
      "This QR review link is not yet connected to its backend server. Please ask the restaurant staff for assistance.",
      503
    );
  }

  const targetEndpoint = `${backendOrigin}/api/v1/public/qr/resolve?slug=${encodeURIComponent(slug)}&track=${track ? "true" : "false"}`;

  const forwardHeaders = new Headers();
  const ua = request.headers.get("user-agent");
  const referer = request.headers.get("referer");
  const xff = request.headers.get("x-forwarded-for") || request.headers.get("x-vercel-forwarded-for");
  const xRealIp = request.headers.get("x-real-ip");
  const cfIp = request.headers.get("cf-connecting-ip");

  if (ua) forwardHeaders.set("user-agent", ua);
  if (referer) forwardHeaders.set("referer", referer);
  if (xff) forwardHeaders.set("x-forwarded-for", xff);
  if (xRealIp) forwardHeaders.set("x-real-ip", xRealIp);
  if (cfIp) forwardHeaders.set("cf-connecting-ip", cfIp);

  let upstream: Response;
  try {
    upstream = await fetch(targetEndpoint, {
      method: "GET",
      headers: forwardHeaders,
      cache: "no-store",
      signal: AbortSignal.timeout(8000),
    });
  } catch {
    return renderStatusHtml(
      "Unable to Connect",
      "We could not reach the review redirect service right now. Please try scanning again in a moment.",
      503
    );
  }

  if (upstream.status === 404) {
    return renderStatusHtml(
      "Restaurant Unavailable",
      "This restaurant was not found or is currently inactive.",
      404
    );
  }

  if (!upstream.ok) {
    return renderStatusHtml(
      "Service Temporarily Unavailable",
      "We could not resolve the Google Review destination right now. Please try again shortly.",
      503
    );
  }

  let data: {
    subscription_status?: string;
    redirect_url?: string | null;
    review_url_status?: string;
    restaurant_name?: string;
  } | null = null;

  try {
    const envelope = await upstream.json();
    data = envelope?.data || null;
  } catch {
    return renderStatusHtml(
      "Service Temporarily Unavailable",
      "Unexpected response from review service. Please try again shortly.",
      503
    );
  }

  // Strictly enforce active subscription before redirecting to Google
  if (!data || data.subscription_status !== "active") {
    const expiredUrl = new URL(`/service-expired?slug=${encodeURIComponent(slug)}`, request.url);
    return redirectNoCache(expiredUrl.toString());
  }

  // Never redirect to pending, invalid, or non-Google destinations
  if (data.review_url_status === "pending" || !data.redirect_url) {
    const venue = data.restaurant_name || "This restaurant";
    return renderStatusHtml(
      "Google Review Link Pending",
      `${venue}'s direct Google Review link is still being configured. Please check back shortly or ask staff for assistance.`,
      503
    );
  }

  if (data.review_url_status === "invalid" || !isSafeGoogleRedirectUrl(data.redirect_url)) {
    return renderStatusHtml(
      "Google Review Link Unavailable",
      "The configured review link is invalid. Please ask the restaurant manager to update it in Settings.",
      503
    );
  }

  return redirectNoCache(data.redirect_url);
}

export async function GET(
  request: NextRequest,
  context: { params: { slug: string } | Promise<{ slug: string }> }
): Promise<NextResponse> {
  return handleResolve(request, context, true);
}

export async function HEAD(
  request: NextRequest,
  context: { params: { slug: string } | Promise<{ slug: string }> }
): Promise<NextResponse> {
  const res = await handleResolve(request, context, false);
  return new NextResponse(null, {
    status: res.status,
    headers: res.headers,
  });
}
