import { NextRequest, NextResponse } from "next/server";

// Server-side proxy to the agent worker running on the Mac (through the Cloudflare tunnel).
// Vercel is only the frontend: every number on the page comes from the worker.
// The worker token never reaches the browser; only an allowlist of paths is forwarded.
const READ_ALLOW = [/^health$/, /^api\/overview$/, /^api\/leads$/, /^api\/leads\/[\w-]+$/, /^api\/learning$/, /^api\/jobs\/[\w-]+$/];
const WRITE_ALLOW = [/^api\/jobs$/];
const NO_STORE = { "Content-Type": "application/json", "Cache-Control": "no-store, max-age=0" };

function workerBase(): string | null {
  const u = process.env.WORKER_URL?.trim();
  return u ? u.replace(/\/+$/, "") : null;
}

function fail(status: number, error: string, hint?: string): NextResponse {
  return NextResponse.json({ error, hint }, { status, headers: NO_STORE });
}

async function forward(req: NextRequest, path: string, init: RequestInit, timeoutMs: number, retries: number): Promise<NextResponse> {
  const base = workerBase();
  if (!base) return fail(503, "WORKER_URL is not configured", "Set WORKER_URL on Vercel to the tunnel URL.");
  const url = `${base}/${path}${req.nextUrl.search}`;
  let lastError = "";
  for (let attempt = 0; attempt <= retries; attempt++) {
    try {
      const r = await fetch(url, {
        ...init,
        headers: {
          Authorization: `Bearer ${process.env.WORKER_TOKEN ?? ""}`,
          "Content-Type": "application/json",
        },
        cache: "no-store",
        signal: AbortSignal.timeout(timeoutMs),
      });
      if (r.status === 401) return fail(502, "worker rejected the token", "WORKER_TOKEN on Vercel must equal data/worker_token on the Mac.");
      // Cloudflare answers 502/530 itself when the Mac side of the tunnel is gone
      if ((r.status === 502 || r.status === 530) && !r.headers.get("content-type")?.includes("json")) {
        lastError = `tunnel returned ${r.status}`;
      } else {
        const body = await r.text();
        return new NextResponse(body, { status: r.status, headers: NO_STORE });
      }
    } catch (e) {
      lastError = e instanceof Error ? e.name : "network error";
    }
    if (attempt < retries) await new Promise((res) => setTimeout(res, 600 * (attempt + 1)));
  }
  return fail(502, "worker unreachable", `The Mac or its tunnel is offline (${lastError}).`);
}

export async function GET(req: NextRequest, ctx: RouteContext<"/api/worker/[...path]">) {
  const { path } = await ctx.params;
  const p = path.join("/");
  if (!READ_ALLOW.some((re) => re.test(p))) return fail(404, "not allowed");
  return forward(req, p, { method: "GET" }, 12000, 2);
}

export async function POST(req: NextRequest, ctx: RouteContext<"/api/worker/[...path]">) {
  const { path } = await ctx.params;
  const p = path.join("/");
  if (!WRITE_ALLOW.some((re) => re.test(p))) return fail(404, "not allowed");
  const admin = process.env.DASHBOARD_ADMIN_PASSWORD;
  if (!admin || req.headers.get("x-admin-password") !== admin) return fail(403, "admin password required");
  const body = await req.text();
  // starting a job is not idempotent: never retry it blindly
  return forward(req, p, { method: "POST", body }, 25000, 0);
}
