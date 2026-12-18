// Same-origin proxy to the FastAPI backend. API_URL is read at request time, so one
// built image works in any environment (no NEXT_PUBLIC_* baked in at build).
const API_URL = () => process.env.API_URL ?? "http://localhost:8000";

export async function GET(request: Request, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  const search = new URL(request.url).search;
  const upstream = `${API_URL()}/${path.map(encodeURIComponent).join("/")}${search}`;
  try {
    const res = await fetch(upstream, { cache: "no-store" });
    return new Response(res.body, {
      status: res.status,
      headers: { "content-type": res.headers.get("content-type") ?? "application/json" },
    });
  } catch {
    return Response.json({ detail: `API unreachable at ${API_URL()}` }, { status: 502 });
  }
}
