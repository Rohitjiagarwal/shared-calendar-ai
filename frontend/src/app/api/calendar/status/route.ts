import { NextResponse } from "next/server";

export const dynamic = "force-dynamic";

export async function GET() {
  const backendUrl = (process.env.BACKEND_API_URL || "http://localhost:8000").replace(/\/$/, "");
  try {
    const res = await fetch(`${backendUrl}/auth/status`, {
      cache: "no-store",
    });
    const data = await res.json();
    return NextResponse.json(data, { status: res.status });
  } catch (err) {
    return NextResponse.json({ users: [] }, { status: 502 });
  }
}
