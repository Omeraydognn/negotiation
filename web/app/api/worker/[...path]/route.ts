import { NextRequest, NextResponse } from "next/server";

// Server-side proxy to the agent worker running on the Mac (through the tunnel).
// The worker token never reaches the browser; only an allowlist of paths is forwarded.
const READ_ALLOW = [/^health$/, /^api\/overview$/, /^api\/leads$/, /^api\/leads\/[\w-]+$/, /^api\/learning$/, /^api\/jobs\/[\w-]+$/];
const WRITE_ALLOW = [/^api\/jobs$/];

function workerBase(): string | null {
  const u = process.env.WORKER_URL;
  return u ? u.replace(/\/+$/, "") : null;
}

async function forward(req: NextRequest, path: string, init: RequestInit): Promise<NextResponse> {
  const base = workerBase();
  if (!base) return NextResponse.json({ error: "WORKER_URL is not configured" }, { status: 503 });
  const url = `${base}/${path}${req.nextUrl.search}`;
  try {
    const r = await fetch(url, {
      ...init,
      headers: {
        Authorization: `Bearer ${process.env.WORKER_TOKEN ?? ""}`,
        "Content-Type": "application/json",
      },
      cache: "no-store",
      signal: AbortSignal.timeout(15000),
    });
    const body = await r.text();
    return new NextResponse(body, { status: r.status, headers: { "Content-Type": "application/json" } });
  } catch {
    return NextResponse.json({ error: "worker unreachable (is the Mac + tunnel running?)" }, { status: 502 });
  }
}

export async function GET(req: NextRequest, ctx: RouteContext<"/api/worker/[...path]">) {
  const { path } = await ctx.params;
  const p = path.join("/");
  if (!READ_ALLOW.some((re) => re.test(p))) return NextResponse.json({ error: "not allowed" }, { status: 404 });
  return forward(req, p, { method: "GET" });
}

export async function POST(req: NextRequest, ctx: RouteContext<"/api/worker/[...path]">) {
  const { path } = await ctx.params;
  const p = path.join("/");
  if (!WRITE_ALLOW.some((re) => re.test(p))) return NextResponse.json({ error: "not allowed" }, { status: 404 });
  const admin = process.env.DASHBOARD_ADMIN_PASSWORD;
  if (!admin || req.headers.get("x-admin-password") !== admin) {
    return NextResponse.json({ error: "admin password required" }, { status: 403 });
  }
  const body = await req.text();
  return forward(req, p, { method: "POST", body });
}
