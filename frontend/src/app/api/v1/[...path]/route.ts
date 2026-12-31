import { NextRequest, NextResponse } from "next/server";

export const dynamic = "force-dynamic";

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

async function proxyRequest(
  request: NextRequest,
  context: { params: { path: string[] } | Promise<{ path: string[] }> }
): Promise<NextResponse> {
  const resolvedParams = await Promise.resolve(context.params);
  const pathSegments = resolvedParams?.path || [];
  const subPath = pathSegments.join("/");

  const backendOrigin = resolveBackendOrigin(request.url);
  if (!backendOrigin) {
    return NextResponse.json(
      {
        success: false,
        code: "BACKEND_URL_NOT_CONFIGURED",
        message:
          "Frontend is not connected to your Backend API yet. Set BACKEND_URL in Vercel Environment Variables (e.g. https://your-backend.vercel.app) and redeploy, or click 'Configure Backend API URL' below.",
      },
      { status: 503 }
    );
  }

  const incomingUrl = new URL(request.url);
  const targetUrl = `${backendOrigin}/api/v1/${subPath}${incomingUrl.search}`;

  const forwardedHeaders = new Headers();
  const forwardable = [
    "accept",
    "authorization",
    "content-type",
    "cookie",
    "user-agent",
    "referer",
    "x-forwarded-for",
    "x-real-ip",
  ];
  for (const key of forwardable) {
    const val = request.headers.get(key);
    if (val) {
      forwardedHeaders.set(key, val);
    }
  }

  const hasBody = !["GET", "HEAD"].includes(request.method.toUpperCase());
  const bodyBuffer = hasBody ? await request.arrayBuffer() : undefined;

  try {
    const upstreamResponse = await fetch(targetUrl, {
      method: request.method,
      headers: forwardedHeaders,
      body: hasBody ? bodyBuffer : undefined,
      redirect: "manual",
    });

    const responseHeaders = new Headers();
    const contentType = upstreamResponse.headers.get("content-type");
    if (contentType) {
      responseHeaders.set("content-type", contentType);
    }
    const setCookie = upstreamResponse.headers.get("set-cookie");
    if (setCookie) {
      responseHeaders.set("set-cookie", setCookie);
    }
    const retryAfter = upstreamResponse.headers.get("retry-after");
    if (retryAfter) {
      responseHeaders.set("retry-after", retryAfter);
    }
    const location = upstreamResponse.headers.get("location");
    if (location) {
      responseHeaders.set("location", location);
    }

    const upstreamBytes = await upstreamResponse.arrayBuffer();
    return new NextResponse(upstreamBytes, {
      status: upstreamResponse.status,
      headers: responseHeaders,
    });
  } catch (err: any) {
    return NextResponse.json(
      {
        success: false,
        code: "BACKEND_UNREACHABLE",
        message: `Unable to reach backend server at ${backendOrigin}. Please verify the backend deployment is online.`,
      },
      { status: 502 }
    );
  }
}

export async function GET(
  request: NextRequest,
  context: { params: { path: string[] } | Promise<{ path: string[] }> }
) {
  return proxyRequest(request, context);
}

export async function POST(
  request: NextRequest,
  context: { params: { path: string[] } | Promise<{ path: string[] }> }
) {
  return proxyRequest(request, context);
}

export async function PUT(
  request: NextRequest,
  context: { params: { path: string[] } | Promise<{ path: string[] }> }
) {
  return proxyRequest(request, context);
}

export async function PATCH(
  request: NextRequest,
  context: { params: { path: string[] } | Promise<{ path: string[] }> }
) {
  return proxyRequest(request, context);
}

export async function DELETE(
  request: NextRequest,
  context: { params: { path: string[] } | Promise<{ path: string[] }> }
) {
  return proxyRequest(request, context);
}

export async function OPTIONS(
  request: NextRequest,
  context: { params: { path: string[] } | Promise<{ path: string[] }> }
) {
  return proxyRequest(request, context);
}
